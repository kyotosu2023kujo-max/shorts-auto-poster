#!/usr/bin/env python3
"""予想・比較の共有モデル（performance/）。

v1 は「単純な基準値 + 小さな乗数」の正直なモデル。精密な予測はできない
前提で、レンジで出し、確信度は低めに申告する。

校正の出所（2026-12-23、vidIQ で取得。詳細は calibration.json）:
- チャンネル「好奇心の集まるところ」の動画 71 本（直近 50 本 + 人気 50 本の和集合）。
  生涯再生回数の中央値 1022 回（p25 962 / p75 1112）。ほとんどが 950〜1150 回に
  密集しており、タイトル・長さだけでは伸びる動画を見分けられない。
- 24 時間後の実測は 2 本だけ分かっている:
  「赤い二重線」(49 秒・汎用タイトル) 約 100 回 / 24h、
  2026-12-20 の強い動画 (23 秒・汎用タイトル) 約 1170 回 / 24h。
  vidIQ の performance-trends 曲線は 24h 中央値 250 回 (p30 152 / p70 349)。
  この 2 本の実測と曲線が大きく食い違うため、24h 予想レンジは 80〜1200 回と広く取る。
- エンゲージメント: いいね率 0.247% (161 いいね / 65,249 再生)、
  コメントは 71 本で 2 件だけ (ほぼ 0)。

依存は Python 標準ライブラリのみ。GitHub Actions のランナーでも動く。
"""

import json
import math
import os
import re
import statistics

MODEL_VERSION = "performance-v1.0"

# ナレーション文字数 -> 動画の長さ(秒) の推定。実測: 赤い二重線は
# ナレーション 311 文字で動画 49 秒 (約 6.3 文字/秒)。カード類の余裕を見て 6.0 とする。
CHARS_PER_SECOND = 6.0

# 24h 予想の基準値。実測 2 本 (100 / 1170) と trends 曲線 (中央値 250) の間を取った判断値。
# 根拠は calibration.json の "views_24h_base" にも記録してある。
BASE_VIEWS_24H_POINT = 300
BASE_VIEWS_24H_LOW = 80
BASE_VIEWS_24H_HIGH = 1200

GENERIC_TITLE_PREFIX = "自動生成雑学ショート"

# 信号の重みの初期値と更新の制限。compare_views.py が update_weights() で調整する。
WEIGHT_MIN = 0.5
WEIGHT_MAX = 1.5
WEIGHT_DOWN = 0.9    # 過大評価が続いた信号は 1 割下げる
WEIGHT_UP = 1.05     # 過小評価が続いた信号は 5% 上げる
MIN_RECORDS_FOR_UPDATE = 3  # この本数たまるまで重みを動かさない


def load_json(path, default=None):
    """JSON を読む。無ければ default を返す (予想を止めないため)。"""
    if not path or not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def estimate_duration_seconds(scenario):
    """ナレーション文字数から動画の長さ(秒)を推定する。"""
    scenes = scenario.get("scenes") or []
    chars = sum(len(s.get("narration") or "") for s in scenes)
    seconds = chars / CHARS_PER_SECOND if chars else 55.0
    return chars, int(round(seconds))


def extract_features(scenario):
    """台本 JSON から予想に使う特徴だけを抜き出す。"""
    title = scenario.get("title") or ""
    chars, duration_s = estimate_duration_seconds(scenario)
    is_generic = title.startswith(GENERIC_TITLE_PREFIX) or not title.strip()
    return {
        "title": title,
        "field": scenario.get("field") or "",
        "theme": scenario.get("theme") or "",
        "hook": scenario.get("hook") or "",
        "hook_type": scenario.get("hook_type") or "",
        "emotion": scenario.get("emotion") or "",
        "key_facts_count": len(scenario.get("key_facts") or []),
        "narration_chars": chars,
        "duration_s": duration_s,
        "duration_bucket": (
            "short<=30s" if duration_s <= 30 else
            "mid31-45s" if duration_s <= 45 else "long46-60s"
        ),
        "title_is_generic": is_generic,
        "title_has_number": bool(re.search(r"[0-9０-９％%]", title)),
        "title_has_question": "?" in title or "？" in title,
        "scenes_count": len(scenario.get("scenes") or []),
    }


def read_judge_score(path):
    """審査 JSON から 0〜10 のスコアを抜く。無ければ None。

    対応する形:
    - judge_thumbnail.py の thumbnail_judgement.json: {"best_score": 8.0, ...}
    - 動画審査 (想定): {"score": 7.5, ...} または {"best_score": ...}
    """
    data = load_json(path)
    if not isinstance(data, dict):
        return None
    for key in ("best_score", "score", "overall_score"):
        value = data.get(key)
        if isinstance(value, (int, float)):
            return max(0.0, min(10.0, float(value)))
    return None


def read_trend_boost(trends_path, field, theme):
    """trends.json に分野・テーマが「上昇トレンド」として載っていれば True。

    trends.json の想定形: {"rising": [{"field": "大衆心理", "keyword": "..."}], ...}
    または {"trends": [{"field": ..., "rising": true}]}。無ければ False。
    """
    data = load_json(trends_path)
    if not isinstance(data, dict):
        return False
    items = data.get("rising") or data.get("trends") or data.get("keywords") or []
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("field") in (field, theme) or item.get("keyword") in (field, theme):
            return True
        if item.get("rising") and item.get("field") == field:
            return True
    return False


def signal_multiplier(score, weight):
    """審査スコア 0〜10 を乗数に変換する。5 点で 1.00、10 点で 1.00+0.10*w、0 点で 1.00-0.10*w。

    重み w が下がればスコアの影響も小さくなる (ズレ検出の調整がここに効く)。
    """
    if score is None:
        return 1.0
    return 1.0 + weight * 0.02 * (score - 5.0)


def predict(features, calibration, weights, thumb_score=None, video_score=None,
            trend_boost=False):
    """24h 予想を出す。戻り値は prediction.json に入れる dict。

    calibration: calibration.json の内容 (無ければ既定の基準値を使う)。
    weights: weights.json の内容 {"thumbnail": 1.0, "video": 1.0}。
    """
    cal = calibration or {}
    base = cal.get("views_24h_base", {})
    point = float(base.get("point", BASE_VIEWS_24H_POINT))
    low = float(base.get("low", BASE_VIEWS_24H_LOW))
    high = float(base.get("high", BASE_VIEWS_24H_HIGH))
    like_rate = float(cal.get("like_rate", 0.00247))
    comment_rate = float(cal.get("comment_rate_per_video", 0.03))

    w_thumb = float((weights or {}).get("thumbnail", 1.0))
    w_video = float((weights or {}).get("video", 1.0))

    multipliers = {}
    reasons = []

    # --- 台本由来の乗数 (実績で校正済みのものだけ) ---
    # 固有タイトル: 生涯中央値 1115 / 汎用 1010.5 = 約 1.10
    if not features["title_is_generic"]:
        multipliers["specific_title"] = 1.10
        reasons.append("固有タイトルは生涯中央値が汎用タイトルの約1.10倍 (1115/1010)")
    else:
        multipliers["specific_title"] = 1.0
    # 長さ 46〜60 秒: 生涯中央値 1143.5 / 1021 (30 秒以下) = 約 1.12。n=4 と小さいので弱めに 1.10。
    if features["duration_bucket"] == "long46-60s":
        multipliers["long_duration"] = 1.10
        reasons.append("46〜60秒は生涯中央値が約1.10倍 (ただし n=4 と少ない)")
    else:
        multipliers["long_duration"] = 1.0
    # 分野: 過去動画の分野が分からないため校正できず、乗数は 1.0 のまま。
    multipliers["field"] = 1.0
    reasons.append(
        "分野 (%s) は過去動画の分野情報が無いため乗数なし (要: 実績ログへの分野記録)"
        % (features["field"] or "不明")
    )
    # フックの型: 過去動画のフック型が分からないため校正できず、乗数は 1.0 のまま。
    multipliers["hook_type"] = 1.0
    reasons.append(
        "フックの型 (%s) は過去実績との対応が無いため乗数なし"
        % (features["hook_type"] or "不明")
    )

    # --- 審査スコア由来の乗数 (重み付き) ---
    if thumb_score is not None:
        multipliers["thumbnail_judge"] = signal_multiplier(thumb_score, w_thumb)
        reasons.append(
            "サムネイル審査 %.1f/10 (重み %.2f) -> x%.2f"
            % (thumb_score, w_thumb, multipliers["thumbnail_judge"])
        )
    else:
        multipliers["thumbnail_judge"] = 1.0
        reasons.append("サムネイル審査なし -> 乗数なし")
    if video_score is not None:
        multipliers["video_judge"] = signal_multiplier(video_score, w_video)
        reasons.append(
            "動画審査 %.1f/10 (重み %.2f) -> x%.2f"
            % (video_score, w_video, multipliers["video_judge"])
        )
    else:
        multipliers["video_judge"] = 1.0
        reasons.append("動画審査なし -> 乗数なし")

    # --- トレンド ---
    if trend_boost:
        multipliers["trend"] = 1.10
        reasons.append("トレンド情報で分野・テーマが上昇中 -> x1.10")
    else:
        multipliers["trend"] = 1.0

    combined = 1.0
    for value in multipliers.values():
        combined *= value
    # 乗数の合計が極端にならないよう 0.7〜1.5 に丸める (v1 の安全策)。
    combined = max(0.7, min(1.5, combined))

    views_point = int(round(point * combined))
    views_low = int(round(low * combined))
    views_high = int(round(high * combined))
    likes_point = round(views_point * like_rate, 1)
    likes_low = round(views_low * like_rate, 1)
    likes_high = round(views_high * like_rate, 1)
    comments_point = round(comment_rate, 2)

    signals_used = []
    if thumb_score is not None:
        signals_used.append("thumbnail_judge")
    if video_score is not None:
        signals_used.append("video_judge")
    if trend_boost:
        signals_used.append("trend")

    # 確信度は低めに申告する。審査スコアがあるほど少しだけ上がる (上限 0.40)。
    confidence = 0.30 + 0.05 * len(signals_used)
    confidence = min(0.40, confidence)

    return {
        "views_24h": {"point": views_point, "low": views_low, "high": views_high},
        "engagement_24h": {
            "likes": {"point": likes_point, "low": likes_low, "high": likes_high},
            "comments_point": comments_point,
            "like_rate_used": like_rate,
        },
        "multipliers": multipliers,
        "combined_multiplier": round(combined, 3),
        "signals_used": signals_used,
        "confidence": {"level": "low", "score": round(confidence, 2)},
        "reasons": reasons,
    }


def classify_actual(point, low, high, actual):
    """実績を予想レンジと比べる。"""
    if actual < low:
        return "below_low"
    if actual > high:
        return "above_high"
    return "within"


def update_weights(records, weights):
    """ズレ検出の更新則 (単純・有界)。

    records: [{"signal": "thumbnail"|"video", "signal_high": bool,
               "outcome": "below_low"|"within"|"above_high"}, ...]
      signal_high: その信号が「高い」と言っていたか
      (審査スコア >= 7、トレンド上昇あり、など。呼び出し側で決める)。
    3 本以上たまった信号について:
      - 高評価なのにレンジ下限を下回る (below_low) が 2 本以上あり、
        上振れ (above_high) より多ければ重み x0.9 (過大評価だった)。
      - 高評価でレンジ上限を上回る (above_high) が 2 本以上あり、
        下振れより多ければ重み x1.05 (過小評価だった)。
    重みは [0.5, 1.5] に収める。1 日 1 回の適用を想定 (呼び出し側で管理)。
    """
    weights = dict(weights or {"thumbnail": 1.0, "video": 1.0})
    adjustments = []
    for signal in ("thumbnail", "video"):
        rows = [r for r in records if r.get("signal") == signal]
        if len(rows) < MIN_RECORDS_FOR_UPDATE:
            continue
        high_rows = [r for r in rows if r.get("signal_high")]
        over = sum(1 for r in high_rows if r.get("outcome") == "below_low")
        under = sum(1 for r in high_rows if r.get("outcome") == "above_high")
        old = float(weights.get(signal, 1.0))
        new = old
        why = ""
        if over >= 2 and over > under:
            new = old * WEIGHT_DOWN
            why = "高評価なのに伸びない動画が %d 本 (上振れ %d 本) -> 過大評価として重みを下げる" % (over, under)
        elif under >= 2 and under > over:
            new = old * WEIGHT_UP
            why = "高評価で予想を上回る動画が %d 本 (下振れ %d 本) -> 過小評価として重みを上げる" % (under, over)
        if new != old:
            new = max(WEIGHT_MIN, min(WEIGHT_MAX, round(new, 3)))
            weights[signal] = new
            adjustments.append({
                "signal": signal, "old": old, "new": new,
                "records": len(rows), "over_count": over, "under_count": under,
                "reason": why,
            })
    return weights, adjustments


def median(values):
    """中央値 (空なら None)。"""
    return statistics.median(values) if values else None
