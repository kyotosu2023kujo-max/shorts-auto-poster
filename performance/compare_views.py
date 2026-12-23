#!/usr/bin/env python3
"""毎日の予想と実績の比較・ズレ検出 (performance/compare_views.py)。

この VM で cron から毎日 1 回回す想定 (リポジトリのランナーでは動かない。
vidIQ の CLI /opt/hatch/bin/vidiq-mcp を使うため)。

やること:
  1. 毎晩の回収で ~/workspace/downloads/artifacts/ に落ちた prediction.json を
     state/predictions_log.jsonl に取り込む (prediction_id で重複排除)。
  2. 予想から 24 時間以上 (および 7 日) 経った動画を、タイトル+公開日で
     YouTube の動画と突き合わせ、vidIQ で実際の再生回数・いいね・コメントを取る。
  3. 誤差を state/actuals.csv に追記する。
  4. 「AIと人間の認知のズレ」を検出する: 予想を外した動画について、AI が
     高く評価した信号 (サムネイル審査・動画審査スコア) と実際の反応を突き合わせ、
     過大評価・過小評価だった信号の重みを model.update_weights() の更新則で調整する。
     重みは state/weights.json に保存し、変わったときはレポートに明記する
     (リポジトリ側の performance/weights.json への反映は別途プッシュ)。
  5. その日の比較結果と重みの調整内容を state/reports/YYYY-MM-DD.md に出す。

使い方:
    python performance/compare_views.py [--state-dir ...] [--dry-run] [--no-vidiq]
    python performance/compare_views.py --videos-json channel_videos.json  # vidIQ を使わず手元の JSON で照合

終了コード: 0 = 比較が終わった (ズレがあっても 0)。2 = state ディレクトリが作れない等の異常。
vidIQ が使えないときは取得を諦めて手元の実績だけで比較し、その旨をレポートに書く。
"""

import argparse
import csv
import json
import os
import subprocess
import sys
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model

VIDIQ_CLI = "/opt/hatch/bin/vidiq-mcp"
CHANNEL_ID = "UCeAvg2RoNO46JHJpE6D-RNA"
DEFAULT_STATE_DIR = os.path.expanduser(
    "~/workspace/shorts-auto-poster-viral/performance/state"
)
DEFAULT_PREDICTIONS_DIR = os.path.expanduser("~/workspace/downloads/artifacts")
MATCH_WINDOW_DAYS = 10  # 予想からこの日数以内に公開された同タイトル動画を突き合わせる
SEVEN_DAY_FACTOR = 1.1  # 7 日後の再生回数は 24h の約 1.1 倍 (実測 2 本からの粗い目安)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def parse_time(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def load_jsonl(path):
    rows = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    return rows


def append_jsonl(path, row):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def vidiq_call(tool, args):
    """vidIQ CLI を 1 回呼ぶ。失敗したら None (呼び出し側でフォールバック)。"""
    cmd = [VIDIQ_CLI, "call-tool", "--name", tool,
           "--arguments-json", json.dumps(args, ensure_ascii=False)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        print(f"⚠️ vidIQ CLI が呼べませんでした: {exc}")
        return None
    if result.returncode != 0:
        print(f"⚠️ vidIQ {tool} が失敗 (rc={result.returncode}): {result.stderr[:300]}")
        return None
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        print(f"⚠️ vidIQ {tool} の出力が JSON ではありませんでした")
        return None
    return payload.get("structuredContent", payload)


def fetch_recent_videos():
    """直近 50 本のショートを vidIQ から取る (5 クレジット)。"""
    data = vidiq_call("vidiq_channel_videos", {
        "channelId": CHANNEL_ID, "videoFormat": "short", "popular": False,
    })
    if not data:
        return None
    videos = data.get("videos") or []
    return [{
        "video_id": v.get("videoId"), "title": v.get("title") or "",
        "published_at": v.get("publishedAt") or "",
        "duration": v.get("duration") or "",
        "views": v.get("viewCount"), "likes": v.get("likeCount"),
        "comments": v.get("commentCount"),
    } for v in videos]


def fetch_videos_by_ids(video_ids):
    """指定した動画の最新実績を vidIQ から取る (50 本まで 1 回 5 クレジット)。"""
    data = vidiq_call("vidiq_get_videos_by_ids", {"videoIds": video_ids})
    if not data:
        return []
    out = []
    for v in data.get("videos") or []:
        out.append({
            "video_id": v.get("id"), "title": v.get("title") or "",
            "published_at": v.get("publishedAt") or "",
            "duration": v.get("duration") or "",
            "views": v.get("viewCount"), "likes": v.get("likeCount"),
            "comments": v.get("commentCount"),
        })
    return out


def load_videos_from_file(path):
    """--videos-json 用。vidiq_channel_videos の生出力か、channel_videos_*.json の形を受ける。"""
    data = model.load_json(path)
    if data is None:
        return None
    if isinstance(data, dict):
        data = (data.get("structuredContent") or {}).get("videos") or data.get("videos") or []
    videos = []
    for v in data:
        videos.append({
            "video_id": v.get("videoId") or v.get("video_id") or v.get("id"),
            "title": v.get("title") or "",
            "published_at": v.get("publishedAt") or v.get("published_at") or "",
            "duration": v.get("duration") or "",
            "views": v.get("viewCount") if "viewCount" in v else v.get("views"),
            "likes": v.get("likeCount") if "likeCount" in v else v.get("likes"),
            "comments": v.get("commentCount") if "commentCount" in v else v.get("comments"),
        })
    return videos


def ingest_predictions(predictions_dir, log_path):
    """prediction.json を探して predictions_log.jsonl に取り込む。戻り値は新規取り込み数。"""
    known = {row.get("prediction_id") for row in load_jsonl(log_path)}
    new = 0
    for root, _dirs, files in os.walk(predictions_dir):
        if "prediction.json" not in files:
            continue
        path = os.path.join(root, "prediction.json")
        pred = model.load_json(path)
        if not isinstance(pred, dict) or not pred.get("prediction_id"):
            continue
        if pred["prediction_id"] in known:
            continue
        row = dict(pred)
        row["ingested_at"] = now_iso()
        row["video_id"] = row.get("video_id")
        row["matched_at"] = None
        append_jsonl(log_path, row)
        known.add(pred["prediction_id"])
        new += 1
    return new


def match_videos(predictions, videos, video_map):
    """予想と動画を突き合わせる。戻り値は {prediction_id: video}。"""
    matched = {}
    for pred in predictions:
        pid = pred.get("prediction_id")
        if not pid or pred.get("video_id"):
            continue
        if video_map.get(pid):
            vid = video_map[pid]
            hit = next((v for v in videos if v["video_id"] == vid), None)
            if hit:
                matched[pid] = hit
            continue
        title = (pred.get("title") or "").strip()
        generated = parse_time(pred.get("generated_at"))
        for video in videos:
            if (video.get("title") or "").strip() != title:
                continue
            published = parse_time(video.get("published_at"))
            if generated and published:
                delta = (published - generated).total_seconds() / 86400
                if not (0 <= delta <= MATCH_WINDOW_DAYS):
                    continue
            matched[pid] = video
            break
    return matched


def main():
    parser = argparse.ArgumentParser(description="予想と実績の毎日の比較・ズレ検出")
    parser.add_argument("--state-dir", default=DEFAULT_STATE_DIR)
    parser.add_argument("--predictions-dir", default=DEFAULT_PREDICTIONS_DIR)
    parser.add_argument("--videos-json", default=None,
                        help="vidIQ を使わずこの JSON の動画一覧で照合する")
    parser.add_argument("--no-vidiq", action="store_true")
    parser.add_argument("--dry-run", action="store_true",
                        help="実績の取得と集計だけ行い、state を書き換えない")
    args = parser.parse_args()

    state_dir = args.state_dir
    os.makedirs(state_dir, exist_ok=True)
    os.makedirs(os.path.join(state_dir, "reports"), exist_ok=True)
    log_path = os.path.join(state_dir, "predictions_log.jsonl")
    actuals_path = os.path.join(state_dir, "actuals.csv")
    weights_path = os.path.join(state_dir, "weights.json")
    weight_state_path = os.path.join(state_dir, "weight_state.json")
    video_map_path = os.path.join(state_dir, "video_map.json")
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    report_path = os.path.join(state_dir, "reports", f"{today}.md")

    # --- 重みの読み込み (VM 側が無ければリポジトリ版の初期値を使う) ---
    here = os.path.dirname(os.path.abspath(__file__))
    repo_weights = model.load_json(os.path.join(here, "weights.json"),
                                   default={"thumbnail": 1.0, "video": 1.0})
    # _note などのメタキーは重みではないので除く
    repo_weights = {k: v for k, v in (repo_weights or {}).items()
                    if not k.startswith("_")}
    weights = model.load_json(weights_path, default=dict(repo_weights))
    weights = {k: v for k, v in (weights or {}).items() if not k.startswith("_")}
    weight_state = model.load_json(weight_state_path,
                                   default={"used_row_keys": []})
    used_keys = set(weight_state.get("used_row_keys") or [])
    video_map = model.load_json(video_map_path, default={}) or {}

    notes = []
    # --- 1. 予想の取り込み ---
    if os.path.exists(args.predictions_dir):
        new_count = 0 if args.dry_run else ingest_predictions(args.predictions_dir, log_path)
        if args.dry_run:
            print("(dry-run: 予想の取り込みはしません)")
        else:
            notes.append(f"新規の prediction.json を {new_count} 件取り込んだ")
    else:
        notes.append(f"予想の置き場 {args.predictions_dir} が無いため取り込みなし")

    predictions = load_jsonl(log_path)

    # --- 2. 動画一覧の取得 ---
    videos = None
    vidiq_ok = False
    if args.videos_json:
        videos = load_videos_from_file(args.videos_json)
        notes.append(f"--videos-json ({args.videos_json}) から {len(videos or [])} 本で照合")
    elif not args.no_vidiq:
        videos = fetch_recent_videos()
        if videos is not None:
            vidiq_ok = True
            notes.append(f"vidIQ から直近ショート {len(videos)} 本を取得")
        else:
            notes.append("vidIQ からの取得に失敗したため、既知の動画だけで比較する")
            videos = []
    else:
        videos = []
        notes.append("--no-vidiq のため vidIQ は使わない")

    # --- 3. 突き合わせ (未マッチの予想について) ---
    matched = match_videos(predictions, videos, video_map)
    if matched and not args.dry_run:
        rows = load_jsonl(log_path)
        by_id = {r.get("prediction_id"): r for r in rows}
        for pid, video in matched.items():
            by_id[pid]["video_id"] = video["video_id"]
            by_id[pid]["matched_at"] = now_iso()
        with open(log_path, "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        notes.append(f"{len(matched)} 件の予想を動画と突き合わせた")
        predictions = load_jsonl(log_path)  # 突き合わせ結果を反映して読み直す
    elif matched:
        notes.append(f"(dry-run) 突き合わせ案: {len(matched)} 件")

    # --- 4. 実績の取得と比較 ---
    now = datetime.now(timezone.utc)
    existing_actuals = []
    if os.path.exists(actuals_path):
        with open(actuals_path, encoding="utf-8") as f:
            existing_actuals = list(csv.DictReader(f))
    seen_actual_keys = {(r.get("prediction_id"), r.get("horizon"))
                        for r in existing_actuals}

    # 直近一覧に無いマッチ済み動画は ID 指定で実績を取る (vidIQ が使えるときだけ)
    matched_ids = {r.get("video_id") for r in predictions if r.get("video_id")}
    by_video = {v["video_id"]: v for v in videos}
    missing_ids = [vid for vid in matched_ids if vid and vid not in by_video]
    if missing_ids and vidiq_ok and not args.no_vidiq:
        for extra in fetch_videos_by_ids(missing_ids):
            by_video[extra["video_id"]] = extra

    new_actual_rows = []
    for pred in predictions:
        video_id = pred.get("video_id")
        if not video_id or video_id not in by_video:
            continue
        video = by_video[video_id]
        published = parse_time(video.get("published_at"))
        if not published:
            continue
        age_hours = (now - published).total_seconds() / 3600
        views = video.get("views")
        if views is None:
            continue
        views_range = pred.get("views_24h") or {}
        point = views_range.get("point")
        low = views_range.get("low")
        high = views_range.get("high")
        if point is None or low is None or high is None:
            continue
        for horizon, min_age, factor in (("24h", 24, 1.0), ("7d", 24 * 7, SEVEN_DAY_FACTOR)):
            if age_hours < min_age:
                continue
            key = (pred.get("prediction_id"), horizon)
            if key in seen_actual_keys:
                continue
            lo = low * factor
            hi = high * factor
            pt = point * factor
            outcome = model.classify_actual(pt, lo, hi, views)
            row = {
                "prediction_id": pred.get("prediction_id"),
                "video_id": video_id,
                "title": pred.get("title") or video.get("title") or "",
                "horizon": horizon,
                "checked_at": now_iso(),
                "age_hours": round(age_hours, 1),
                "views_actual": views,
                "views_pred_point": pt,
                "views_pred_low": lo,
                "views_pred_high": hi,
                "likes_actual": video.get("likes"),
                "likes_pred_point": (pred.get("engagement_24h") or {}).get("likes", {}).get("point"),
                "comments_actual": video.get("comments"),
                "outcome": outcome,
                "error_ratio": round((views - pt) / pt, 3) if pt else "",
                "thumbnail_judge_score": (pred.get("signals") or {}).get("thumbnail_judge_score"),
                "video_judge_score": (pred.get("signals") or {}).get("video_judge_score"),
            }
            new_actual_rows.append(row)
            seen_actual_keys.add(key)

    if new_actual_rows and not args.dry_run:
        write_header = not os.path.exists(actuals_path)
        with open(actuals_path, "a", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(new_actual_rows[0].keys()))
            if write_header:
                writer.writeheader()
            writer.writerows(new_actual_rows)

    # --- 5. ズレ検出と重みの更新 (今日初めて見た実績行だけを使う) ---
    all_actuals = existing_actuals + new_actual_rows
    fresh_rows = [r for r in new_actual_rows]
    records = []
    for row in fresh_rows:
        key_base = f"{row['prediction_id']}:{row['horizon']}"
        for signal, score_key in (("thumbnail", "thumbnail_judge_score"),
                                  ("video", "video_judge_score")):
            score = row.get(score_key)
            if score in (None, ""):
                continue
            row_key = f"{key_base}:{signal}"
            if row_key in used_keys:
                continue
            try:
                score = float(score)
            except (TypeError, ValueError):
                continue
            records.append({
                "signal": signal,
                "signal_high": score >= 7.0,
                "outcome": row.get("outcome"),
                "_row_key": row_key,
            })
    new_weights, adjustments = model.update_weights(records, weights)
    if adjustments and not args.dry_run:
        weights = new_weights
        for record in records:
            used_keys.add(record["_row_key"])
        with open(weights_path, "w", encoding="utf-8") as f:
            json.dump(weights, f, ensure_ascii=False, indent=2)
        with open(weight_state_path, "w", encoding="utf-8") as f:
            json.dump({"used_row_keys": sorted(used_keys)}, f, ensure_ascii=False, indent=2)
        notes.append(f"重みを調整した: {adjustments}")
    elif adjustments:
        notes.append(f"(dry-run) 重みの調整案: {adjustments}")
    if records and not adjustments:
        notes.append("重みの更新条件 (3 本以上・過大/過小が 2 本以上) に達しなかったため重みは据え置き")

    # --- 6. 集計とレポート ---
    def stats(rows):
        if not rows:
            return {"n": 0}
        within = sum(1 for r in rows if r.get("outcome") == "within")
        below = sum(1 for r in rows if r.get("outcome") == "below_low")
        above = sum(1 for r in rows if r.get("outcome") == "above_high")
        errors = [abs(float(r["error_ratio"])) for r in rows
                  if r.get("error_ratio") not in (None, "")]
        return {
            "n": len(rows),
            "within": within, "below_low": below, "above_high": above,
            "coverage": round(within / len(rows), 3) if rows else 0,
            "median_abs_error_ratio": round(model.median(errors), 3) if errors else None,
        }

    rows_24h = [r for r in all_actuals if r.get("horizon") == "24h"]
    rows_7d = [r for r in all_actuals if r.get("horizon") == "7d"]
    s24 = stats(rows_24h)
    s7 = stats(rows_7d)

    # 信号別のズレ集計 (全実績)
    drift_lines = []
    for signal, score_key in (("thumbnail", "thumbnail_judge_score"),
                              ("video", "video_judge_score")):
        high_rows = []
        for r in all_actuals:
            score = r.get(score_key)
            if score in (None, ""):
                continue
            try:
                if float(score) >= 7.0:
                    high_rows.append(r)
            except (TypeError, ValueError):
                continue
        if not high_rows:
            continue
        over = sum(1 for r in high_rows if r.get("outcome") == "below_low")
        under = sum(1 for r in high_rows if r.get("outcome") == "above_high")
        drift_lines.append(
            f"- {signal}: 高評価 ({score_key}>=7) の動画 {len(high_rows)} 本中、"
            f"予想を下回った {over} 本 / 上回った {under} 本 / レンジ内 "
            f"{len(high_rows) - over - under} 本"
        )

    miss_lines = []
    for r in new_actual_rows:
        if r.get("outcome") != "within":
            miss_lines.append(
                f"- {r.get('title')} ({r.get('horizon')}, 実績 {r.get('views_actual')} 回 "
                f"vs 予想 {r.get('views_pred_low')}〜{r.get('views_pred_high')} 回、"
                f"サムネ審査 {r.get('thumbnail_judge_score')} / 動画審査 {r.get('video_judge_score')})"
            )

    report = f"""# 予想と実績の比較 ({today})

- 予想ログ: {len(predictions)} 件 (動画と突き合わせ済み {sum(1 for p in predictions if p.get('video_id'))} 件)
- 今日の新規実績行: {len(new_actual_rows)} 件
- vidIQ: {'取得できた' if vidiq_ok else '使えなかった / 未使用 (' + ('--videos-json' if args.videos_json else '--no-vidiq' if args.no_vidiq else '取得失敗') + ')'}

## 24h 予想の当たり具合 (累計)

- 対象 {s24.get('n', 0)} 本、レンジに入った {s24.get('within', 0)} 本 (カバレッジ {s24.get('coverage')})
- レンジを下回った {s24.get('below_low', 0)} 本 / 上回った {s24.get('above_high', 0)} 本
- 誤差率 (中央値・絶対値) {s24.get('median_abs_error_ratio')}

## 7d 予想の当たり具合 (累計、24h レンジ x1.1 で判定)

- 対象 {s7.get('n', 0)} 本、レンジに入った {s7.get('within', 0)} 本 (カバレッジ {s7.get('coverage')})
- レンジを下回った {s7.get('below_low', 0)} 本 / 上回った {s7.get('above_high', 0)} 本

## 信号別のズレ (AI の評価と実際の反応)

{chr(10).join(drift_lines) if drift_lines else '- 高評価の信号がある実績がまだ無い'}

## 今日はずした動画

{chr(10).join(miss_lines) if miss_lines else '- なし (新規の実績行が無いか、全てレンジ内)'}

## 重み

- 現在: {weights}
- リポジトリの performance/weights.json と違う場合は、変わった重みを別途プッシュすること。

## メモ

{chr(10).join('- ' + n for n in notes) if notes else '- なし'}
"""
    if not args.dry_run:
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(report)
    print(report)
    print(f"レポート: {report_path}" if not args.dry_run else "(dry-run: レポートは書きません)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
