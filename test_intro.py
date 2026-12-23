#!/usr/bin/env python3
"""build_video.py の冒頭サムネイル挿入の合成テスト（認証情報なし）。

- 偽のシーンクリップ（単色＋文字）2本を作る
- build_intro_thumbnail を呼び、thumbnail.png と thumbnail_intro.json が
  作られることを確認する
- 冒頭に 2.5 秒のサムネイルクリップ＋無音を差し込み、連結して書き出す
- 出力動画の長さと、冒頭フレームがサムネイルであることを確認する
"""
import json
import os
import subprocess
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from moviepy.editor import ColorClip, CompositeVideoClip, ImageClip
from moviepy.audio.AudioClip import AudioClip
import numpy as np

import build_video as bv


def main():
    workdir = "/tmp/intro-test"
    os.makedirs(workdir, exist_ok=True)
    os.chdir(workdir)
    # build_thumbnail が読むアイコンとフォントの在りか
    for name in ("youtubeicon.png",):
        src = os.path.expanduser("~/workspace/shorts-auto-poster-viral/spectrum/youtubeicon.png")
        if os.path.exists(src) and not os.path.exists(name):
            import shutil
            shutil.copy(src, name)

    script = types.SimpleNamespace(
        title="テスト：ドアを変えたら当たる確率が2倍になる話 #Shorts",
        hook="ドアを変えたら当たる確率が2倍になる話",
        key_facts=["変えると当たる確率は3分の2、変えないと3分の1（＝2倍の差）"],
    )
    # 偽のシーンクリップ2本（1080x1920、3秒ずつ）
    scene_clips = []
    for i, color in enumerate([(30, 60, 120), (120, 30, 60)]):
        clip = ColorClip(size=(1080, 1920), color=color, duration=3.0)
        scene_clips.append(clip)
    temp_files = []

    out = bv.build_intro_thumbnail(script, scene_clips, temp_files)
    assert out == "thumbnail.png", f"戻り値が想定外: {out}"
    assert os.path.exists("thumbnail.png"), "thumbnail.png が作られていない"
    assert os.path.exists("thumbnail_meta.json"), "thumbnail_meta.json が作られていない"
    assert os.path.exists("thumbnail_intro.json"), "thumbnail_intro.json が作られていない"
    sidecar = json.load(open("thumbnail_intro.json"))
    assert sidecar["duration"] == 2.5, f"サイドカーの秒数が想定外: {sidecar}"
    assert sidecar["thumbnail"] == "thumbnail.png"
    assert len(sidecar["sha256"]) == 64
    print("✅ build_intro_thumbnail: thumbnail.png + meta + sidecar を確認")

    # 冒頭への挿入（build_main と同じ手順）
    intro_dur = 2.5
    intro_clip = ImageClip("thumbnail.png").set_duration(intro_dur)
    audio_clips = [
        AudioClip(make_frame=bv._silent_stereo_frame, duration=intro_dur, fps=44100),
        AudioClip(make_frame=bv._silent_stereo_frame, duration=3.0, fps=44100),
        AudioClip(make_frame=bv._silent_stereo_frame, duration=3.0, fps=44100),
    ]
    clips = [intro_clip] + scene_clips
    from moviepy.editor import concatenate_videoclips, concatenate_audioclips
    final = concatenate_videoclips(clips, method="compose")
    final = final.set_audio(concatenate_audioclips(audio_clips))
    assert abs(final.duration - 8.5) < 0.1, f"合計長が想定外: {final.duration}"
    final.write_videofile("intro-test.mp4", fps=30, codec="libx264",
                          audio_codec="aac", verbose=False, logger=None)
    print(f"✅ 連結動画の長さ: {final.duration:.1f}秒（期待 8.5秒）")

    # 冒頭フレームがサムネイル（黄色いブランドバー）であることを確認
    from PIL import Image
    for t in (0.5, 1.5, 2.4):
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(t),
                        "-i", "intro-test.mp4", "-frames:v", "1",
                        f"frame-{t}.png"], check=True)
        px = Image.open(f"frame-{t}.png").convert("RGB").load()
        top = [px[x, 5] for x in range(0, 1080, 50)]
        yellow = sum(1 for p in top if p[0] > 220 and p[1] > 170 and p[2] < 110)
        assert yellow >= len(top) * 0.8, f"t={t} の上部に黄色バーがない（{yellow}/{len(top)}）"
        print(f"✅ t={t}s: サムネイル（黄色ブランドバー）を確認")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "3.0",
                    "-i", "intro-test.mp4", "-frames:v", "1", "frame-3.0.png"], check=True)
    px = Image.open("frame-3.0.png").convert("RGB").load()
    center = px[540, 960]
    assert all(abs(a - b) <= 3 for a, b in zip(center, (30, 60, 120))), \
        f"t=3.0s がシーン1の色ではない: {center}"
    print("✅ t=3.0s: シーン1（紺）に切り替わっていることを確認")
    print("ALL INTRO TESTS PASSED")


if __name__ == "__main__":
    main()
