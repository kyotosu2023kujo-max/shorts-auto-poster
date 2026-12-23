#!/usr/bin/env python3
"""動画審査エージェント（完成したショート動画の合格／却下を判定する）。

検査は2段:
  1. 決定的なチェック（コードで測れるもの。APIキー不要）:
     ffprobe で長さ・解像度・fps・音声ストリームの有無、ffmpeg の
     blackdetect / freezedetect で真っ黒・静止フレームの検出、
     volumedetect / silencedetect で音声レベル（無音でないこと）の確認。
  2. 視覚モデルによる判定（Gemini API）:
     シーンごとに数枚のフレームを抜き、台本（ナレーション／テロップ）と
     一緒に Gemini に渡して、映像とナレーションの一致、テロップの端切れ・
     重なり、不自然な造形（多すぎる手足・歪んだ顔など）がないかを判定させる。

使い方:
    python judge_video.py output_shorts.mp4
    python judge_video.py output_shorts.mp4 --scenario pending_scenario.json
    python judge_video.py output_shorts.mp4 --no-vision   # 決定的なチェックだけ
    python judge_video.py output_shorts.mp4 --output judge_result.json

判定結果はJSON（verdict・reasons・各チェックの詳細）で stdout に出し、
--output を付けるとファイルにも書く。終了コードは 0=合格、2=却下、1=実行エラー。

パイプラインでの使い方（Build Video の直後）:
    却下されても動画の再描画はしない（1本12〜17分かかるため）。
    代わりにログと Discord 通知に却下理由を明記し、人の判断を促す。
    音声なし・真っ黒など致命的なもの（fatal=True）は、再実行を促す文言を
    通知に入れる。ステップ自体は continue-on-error で、後続の投稿を止めない。

モデル名について:
  gemini-3.8-flash / gemini-3.6-flash / gemini-3.5-flash-lite は Google の
  公式ドキュメント（ai.google.dev/gemini-api/docs/models、2026-12-23 確認）
  に Stable として載っている実在のモデル。gemini-2.5 系は 2026-12-01 に
  廃止されたため使わない。scenario.py の gemini-3.7-flash は現在の公式
  ドキュメントの一覧に載っていないため使わない（3.8-flash が後継の安定版）。
  3つのモデルを順に試し、実際に答えたモデル名を model_used に記録する。
  このVMには GEMINI_API_KEY が無いため、生の API 呼び出しはここでは
  検証できていない（CI の初回実行が初めての生テストになる）。API 呼び出しに
  失敗した場合は視覚判定を「利用不可」とし、決定的なチェックだけの判定に
  フォールバックする（パイプラインを止めない）。
"""

import argparse
import base64
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

# --- 期待する動画仕様（build_video.py: 1080x1920・30fps） ---
EXPECTED_W = 1080
EXPECTED_H = 1920
EXPECTED_FPS = 30.0
MIN_DURATION = 10.0    # これより短いと Shorts として成立しない
MAX_DURATION = 180.0   # Shorts の上限（3分）
WARN_DURATION_LOW = 25.0
WARN_DURATION_HIGH = 90.0

# 音声: volumedetect の mean_volume がこの値より小さいと「無音」とみなす
SILENCE_MEAN_DB = -45.0
SILENCE_MAX_DB = -40.0
# silencedetect で無音と判定された割合がこれを超えると却下
SILENCE_FRACTION_LIMIT = 0.7
# blackdetect: 真っ黒区間の合計がこれを超えると却下（秒数・割合のどちらか）
BLACK_TOTAL_LIMIT_SEC = 2.0
BLACK_TOTAL_LIMIT_FRAC = 0.05
# freezedetect: 静止区間の合計がこれを超えると却下
# （冒頭タイトルカード 1.2 秒は静止するため、検出は 2.0 秒以上の静止のみ。
#  素材取得失敗時の単色背景シーン（数秒）だけでは却下にならないよう 8 秒に設定）
FREEZE_DETECT_MIN_SEC = 2.0
FREEZE_TOTAL_LIMIT_SEC = 8.0
FREEZE_TOTAL_LIMIT_FRAC = 0.20

# 視覚判定: シーンあたり最大何枚までフレームを抜くか
MAX_FRAMES = 8
FRAME_WIDTH = 540  # モデルに渡すフレームの幅（縦は比率維持）
VISION_PASS_SCORE = 6  # overall_score がこれ未満だと却下

# 視覚判定のモデル（公式ドキュメントで実在・Stable を確認済み。2.5系は廃止）
VISION_MODELS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]


def run(cmd, timeout=300):
    """コマンドを実行し、stdout+stderr をテキストで返す。失敗時は None。"""
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout
        )
        return proc.stdout + proc.stderr
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as e:
        print(f"⚠️ コマンド実行に失敗: {' '.join(cmd)} ({e})", file=sys.stderr)
        return None


def ffprobe_info(path):
    """ffprobe で動画情報を取得する。失敗時は None。"""
    out = run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-show_entries", "stream=codec_type,codec_name,width,height,r_frame_rate",
        "-of", "json", path,
    ])
    if out is None:
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None


def parse_fps(rate_str):
    try:
        num, den = rate_str.split("/")
        den = float(den)
        return float(num) / den if den else 0.0
    except (ValueError, AttributeError):
        return 0.0


def _parse_detect(out, prefix):
    """blackdetect / freezedetect の出力を [(start, end, dur), ...] にする。"""
    segments = []
    if not out:
        return segments
    for m in re.finditer(
        rf"{prefix}_start:\s*([\d.]+)\s+{prefix}_end:\s*([\d.]+)\s+{prefix}_duration:\s*([\d.]+)",
        out,
    ):
        segments.append((float(m.group(1)), float(m.group(2)), float(m.group(3))))
    return segments


def audio_levels(path):
    """volumedetect と silencedetect の結果を返す。"""
    out = run([
        "ffmpeg", "-i", path,
        "-af", "volumedetect",
        "-vn", "-sn", "-dn", "-f", "null", "-",
    ])
    mean_db = max_db = None
    if out:
        m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", out)
        if m:
            mean_db = float(m.group(1))
        m = re.search(r"max_volume:\s*(-?[\d.]+) dB", out)
        if m:
            max_db = float(m.group(1))
    out2 = run([
        "ffmpeg", "-i", path,
        "-af", "silencedetect=noise=-40dB:d=0.5",
        "-vn", "-sn", "-dn", "-f", "null", "-",
    ])
    silence_total = 0.0
    if out2:
        for m in re.finditer(r"silence_duration:\s*([\d.]+)", out2):
            silence_total += float(m.group(1))
    return mean_db, max_db, silence_total


def check_deterministic(path):
    """決定的なチェック。checks dict と fatal な却下理由のリストを返す。"""
    checks = {}
    fatal_reasons = []
    reasons = []

    info = ffprobe_info(path)
    if info is None:
        checks["probe"] = {"ok": False, "detail": "ffprobe で読み取れませんでした"}
        return checks, ["動画ファイルを読み取れませんでした（ffprobe 失敗）"], True

    fmt = info.get("format", {})
    duration = float(fmt.get("duration", 0) or 0)
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    # --- 長さ ---
    c = {"value": round(duration, 2), "ok": True}
    if duration < MIN_DURATION or duration > MAX_DURATION:
        c["ok"] = False
        fatal_reasons.append(
            f"長さが {duration:.1f} 秒で、Shorts として不適切です"
            f"（期待 {MIN_DURATION:.0f}〜{MAX_DURATION:.0f} 秒）"
        )
    elif duration < WARN_DURATION_LOW or duration > WARN_DURATION_HIGH:
        c["warning"] = (
            f"長さ {duration:.1f} 秒は一般的（{WARN_DURATION_LOW:.0f}〜"
            f"{WARN_DURATION_HIGH:.0f} 秒）から外れています"
        )
        reasons.append(c["warning"])
    checks["duration"] = c

    # --- 解像度 ---
    if video is None:
        checks["resolution"] = {"ok": False, "detail": "映像ストリームがありません"}
        fatal_reasons.append("映像ストリームがありません")
    else:
        w, h = video.get("width"), video.get("height")
        c = {"value": f"{w}x{h}", "ok": w == EXPECTED_W and h == EXPECTED_H}
        if not c["ok"]:
            fatal_reasons.append(
                f"解像度が {w}x{h} で、期待する {EXPECTED_W}x{EXPECTED_H} ではありません"
            )
        checks["resolution"] = c

        # --- fps ---
        fps = parse_fps(video.get("r_frame_rate", "0/0"))
        c = {"value": round(fps, 2), "ok": 24.0 <= fps <= 60.0}
        if not c["ok"]:
            fatal_reasons.append(f"フレームレートが {fps:.1f} fps で異常です")
        elif abs(fps - EXPECTED_FPS) > 0.5:
            c["warning"] = f"フレームレートが {fps:.1f} fps で、期待する {EXPECTED_FPS:.0f} fps と異なります"
            reasons.append(c["warning"])
        checks["fps"] = c

    # --- 音声ストリーム ---
    if audio is None:
        checks["audio"] = {"ok": False, "detail": "音声ストリームがありません"}
        fatal_reasons.append("音声ストリームがありません（無音動画です）")
    else:
        checks["audio"] = {"ok": True, "codec": audio.get("codec_name")}

        # --- 音量 ---
        mean_db, max_db, silence_total = audio_levels(path)
        c = {"mean_db": mean_db, "max_db": max_db, "ok": True}
        if mean_db is None:
            c["ok"] = False
            c["detail"] = "音量を測れませんでした"
            reasons.append("音量を測れませんでした")
        elif mean_db < SILENCE_MEAN_DB or (max_db is not None and max_db < SILENCE_MAX_DB):
            c["ok"] = False
            fatal_reasons.append(
                f"ほぼ無音です（平均音量 {mean_db:.1f} dB、最大 {max_db} dB）"
            )
        checks["loudness"] = c

        # --- 無音区間の割合 ---
        silence_frac = (silence_total / duration) if duration > 0 else 0.0
        c = {
            "silence_seconds": round(silence_total, 2),
            "silence_fraction": round(silence_frac, 3),
            "ok": silence_frac <= SILENCE_FRACTION_LIMIT,
        }
        if not c["ok"]:
            fatal_reasons.append(
                f"無音区間が {silence_total:.1f} 秒（全体の {silence_frac:.0%}）もあります"
            )
        checks["silence"] = c

    # --- 真っ黒 ---
    out = run([
        "ffmpeg", "-i", path,
        "-vf", "blackdetect=d=0.5:pix_th=0.10",
        "-an", "-f", "null", "-",
    ])
    segs = _parse_detect(out, "black")
    black_total = sum(d for _, _, d in segs)
    black_frac = (black_total / duration) if duration > 0 else 0.0
    c = {
        "black_seconds": round(black_total, 2),
        "black_fraction": round(black_frac, 3),
        "segments": [[round(s, 2), round(e, 2)] for s, e, _ in segs],
        "ok": black_total <= BLACK_TOTAL_LIMIT_SEC
        and black_frac <= BLACK_TOTAL_LIMIT_FRAC,
    }
    if not c["ok"]:
        fatal_reasons.append(
            f"真っ黒な区間が {black_total:.1f} 秒（全体の {black_frac:.0%}）あります"
        )
    checks["black"] = c

    # --- 静止フレーム ---
    out = run([
        "ffmpeg", "-i", path,
        "-vf", f"freezedetect=n=0.003:d={FREEZE_DETECT_MIN_SEC}",
        "-an", "-f", "null", "-",
    ])
    segs = _parse_detect(out, "freeze")
    freeze_total = sum(d for _, _, d in segs)
    freeze_frac = (freeze_total / duration) if duration > 0 else 0.0
    c = {
        "freeze_seconds": round(freeze_total, 2),
        "freeze_fraction": round(freeze_frac, 3),
        "segments": [[round(s, 2), round(e, 2)] for s, e, _ in segs],
        "ok": freeze_total <= FREEZE_TOTAL_LIMIT_SEC
        and freeze_frac <= FREEZE_TOTAL_LIMIT_FRAC,
    }
    if not c["ok"]:
        fatal_reasons.append(
            f"静止したままの区間が {freeze_total:.1f} 秒（全体の {freeze_frac:.0%}）あります"
        )
    checks["freeze"] = c

    return checks, fatal_reasons, bool(fatal_reasons)


def load_scenario(path):
    """pending_scenario.json を読む。無ければ None。"""
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"⚠️ 台本ファイルを読めませんでした ({e})。台本なしで審査します。", file=sys.stderr)
        return None


def frame_times(duration, scenario, n_frames):
    """シーンごとにフレームを抜く時刻のリストを作る。

    台本がある場合はナレーション文字数でシーン長を按分し、各シーンの中間点を
    取る（シーンが多い場合は均等に間引く）。台本が無い場合は全体に均等配置。
    時刻と、その時刻が属するシーン番号・ナレーション・テロップを返す。
    """
    if scenario and scenario.get("scenes"):
        scenes = scenario["scenes"]
        weights = [max(len(s.get("narration", "")), 1) for s in scenes]
        total = sum(weights)
        bounds = [0.0]
        for w in weights:
            bounds.append(bounds[-1] + duration * w / total)
        idxs = list(range(len(scenes)))
        if len(idxs) > n_frames:
            step = len(idxs) / n_frames
            idxs = sorted({min(int(i * step), len(scenes) - 1) for i in range(n_frames)})
        result = []
        for i in idxs:
            t = (bounds[i] + bounds[i + 1]) / 2
            result.append((t, i, scenes[i]))
        return result
    n = min(n_frames, max(1, int(duration // 5)))
    return [
        (duration * (i + 0.5) / n, None, None)
        for i in range(n)
    ]


def extract_frames(video_path, times, out_dir):
    """指定時刻のフレームを JPEG で抜く。[(時刻, パス), ...] を返す。"""
    frames = []
    for k, (t, _scene_idx, _scene) in enumerate(times):
        out_path = os.path.join(out_dir, f"frame_{k:02d}_t{t:.1f}s.jpg")
        out = run([
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{t:.2f}", "-i", video_path,
            "-frames:v", "1",
            "-vf", f"scale={FRAME_WIDTH}:-1",
            out_path,
        ])
        if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            frames.append((t, out_path))
        else:
            print(f"⚠️ {t:.1f} 秒のフレーム抽出に失敗しました: {out}", file=sys.stderr)
    return frames


def judge_with_vision(video_path, duration, scenario, n_frames, keep_dir=None):
    """視覚モデルによる判定。結果 dict を返す。

    vision_status: "ok"（判定できた）/ "unavailable"（キー無し・全モデル失敗）
    """
    api_key = os.environ.get("GEMINI_API_KEY", "")
    if not api_key:
        print("⚠️ GEMINI_API_KEY が無いため視覚判定は利用不可（決定的なチェックだけを使います）。", file=sys.stderr)
        return {"status": "unavailable", "detail": "GEMINI_API_KEY が設定されていません"}

    try:
        from google import genai
        from google.genai import types
    except ImportError as e:
        print(f"⚠️ google-genai の読み込みに失敗 ({e})。視覚判定は利用不可。", file=sys.stderr)
        return {"status": "unavailable", "detail": f"google-genai を読み込めません: {e}"}

    times = frame_times(duration, scenario, n_frames)
    tmp = keep_dir or tempfile.mkdtemp(prefix="judge_video_frames_")
    os.makedirs(tmp, exist_ok=True)
    frames = extract_frames(video_path, times, tmp)
    if not frames:
        return {"status": "unavailable", "detail": "フレームを抽出できませんでした"}

    scene_by_time = {round(t, 2): (idx, sc) for t, idx, sc in times}
    title = (scenario or {}).get("title", "")
    hook = (scenario or {}).get("hook", "")
    field = (scenario or {}).get("field", "")

    parts = []
    frame_desc = []
    for k, (t, fpath) in enumerate(frames):
        with open(fpath, "rb") as f:
            img_b64 = base64.b64encode(f.read()).decode("ascii")
        idx, scene = scene_by_time.get(round(t, 2), (None, None))
        if scene:
            desc = (
                f"フレーム{k}（{t:.1f}秒・シーン{idx + 1}）: "
                f"ナレーション「{scene.get('narration', '')}」／"
                f"テロップ「{scene.get('subtitle_text', '')}」"
            )
        else:
            desc = f"フレーム{k}（{t:.1f}秒）"
        frame_desc.append(desc)
        parts.append(types.Part.from_bytes(
            data=base64.b64decode(img_b64), mime_type="image/jpeg"
        ))

    prompt = (
        "あなたはショート動画の品質審査員です。以下のフレーム画像と台本を見て、"
        "動画として公開してよいかを判定してください。\n"
        f"タイトル: {title}\nフック: {hook}\n分野: {field}\n"
        + "\n".join(frame_desc)
        + "\n\nチェック項目:\n"
        "1. 各フレームの映像が、その時刻のナレーション内容と合っているか\n"
        "2. テロップが画面端で切れていないか、他の文字や図形と重なって読めない箇所がないか\n"
        "3. 人物・動物・生き物の造形が不自然でないか（手足や顔の数がおかしい、体が歪んでいる等）\n"
        "4. 画面が真っ黒・真っ白・意味不明なノイズになっていないか\n"
        "5. 冒頭（最初のフレーム）が視聴者を引き込む絵になっているか\n\n"
        "次のJSONだけを返してください（他の文章は不要）:\n"
        '{"frames": [{"index": 0, "match_score": 0-10, "issues": ["問題点があれば具体的に"]}], '
        '"overall_score": 0-10, "verdict": "pass" または "reject", '
        '"reasons": ["却下・注意の理由を具体的に"]}'
        "\n判定は厳しめに。ただし、背景映像がナレーションとゆるく関係するだけの"
        "一般的な雑学ショートでは、多少の不一致は問題にしないこと。"
    )

    last_error = None
    for model_name in VISION_MODELS:
        try:
            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(
                model=model_name,
                contents=[prompt, *parts],
                config={"response_mime_type": "application/json"},
            )
            data = json.loads(response.text)
            overall = data.get("overall_score", 0)
            verdict = data.get("verdict", "reject")
            reasons = data.get("reasons", []) or []
            if verdict == "pass" and overall < VISION_PASS_SCORE:
                verdict = "reject"
                reasons.append(f"総合スコア {overall}/10 が合格基準 {VISION_PASS_SCORE} 未満です")
            return {
                "status": "ok",
                "model_used": model_name,
                "frames": data.get("frames", []),
                "overall_score": overall,
                "verdict": verdict,
                "reasons": reasons,
            }
        except Exception as e:  # noqa: BLE001 - モデルごとに次を試す
            last_error = str(e)
            print(f"⚠️ {model_name} での視覚判定に失敗: {e}。次を試行します...", file=sys.stderr)
    return {"status": "unavailable", "detail": f"全モデルで視覚判定に失敗: {last_error}"}


def notify_discord(result, video_path):
    """却下時のみ Discord に通知する。webhook 未設定なら何もしない。"""
    url = os.environ.get("DISCORD_WEBHOOK_URL", "")
    if not url or result.get("verdict") != "reject":
        return
    title = ""
    scenario = result.get("scenario_title") or ""
    lines = [
        "🎬 動画審査で却下されました" + (f"「{scenario}」" if scenario else ""),
        f"対象: {os.path.basename(video_path)}（{result.get('duration', '?')} 秒）",
    ]
    if result.get("fatal"):
        lines.append("⚠️ 音声なし・真っ黒など致命的な問題のため、原因を確認して動画の再実行を検討してください。")
    else:
        lines.append("再描画はしません（1本12〜17分かかるため）。人の目で確認し、公開するかどうか判断してください。")
    for r in result.get("reasons", []):
        lines.append(f"・{r}")
    content = "\n".join(lines)[:1900]
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps({"content": content}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            print(f"📣 Discord に却下通知を送りました（HTTP {resp.status}）。")
    except Exception as e:  # noqa: BLE001 - 通知失敗で審査自体を止めない
        print(f"⚠️ Discord 通知に失敗しました ({e})。", file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description="ショート動画の審査エージェント")
    parser.add_argument("video", help="審査する動画ファイル（例: output_shorts.mp4）")
    parser.add_argument("--scenario", default="pending_scenario.json",
                        help="台本JSON（既定: pending_scenario.json、無ければ台本なしで審査）")
    parser.add_argument("--output", default=None, help="判定結果JSONの保存先")
    parser.add_argument("--no-vision", action="store_true", help="視覚判定をしない")
    parser.add_argument("--frames", type=int, default=MAX_FRAMES,
                        help="視覚判定で抜くフレームの最大枚数")
    parser.add_argument("--keep-frames", default=None,
                        help="抜いたフレーム画像を残すディレクトリ（デバッグ用）")
    args = parser.parse_args(argv)

    video_path = args.video
    if not os.path.exists(video_path):
        print(f"❌ 動画ファイルが見つかりません: {video_path}", file=sys.stderr)
        return 1

    scenario = load_scenario(args.scenario)
    checks, fatal_reasons, is_fatal = check_deterministic(video_path)
    duration = checks.get("duration", {}).get("value", 0) or 0

    reasons = list(fatal_reasons)
    vision = {"status": "skipped", "detail": "--no-vision が指定されました"}
    if not args.no_vision and not is_fatal:
        # 致命的な問題がある場合は視覚判定をスキップし、即却下する
        vision = judge_with_vision(
            video_path, duration, scenario, args.frames, args.keep_frames
        )
        if vision.get("status") == "ok":
            if vision.get("verdict") == "reject":
                reasons.extend(vision.get("reasons", []))
    elif is_fatal:
        vision = {"status": "skipped", "detail": "致命的な問題があるため視覚判定をスキップしました"}

    verdict = "reject" if (is_fatal or reasons) else "pass"
    # 視覚判定が利用不可でも、決定的なチェックが通っていれば合格とする
    result = {
        "verdict": verdict,
        "fatal": is_fatal,
        "reasons": reasons,
        "model_used": vision.get("model_used"),
        "vision_status": vision.get("status"),
        "vision": vision if vision.get("status") == "ok" else {
            "status": vision.get("status"), "detail": vision.get("detail"),
        },
        "checks": checks,
        "video": video_path,
        "duration": duration,
        "scenario_title": (scenario or {}).get("title", ""),
    }

    text = json.dumps(result, ensure_ascii=False, indent=2)
    # stdout は純粋なJSONだけにする（パイプラインでの機械的な読み取りのため）。
    # 人間向けのメッセージは stderr に出す。
    print(text)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"💾 判定結果を {args.output} に保存しました。", file=sys.stderr)

    notify_discord(result, video_path)

    if verdict == "pass":
        print("✅ 合格: 公開してよい動画です。", file=sys.stderr)
        return 0
    if is_fatal:
        print("❌ 却下（致命的）: 原因を確認して動画の再実行を検討してください。", file=sys.stderr)
    else:
        print("❌ 却下: 再描画はしません。人の目で確認してください。", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
