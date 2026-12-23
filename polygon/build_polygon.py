"""polygon/build_polygon.py — orchestrator: scene plan -> frames -> scene mp4.

One scene at a time:
    plan (scene_plan.py) -> node polygon/render.js (chunked, parallel)
    -> ffmpeg: frames + narration audio -> scene mp4 (1080x1920, 24fps video)

Used by build_video.py (lazy import) and by the phase-1 verification script.
Raises on failure so the caller can fall back to the MoviePy engine.

Usage (single scene):
    python build_polygon.py --plan plan_scene_2.json --audio temp_audio_2.mp3
                            --out scene_2.mp4 [--chunks 4] [--fps 24]
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
RENDER_JS = os.path.join(HERE, "render.js")


def run_cmd(cmd, env=None):
    """Run a command, streaming output; raise on non-zero exit."""
    print("   $ " + " ".join(cmd))
    merged = dict(os.environ)
    if env:
        merged.update(env)
    proc = subprocess.run(cmd, env=merged)
    if proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(cmd)}")


def render_scene_frames(plan_path: str, frames_dir: str, fps: int, quality: int,
                        chunks: int, node_env=None) -> int:
    """Render all frames of one scene plan (chunked, parallel). Returns frame count."""
    with open(plan_path, "r", encoding="utf-8") as f:
        plan = json.load(f)
    n_frames = round(plan["duration"] * fps)
    # 再描画時に古いフレームが残っていると枚数が合わず誤フォールバックする
    # ため、描画前にフレーム置き場を空にする。
    if os.path.isdir(frames_dir):
        shutil.rmtree(frames_dir)
    os.makedirs(frames_dir, exist_ok=True)

    if chunks <= 1:
        run_cmd(["node", RENDER_JS,
                 "--plan", plan_path, "--out-dir", frames_dir,
                 "--mode", "full", "--fps", str(fps), "--quality", str(quality)],
                env=node_env)
    else:
        procs = []
        for c in range(chunks):
            cmd = ["node", RENDER_JS, "--plan", plan_path, "--out-dir", frames_dir,
                   "--mode", "full", "--fps", str(fps), "--quality", str(quality),
                   "--chunk", str(c), "--chunks", str(chunks)]
            merged = dict(os.environ)
            if node_env:
                merged.update(node_env)
            print("   $ " + " ".join(cmd))
            procs.append(subprocess.Popen(cmd, env=merged))
        failed = []
        for c, p in enumerate(procs):
            rc = p.wait()
            if rc != 0:
                failed.append((c, rc))
        if failed:
            raise RuntimeError(f"render chunks failed: {failed}")

    # Verify the frame count (a missing frame breaks the stitch).
    got = [f for f in os.listdir(frames_dir) if f.startswith("f") and f.endswith(".jpg")]
    if len(got) != n_frames:
        raise RuntimeError(
            f"frame count mismatch: expected {n_frames}, got {len(got)} in {frames_dir}"
        )
    return n_frames


def stitch_scene(frames_dir: str, audio_path: str, out_path: str, fps: int) -> str:
    """ffmpeg: JPEG frames + narration audio -> scene mp4."""
    pattern = os.path.join(frames_dir, "f%05d.jpg")
    cmd = ["ffmpeg", "-y", "-framerate", str(fps), "-i", pattern,
           "-i", audio_path,
           "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-shortest", out_path]
    run_cmd(cmd)
    if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        raise RuntimeError(f"stitch produced no output: {out_path}")
    return out_path


def build_polygon_scene(scene: dict, duration: float, audio_path: str,
                        index: int = 0, work_dir: str = None,
                        config: dict = None, node_env=None) -> str:
    """Render one polygon scene to an mp4 and return its path.

    scene: dict with render_engine / polygon_template / polygon_params /
           subtitle_text (a Scene.model_dump() or a plain dict).
    duration: narration length in seconds (measured, from generate_voice).
    audio_path: the scene's narration mp3.
    Raises on any failure (caller falls back to MoviePy).
    """
    config = config or {}
    fps = int(config.get("polygon_fps", 24))
    quality = int(config.get("polygon_jpeg_quality", 82))
    chunks = int(config.get("polygon_parallel_chunks", 1))
    work_dir = work_dir or os.path.join(REPO_ROOT, "polygon", "work")
    os.makedirs(work_dir, exist_ok=True)

    templates = scene.get("polygon_template", "") or ""
    if isinstance(templates, str):
        templates = [t.strip() for t in templates.split("+") if t.strip()]
    params = dict(scene.get("polygon_params") or {})
    telop_text = params.get("telop") or scene.get("subtitle_text", "")

    plan = {
        "width": int(config.get("polygon_render_width", 1080)),
        "height": int(config.get("polygon_render_height", 1920)),
        "fps": fps,
        "duration": duration,
        "templates": templates,
        "params": params,
        "telop": {"text": telop_text, "cls": params.get("telop_cls", "")},
        "brand": config.get("channel_name", "好奇心の集まるところ"),
    }
    plan_path = os.path.join(work_dir, f"plan_scene_{index}.json")
    with open(plan_path, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)

    frames_dir = os.path.join(work_dir, f"frames_scene_{index}")
    t0 = time.time()
    n = render_scene_frames(plan_path, frames_dir, fps, quality, chunks, node_env=node_env)
    print(f"🎞️ シーン {index + 1}: {n}フレーム描画 ({time.time() - t0:.0f}秒)")

    out_path = os.path.join(work_dir, f"scene_{index}.mp4")
    stitch_scene(frames_dir, audio_path, out_path, fps)
    print(f"✅ ポリゴンシーン {index + 1} を '{out_path}' に保存しました。")
    return out_path


def main() -> int:
    ap = argparse.ArgumentParser(description="Render one polygon scene to mp4")
    ap.add_argument("--plan", required=True, help="per-scene plan JSON (scene_plan.py output)")
    ap.add_argument("--audio", required=True, help="narration mp3 for this scene")
    ap.add_argument("--out", required=True, help="output scene mp4 path")
    ap.add_argument("--chunks", type=int, default=1)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--quality", type=int, default=82)
    args = ap.parse_args()

    with open(args.plan, "r", encoding="utf-8") as f:
        plan = json.load(f)
    frames_dir = os.path.join(
        os.path.dirname(os.path.abspath(args.out)), "frames_cli")
    t0 = time.time()
    n = render_scene_frames(args.plan, frames_dir, args.fps, args.quality,
                            args.chunks)
    print(f"🎞️ {n}フレーム描画 ({time.time() - t0:.0f}秒)")
    stitch_scene(frames_dir, args.audio, args.out, args.fps)
    print(f"✅ '{args.out}' を保存しました。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
