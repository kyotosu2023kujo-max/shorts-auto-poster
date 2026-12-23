#!/usr/bin/env python3
"""公開前の再生回数・エンゲージメント予想 (performance/predict_views.py)。

使い方 (パイプラインの Predict ステップ):
    python performance/predict_views.py \
        --scenario pending_scenario.json --out prediction.json

任意の入力 (無ければ無しで予想する):
    --thumbnail-judgement thumbnail_judgement.json   (judge_thumbnail.py の出力。best_score を読む)
    --video-judgement judge_result.json              (judge_video.py の出力。overall_score を読む。
                                                     無ければ video_judgement.json も見る)
    --trends trends.json                             (トレンド分析の出力。rising に分野があればブースト)
    --calibration performance/calibration.json
    --weights performance/weights.json

出力 prediction.json:
    24h 後の再生回数の予想レンジ (low / point / high)、予想エンゲージメント
    (いいね・コメント)、使った乗数と根拠、確信度 (v1 は常に low)。
    アーティファクトにも含め、毎日の比較チェックが回収する。

終了コード: 0 = 予想を書けた。2 = 台本が読めなかった (パイプライン側は
continue-on-error なので投稿は止まらない)。依存は標準ライブラリのみ。
"""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model


def prediction_id(title, field, hook):
    """台本の中身から決まる短い ID (比較チェックが動画と突き合わせる鍵)。"""
    raw = "|".join([title or "", field or "", hook or ""]).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


def main():
    parser = argparse.ArgumentParser(description="公開前の再生回数予想")
    parser.add_argument("--scenario", default="pending_scenario.json")
    parser.add_argument("--out", default="prediction.json")
    parser.add_argument("--thumbnail-judgement", default="thumbnail_judgement.json")
    parser.add_argument("--video-judgement", default="judge_result.json",
                        help="動画審査の出力。judge_video.py は judge_result.json "
                             "(overall_score) を書く。無ければ video_judgement.json も見る")
    parser.add_argument("--trends", default="trends.json")
    parser.add_argument("--calibration", default=None)
    parser.add_argument("--weights", default=None)
    args = parser.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    cal_path = args.calibration or os.path.join(here, "calibration.json")
    w_path = args.weights or os.path.join(here, "weights.json")

    scenario = model.load_json(args.scenario)
    if not isinstance(scenario, dict):
        print(f"❌ 台本が読めませんでした: {args.scenario}", file=sys.stderr)
        return 2
    features = model.extract_features(scenario)

    thumb_score = model.read_judge_score(args.thumbnail_judgement)
    # 動画審査は judge_video.py の judge_result.json (overall_score) が本流。
    # 旧名 video_judgement.json が置いてあればそちらも見る。
    video_score = model.read_judge_score(args.video_judgement)
    if video_score is None and args.video_judgement != "video_judgement.json":
        video_score = model.read_judge_score("video_judgement.json")
    trend_boost = model.read_trend_boost(args.trends, features["field"], features["theme"])
    calibration = model.load_json(cal_path, default={})
    weights = model.load_json(w_path, default={"thumbnail": 1.0, "video": 1.0})

    result = model.predict(
        features, calibration, weights,
        thumb_score=thumb_score, video_score=video_score, trend_boost=trend_boost,
    )

    prediction = {
        "prediction_id": prediction_id(features["title"], features["field"], features["hook"]),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model_version": model.MODEL_VERSION,
        "title": features["title"],
        "field": features["field"],
        "theme": features["theme"],
        "hook": features["hook"],
        "hook_type": features["hook_type"],
        "duration_estimate_s": features["duration_s"],
        "narration_chars": features["narration_chars"],
        "key_facts_count": features["key_facts_count"],
        "horizon_hours": 24,
        "views_24h": result["views_24h"],
        "engagement_24h": result["engagement_24h"],
        "multipliers": result["multipliers"],
        "combined_multiplier": result["combined_multiplier"],
        "signals": {
            "thumbnail_judge_score": thumb_score,
            "video_judge_score": video_score,
            "trend_boost": trend_boost,
            "signals_used": result["signals_used"],
        },
        "weights_used": {
            "thumbnail": float((weights or {}).get("thumbnail", 1.0)),
            "video": float((weights or {}).get("video", 1.0)),
        },
        "confidence": result["confidence"],
        "basis": result["reasons"],
        "note": (
            "v1 は実測 n=2 の校正のためレンジが広く、確信度は low。"
            "比較チェック (compare_views.py) が実績をためて重みを調整する。"
        ),
    }
    # video_id は公開前は分からない。比較チェックがタイトル+公開日で突き合わせる。
    prediction["video_id"] = None

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(prediction, f, ensure_ascii=False, indent=2)
    v = prediction["views_24h"]
    print(
        f"📈 予想 (24h): {v['low']}〜{v['high']} 回 (中心 {v['point']} 回) / "
        f"いいね {prediction['engagement_24h']['likes']['point']} / "
        f"確信度 {prediction['confidence']['level']} ({prediction['confidence']['score']})"
    )
    print(f"   -> {args.out} (prediction_id={prediction['prediction_id']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
