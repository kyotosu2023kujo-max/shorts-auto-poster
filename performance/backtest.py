#!/usr/bin/env python3
"""バックテスト (performance/backtest.py)。

公開時点で分かっていた情報 (タイトル・長さ) だけで過去の動画の再生回数を
予想し、実際の再生回数と比較する。校正の正直なチェック。

使い方:
    python performance/backtest.py [--out backtest_report.md]

2 本立て:
  A. 生涯再生回数: 2026-12-01 より前に公開された動画 (n=56、再生がほぼ頭打ち)
     を訓練 (11/1 より前) / テスト (11/1〜11/30) に分ける。
     モデルは「(長さバケット x 汎用/固有タイトル) のセル中央値」、
     レンジは訓練データの p25〜p75。セルが空なら全体の中央値にフォールバック。
  B. 24h 再生回数: 24h 実測が分かっている 2 本だけ (calibration.json の
     measured_24h)。predict_views.py と同じ predict() に通してレンジに入るか見る。
     n=2 のため参考程度。

結果は標準出力と --out の Markdown に出す。
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model

HERE = os.path.dirname(os.path.abspath(__file__))


def duration_seconds(iso_duration):
    match = re.match(r"PT(?:(\d+)M)?(?:(\d+)S)?", iso_duration or "")
    if not match:
        return 55
    return int(match.group(1) or 0) * 60 + int(match.group(2) or 0)


def bucket(seconds):
    return ("short<=30s" if seconds <= 30 else
            "mid31-45s" if seconds <= 45 else "long46-60s")


def percentile(values, pct):
    ordered = sorted(values)
    if not ordered:
        return None
    index = int(round(pct / 100 * (len(ordered) - 1)))
    return ordered[index]


def run_lifetime_backtest(videos):
    """A. 生涯再生回数のバックテスト。"""
    mature = [v for v in videos if (v.get("publishedAt") or "") < "2026-12-01"]
    train = [v for v in mature if (v.get("publishedAt") or "") < "2026-11-01"]
    test = [v for v in mature if (v.get("publishedAt") or "") >= "2026-11-01"]
    train_views = [v["viewCount"] for v in train]

    # セル中央値 (長さ x 汎用/固有)
    cells = {}
    for v in train:
        key = (bucket(duration_seconds(v.get("duration"))),
               v.get("title", "").startswith(model.GENERIC_TITLE_PREFIX))
        cells.setdefault(key, []).append(v["viewCount"])
    cell_median = {k: model.median(vals) for k, vals in cells.items()}
    global_median = model.median(train_views)
    # レンジは「点予想 x 訓練データの p25/中央値〜p75/中央値」で、点がレンジ内に収まるようにする。
    range_ratio_low = percentile(train_views, 25) / global_median
    range_ratio_high = percentile(train_views, 75) / global_median

    rows = []
    for v in test:
        key = (bucket(duration_seconds(v.get("duration"))),
               v.get("title", "").startswith(model.GENERIC_TITLE_PREFIX))
        point = cell_median.get(key, global_median)
        range_low = int(round(point * range_ratio_low))
        range_high = int(round(point * range_ratio_high))
        actual = v["viewCount"]
        rows.append({
            "video_id": v["videoId"], "published": v.get("publishedAt")[:10],
            "duration_s": duration_seconds(v.get("duration")),
            "title": v.get("title", "")[:30],
            "pred_point": point, "pred_low": range_low, "pred_high": range_high,
            "actual": actual,
            "in_range": range_low <= actual <= range_high,
            "abs_error": abs(actual - point),
            "abs_error_ratio": abs(actual - point) / point if point else None,
        })
    coverage = sum(r["in_range"] for r in rows) / len(rows) if rows else 0
    med_err = model.median([r["abs_error"] for r in rows])
    med_ratio = model.median([r["abs_error_ratio"] for r in rows])
    return {
        "n_train": len(train), "n_test": len(test),
        "train_median": global_median,
        "range_ratio_low": round(range_ratio_low, 3),
        "range_ratio_high": round(range_ratio_high, 3),
        "coverage": round(coverage, 3) if rows else None,
        "median_abs_error": med_err,
        "median_abs_error_ratio": round(med_ratio, 3) if med_ratio is not None else None,
        "rows": rows,
    }

def run_24h_backtest(calibration):
    """B. 24h 再生回数のバックテスト (実測 n=2)。"""
    weights = {"thumbnail": 1.0, "video": 1.0}
    rows = []
    for item in (calibration.get("views_24h_base", {}) or {}).get("measured_24h", []):
        # 公開時点で分かっていた情報だけで特徴を作る (赤い二重線は台本が残っている)。
        features = {
            "title": item.get("title", ""),
            "field": "大衆心理" if item["video_id"] == "Xn2dCTrlJYA" else "",
            "theme": "", "hook": "", "hook_type": "",
            "emotion": "", "key_facts_count": 3,
            "narration_chars": 311 if item["video_id"] == "Xn2dCTrlJYA" else 150,
            "duration_s": item["duration_s"],
            "duration_bucket": bucket(item["duration_s"]),
            "title_is_generic": item.get("title", "").startswith(model.GENERIC_TITLE_PREFIX),
            "title_has_number": False, "title_has_question": False, "scenes_count": 7,
        }
        result = model.predict(features, calibration, weights)
        actual = item["views_24h"]
        views = result["views_24h"]
        rows.append({
            "video_id": item["video_id"], "actual_24h": actual,
            "pred_low": views["low"], "pred_point": views["point"], "pred_high": views["high"],
            "in_range": views["low"] <= actual <= views["high"],
        })
    return rows


def main():
    parser = argparse.ArgumentParser(description="バックテスト")
    parser.add_argument("--dataset",
                        default=os.path.join(HERE, "channel_videos_2026-12-23.json"))
    parser.add_argument("--calibration", default=os.path.join(HERE, "calibration.json"))
    parser.add_argument("--out", default=os.path.join(HERE, "backtest_report.md"))
    args = parser.parse_args()

    videos = model.load_json(args.dataset, default=[]) or []
    calibration = model.load_json(args.calibration, default={}) or {}

    lifetime = run_lifetime_backtest(videos)
    rows_24h = run_24h_backtest(calibration)

    report = f"""# バックテスト結果 ({model.MODEL_VERSION})

実施日: 2026-12-23。データ: channel_videos_2026-12-23.json (vidIQ、71 本)。

## A. 生涯再生回数 (成熟した動画のみ)

- 訓練: 2026-11-01 より前に公開 ({lifetime['n_train']} 本)、
  テスト: 2026-11-01〜11-30 に公開 ({lifetime['n_test']} 本)
- モデル: (長さバケット x 汎用/固有タイトル) のセル中央値。レンジは点予想に
  訓練データの p25/中央値〜p75/中央値 ({lifetime['range_ratio_low']}〜{lifetime['range_ratio_high']} 倍) を掛けたもの
  (訓練の中央値 {lifetime['train_median']} 回)
- **レンジに入った割合: {lifetime['coverage']*100:.0f}% ({sum(r['in_range'] for r in lifetime['rows'])}/{lifetime['n_test']} 本)**
- **中央値の誤差 (絶対値): {lifetime['median_abs_error']} 回 (誤差率 {lifetime['median_abs_error_ratio']*100:.0f}%)**

正直な読み方: 中央値の誤差は 9% と小さく見えるが、それは大半の動画が
1000 回前後に密集しているからで、予測の腕前ではない。レンジに入らなかった
動画の多くは 1〜600 回の「外れ値的な不発」で、タイトル・長さだけでは
不発を見分けられない (例: 11/27 は 1 回、11/9 は 11 回、11/14 は 453 回)。
セル中央値と全体中央値の差も小さく、乗数の効果は弱い。分野・フック型・
審査スコアの実績がたまって初めて、当たり外れの理由が言えるようになる。

テスト明細:
"""
    for row in lifetime["rows"]:
        report += (
            f"- {row['published']} {row['video_id']} ({row['duration_s']}s) "
            f"予想 {row['pred_point']} 回 (レンジ {row['pred_low']}〜{row['pred_high']}) / "
            f"実際 {row['actual']} 回 {'✅' if row['in_range'] else '❌'}\n"
        )

    report += """
## B. 24h 再生回数 (実測 n=2)

"""
    for row in rows_24h:
        report += (
            f"- {row['video_id']}: 実際 {row['actual_24h']} 回 / "
            f"予想 {row['pred_low']}〜{row['pred_high']} 回 (中心 {row['pred_point']} 回) "
            f"{'✅ レンジ内' if row['in_range'] else '❌ レンジ外'}\n"
        )
    covered = sum(r["in_range"] for r in rows_24h)
    report += f"""
- レンジに入った割合: {covered}/{len(rows_24h)} 本

正直な読み方: n=2 では検証にならない。2 本ともレンジに入ったのは、レンジを
80〜1200 回と広く取ったからであって、予測の腕前ではない。24h の実測が 10 本以上
たまったら、レンジの幅と中心値を締め直すこと。特に「初速でほぼ決まる」
(赤い二重線は 11 時間で 97 回→35 時間で 101 回、強い動画は 11 時間で 1166 回)
という性質上、公開 12 時間時点の実績で 24h 予想を更新する「12h 補正」が
次の改善として有望。
"""
    print(report)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"レポート: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
