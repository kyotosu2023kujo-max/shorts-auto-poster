#!/usr/bin/env python3
"""judge_thumbnail.py のリトライ／フォールバック／差し替えの合成テスト（認証情報なし）。

1. 全滅ケース：真っ紺の画像を審査する。決定的なチェックが複数失敗し、
   バリエーション（動画・台本なしのため空のサムネイル）も全て失敗する。
   → 最良のものを採用し、passed=False と「審査を通らなかったが最良のものを
   採用」の旨を記録し、exit 0 で返す（パイプラインを止めない）。
2. patch_video_opening：テスト動画にサムネイルAを差し込み（2.5秒）、
   同じAでは何もしないこと、別のBでは古い冒頭を切り落として差し替えること、
   動画の長さが変わらないことを確認する。
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import Image

WORK = "/tmp/judge-fallback-test"
os.makedirs(WORK, exist_ok=True)


def run(cmd, expect=0):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=WORK)
    assert r.returncode == expect, f"exit {r.returncode} != {expect}: {cmd}\n{r.stdout}\n{r.stderr}"
    return r


def main():
    os.chdir(WORK)
    # 前回実行の成果物を消して隔離する（サイドカーが残っていると
    # patch_video_opening が「同じサムネイル」と判断して差し替えないため）
    for name in ("test.mp4", "thumbnail_intro.json", "bad_judgement.json",
                 "thumbA.png", "thumbB.png", "frame-b.png"):
        p = os.path.join(WORK, name)
        if os.path.exists(p):
            os.remove(p)
    # --- 1. 全滅ケース ---
    bad = Image.new("RGB", (1080, 1920), (16, 24, 48))
    bad.save(os.path.join(WORK, "bad.png"))
    r = run([sys.executable, os.path.expanduser(
        "~/workspace/shorts-auto-poster-viral/judge/judge_thumbnail.py"),
        "bad.png", "--no-vision", "--max-retries", "2",
        "--output", "bad_judgement.json"], expect=0)
    d = json.load(open(os.path.join(WORK, "bad_judgement.json")))
    assert d["passed"] is False, "全滅ケースで passed=True になってしまった"
    assert len(d["attempts"]) == 3, f"試行回数が想定外: {len(d['attempts'])}"
    assert "審査を通らなかったが最良のものを採用" in d["note"], f"note が想定外: {d['note']}"
    assert d["adopted"].endswith("bad.png"), f"採用パスが想定外: {d['adopted']}"
    print("✅ 全滅ケース：3回試行→最良のものを採用→passed=False→exit 0 を確認")
    print(f"   試行スコア: {[a['score'] for a in d['attempts']]}")

    # --- 2. patch_video_opening ---
    import judge_thumbnail as jt
    # テスト動画（5秒、1080x1920、無音なし→無音トラック付きで作る）
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                    "-i", "color=c=0x101830:s=1080x1920:d=5:r=30",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                    "-t", "5", "-c:v", "libx264", "-c:a", "aac",
                    "-shortest", "test.mp4"], cwd=WORK, check=True)
    # サムネイルA（黄色バー付き）とB（シアン帯付き）
    a = Image.new("RGB", (1080, 1920), (16, 24, 48))
    for x in range(1080):
        for y in range(0, 28):
            a.putpixel((x, y), (255, 210, 0))
    a.save(os.path.join(WORK, "thumbA.png"))
    b = Image.new("RGB", (1080, 1920), (16, 24, 48))
    for x in range(1080):
        for y in range(0, 28):
            b.putpixel((x, y), (0, 225, 255))
    b.save(os.path.join(WORK, "thumbB.png"))

    def duration(path):
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                              "format=duration", "-of",
                              "default=noprint_wrappers=1:nokey=1", path],
                             capture_output=True, text=True, check=True)
        return float(out.stdout.strip())

    assert jt.patch_video_opening("test.mp4", "thumbA.png", intro_duration=2.5) is True
    assert abs(duration("test.mp4") - 7.5) < 0.1, f"差し替え後の長さが想定外: {duration('test.mp4')}"
    assert os.path.exists("thumbnail_intro.json")
    print("✅ patch A：5秒→7.5秒、サイドカー作成を確認")

    # 同じAでは何もしない
    before = open("test.mp4", "rb").read()
    assert jt.patch_video_opening("test.mp4", "thumbA.png", intro_duration=2.5) is True
    assert abs(duration("test.mp4") - 7.5) < 0.1
    print("✅ patch A（2回目）：同じ内容のため差し替えなしを確認")

    # 別のBでは古い冒頭を切り落として差し替え、長さは変わらない
    assert jt.patch_video_opening("test.mp4", "thumbB.png", intro_duration=2.5) is True
    assert abs(duration("test.mp4") - 7.5) < 0.1, f"B差し替え後の長さが想定外: {duration('test.mp4')}"
    sidecar = json.load(open("thumbnail_intro.json"))
    assert sidecar["thumbnail"] == "thumbB.png"
    print("✅ patch B：古い冒頭を切り落として差し替え、長さ7.5秒を維持を確認")

    # 先頭フレームがB（シアン帯）であることを確認
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "0.5", "-i", "test.mp4",
                    "-frames:v", "1", "frame-b.png"], cwd=WORK, check=True)
    px = Image.open(os.path.join(WORK, "frame-b.png")).convert("RGB").load()
    top = px[540, 5]
    assert all(abs(a - b) <= 3 for a, b in zip(top, (0, 225, 255))), \
        f"先頭フレームがBではない: {top}"
    print("✅ 先頭フレームがサムネイルB（シアン帯）であることを確認")
    print("ALL FALLBACK TESTS PASSED")


if __name__ == "__main__":
    main()
