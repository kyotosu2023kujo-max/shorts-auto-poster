import asyncio
import json
import math
import os
import random
import subprocess
import time
import urllib.parse
import urllib.request
import edge_tts
import librosa
import numpy as np
from moviepy.editor import (
    AudioFileClip,
    ColorClip,
    CompositeVideoClip,
    ImageClip,
    ImageSequenceClip,
    VideoFileClip,
    concatenate_videoclips,
    vfx,
)
from moviepy.audio.AudioClip import AudioClip, CompositeAudioClip
from PIL import Image, ImageDraw, ImageFont

from scenario import DetailedScript, Scene, generate_script

# --- 定数・パス設定 ---
CONFIG_FILE = "video_style_config.json"
PEXELS_API_KEY = os.environ.get("PEXELS_API_KEY", "")
PIXABAY_API_KEY = os.environ.get("PIXABAY_API_KEY", "")
OUTPUT_VIDEO_PATH = "output_shorts.mp4"
VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
ICON_PATH = "youtubeicon.png"

# 安定動作するニューラル音声リスト（男性・女性を動画ごとにランダム選定）
AVAILABLE_VOICES = [
    "ja-JP-KeitaNeural",   # 落ち着いた男性（解説・暴露向き）
    "ja-JP-NanamiNeural",  # 明瞭な女性アナウンサー声
]

# 抽象フォールバック用キーワード群（テーマがマニアックすぎて全滅したときの保険）
FALLBACK_QUERIES = [
    "dark abstract background",
    "space galaxy mystery",
    "science laboratory motion",
    "microscope cells biology",
    "dramatic cinematic light",
]

# --- Wikimedia Commons 画像（2026-12-31 方向転換） ---
# サムネイル・ポリゴンアニメを廃止し、MoviePy シーンの主素材を
# Wikimedia Commons の高クオリティ画像にする。キー不要・無料。
# Pexels/Pixabay の動画は、Wikimedia で使える画像が無かったときだけの
# フォールバック。帰属情報は wikimedia-attribution.json に記録する。
WIKIMEDIA_WIDTH = 1600  # 取得するサムネイル幅。1080x1920 のカバーに耐える解像度
WIKIMEDIA_ATTRIBUTION_FILE = "wikimedia-attribution.json"

try:
    from fetch_wikimedia import download_image as _wikimedia_download
    from fetch_wikimedia import search_commons as _wikimedia_search
except Exception as _wikimedia_import_error:  # pragma: no cover
    _wikimedia_search = None
    _wikimedia_download = None
    print(f"⚠️ fetch_wikimedia の読み込みに失敗 ({_wikimedia_import_error})。Wikimedia取得は無効。")

# --- 演出設定の読み込み（デフォルト値フォールバック付き） ---
DEFAULT_CONFIG = {
    "voice_rate": "+45%",          # 圧縮雑学風：テンポの速い読み上げ
    "voice_volume_boost": 1.5,
    "max_cut_duration": 1.5,       # 圧縮雑学風：短めのカットでテンポアップ
    "zoom_ratio": 0.15,
    "font_size": 68,
    "subtitle_y_offset": 680,
    "subtitle_bg_box": True,
    "subtitle_bg_opacity": 180,
    "spectrum_box_size": 340,
    "spectrum_icon_size": 135,
    "spectrum_y_offset": 450,
    # --- スペクトラムのダイナミズム（2026-12-21強化） ---
    "spectrum_bar_power": 0.7,          # バー長のカーブ（小さいほど静かな音も見える。1.0で線形）
    "spectrum_max_bar_ratio": 0.28,     # バー最大長／ボックスサイズ（0.16→0.28でレンジ拡大）
    "spectrum_attack": 0.85,            # 立ち上がりの追従率（速いほど音に鋭く反応）
    "spectrum_release": 0.10,           # 減衰の追従率
    "spectrum_pulse_amount": 0.07,      # ビートパルス：音量に合わせたアイコン拡大率（最大+7%）
    "spectrum_rotation_deg_per_sec": 0.0,  # バーリングの回転速度（度／秒。参考映像に回転はないため0）
    # --- スペクトラムの帯域・配色（2026-12-21修正、2026-12-22圧縮雑学風に変更） ---
    # ナレーション音声は約9kHz以上にほぼエネルギーがないため、メル帯域の
    # 上端が死にバーになる。声の帯域（100Hz〜8kHz）に絞って40本に再配分する。
    "spectrum_freq_min": 100.0,         # メル帯域の下端（Hz）
    "spectrum_freq_max": 8000.0,        # メル帯域の上端（Hz）
    # 配色は単色（圧縮雑学の通常動画の円形バーはチャコールの単色）。
    # 白系は骨みたいに見えるため、明るいシアンの単色にする。黄色は使わない。
    "spectrum_bar_color": [0, 225, 255],  # バーの色（明るいシアンの単色）
    "spectrum_idle_sway": 2.0,         # 無音区間のアイドリングの揺れ（px。0で無効）
    # --- スペクトラムの偏在（2026-12-22） ---
    # 40本全部が上がると変に見えるため、最もエネルギーの強い方向を中心に
    # 幅 focus_width_deg のなだらかな山型の窓を掛け、長いバーが一部の
    # 扇形だけに出るようにする。中心は音に合わせてゆっくり移動する。
    "spectrum_focus_width_deg": 150.0,  # フォーカス窓の幅（度）
    "spectrum_focus_floor": 0.2,        # 窓の外のバーの重みの下限（0で完全に消える）
    "spectrum_focus_smooth": 0.08,      # 中心の移動の平滑化（1フレームあたりの追従率）
    "opening_flash_enabled": True,
    "default_subtitle_color": "yellow",
    # --- バズり演出 ---
    "hook_font_size": 88,              # フックシーンのテロップ文字サイズ
    "hook_subtitle_color": "red",      # フックシーンのテロップ色
    "opening_flash_duration": 0.25,    # 冒頭フラッシュの長さ（秒）
    "ending_clip_duration": 2.0,       # ループ結末クリップの長さ（秒）
    # --- 圧縮雑学風 ---
    "target_duration_seconds": 55,     # 目標の長さ（秒）。55秒前後
    "transition_flash_enabled": True,  # シーン切替時の短いフラッシュ
    "transition_flash_duration": 0.12, # 切替フラッシュの長さ（秒）
    "transition_flash_opacity": 0.35,  # 切替フラッシュの不透明度
    # --- 圧縮雑学風：MoviePyテンプレート強化 ---
    "cut_interval_seconds": 3.0,       # シーン内カットの間隔（秒）。2〜4秒が目安
    "zoom_punch_ratio": 0.12,          # 強調語でのズームパンチの倍率
    "zoom_punch_duration": 0.7,        # ズームパンチの長さ（秒）
    "zoom_step_ratio": 0.04,           # カットごとの交互ズームの倍率（従来ハードコード）
    "zoom_ramp_duration": 0.3,         # ベースのズーム倍率の切替をなだらかにする時間（秒）
    "subtitle_pop_in_duration": 0.15,  # 字幕のポップイン（フェードイン）の長さ（秒）
    "subtitle_highlight_color": "cyan",# 字幕の強調語ハイライト色
    "title_card_enabled": True,        # 冒頭タイトルカードの表示
    "title_card_duration": 1.2,        # タイトルカードの長さ（秒）
    # --- 冒頭サムネイル表示（2026-12-23） ---
    # 生成したサムネイル（1080x1920）を動画の冒頭に全画面で表示する。
    # サムネイル自体がタイトルを大きく含むため、有効なときはタイトルカードを
    # 出さない（置き換える）。サムネイル生成に失敗した場合はタイトルカードに
    # フォールバックする。審査で却下→最良のものを採用した場合も、その採用した
    # サムネイルを冒頭に表示する（差し替えは judge_thumbnail.py が行う）。
    "thumbnail_opening_enabled": False,  # 2026-12-31 方向転換：サムネイル廃止
    "thumbnail_opening_duration": 2.5,   # 冒頭サムネイルの表示秒数
    "brand_bg_color": [16, 24, 48],    # ハウススタイルの背景色（紺）
    "brand_accent_color": [255, 210, 0],# ハウススタイルのアクセント色（黄）
    "channel_name": "好奇心の集まるところ",
    "closing_card_enabled": True,      # 締めカードの表示（loop結末以外）
    "closing_card_duration": 2.0,      # 締めカードの長さ（秒）
    "transition_sfx_path": "",         # 切替時の効果音ファイル（空なら無音）
    "hook_sfx_path": "",               # 冒頭フックの効果音ファイル（空なら無音）
    "sfx_volume": 0.5,                 # 効果音の音量
    # --- ポリゴン描画（フェーズ1） ---
    "polygon_enabled": False,         # 2026-12-31 方向転換：ポリゴン廃止
    "polygon_fps": 24,                 # ポリゴン描画のfps
    "polygon_render_width": 1080,      # ポリゴン描画の幅
    "polygon_render_height": 1920,     # ポリゴン描画の高さ
    "polygon_parallel_chunks": 1,      # 描画の並列チャンク数（1=単一プロセス）
    "polygon_fallback": "moviepy",     # ポリゴン描画が失敗したときの代替エンジン
    "polygon_jpeg_quality": 82,        # フレームJPEGの品質
}


def load_style_config() -> dict:
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                config = {**DEFAULT_CONFIG, **loaded}
                print(f"⚙️ 演出設定 '{CONFIG_FILE}' を適用しました。")
                return config
        except Exception as e:
            print(f"⚠️ 設定ファイル読み込み失敗（デフォルト使用）: {e}")
    return DEFAULT_CONFIG.copy()


CONFIG = load_style_config()


def get_available_font(size: int = 72) -> ImageFont.FreeTypeFont:
    """Linux(Ubuntu)およびmacOS環境で確実に使える日本語フォントを探して返す"""
    font_candidates = [
        "/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf",
        "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/Library/Fonts/Arial Unicode.ttf",
    ]
    for font_path in font_candidates:
        if os.path.exists(font_path):
            try:
                return ImageFont.truetype(font_path, size)
            except Exception:
                continue

    local_font = "fallback_font.ttf"
    if not os.path.exists(local_font):
        try:
            url = "https://github.com/google/fonts/raw/main/ofl/notosansjp/NotoSansJP-Bold.ttf"
            urllib.request.urlretrieve(url, local_font)
        except Exception:
            pass

    if os.path.exists(local_font):
        return ImageFont.truetype(local_font, size)

    return ImageFont.load_default()


# --- 素材動画取得（Pexels & Pixabay ハイブリッド多重フォールバック） ---
def fetch_pexels_video(query: str, orientation: str, min_duration: float = 3.0) -> str:
    """Pexels APIから指定の向きで動画URLを取得"""
    if not PEXELS_API_KEY:
        return ""
    try:
        url = (
            f"https://api.pexels.com/videos/search?"
            f"query={urllib.parse.quote(query)}&orientation={orientation}&per_page=6"
        )
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": PEXELS_API_KEY,
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=8) as res:
            data = json.loads(res.read().decode("utf-8"))

        for v in data.get("videos", []):
            if v.get("duration", 0) < min_duration:
                continue
            video_files = v.get("video_files", [])
            for vf in sorted(video_files, key=lambda x: x.get("width", 0) * x.get("height", 0), reverse=True):
                link = vf.get("link")
                if link:
                    return link
    except Exception as e:
        print(f"⚠️ Pexels取得スキップ ({query}, {orientation}): {e}")
    return ""


def fetch_pixabay_video(query: str, min_duration: float = 3.0) -> str:
    """Pixabay APIからHD動画URLを取得"""
    if not PIXABAY_API_KEY:
        return ""
    try:
        url = (
            f"https://pixabay.com/api/videos/?"
            f"key={PIXABAY_API_KEY}&q={urllib.parse.quote(query)}&per_page=6"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as res:
            data = json.loads(res.read().decode("utf-8"))

        for hit in data.get("hits", []):
            if hit.get("duration", 0) < min_duration:
                continue
            videos = hit.get("videos", {})
            for quality in ["large", "medium", "small"]:
                link = videos.get(quality, {}).get("url")
                if link:
                    return link
    except Exception as e:
        print(f"⚠️ Pixabay取得スキップ ({query}): {e}")
    return ""


def download_file(url: str, output_path: str) -> bool:
    """URLからファイルをダウンロードする"""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as res:
            with open(output_path, "wb") as f:
                f.write(res.read())
        return os.path.exists(output_path) and os.path.getsize(output_path) > 0
    except Exception as e:
        print(f"⚠️ ダウンロード失敗 ({url}): {e}")
        return False


def download_best_video(queries: list[str], output_path: str, min_duration: float = 3.0) -> bool:
    """複数のクエリと多重フォールバック（Pexels縦・横、Pixabay）を試して動画をダウンロードする"""
    for q in queries:
        link = fetch_pexels_video(q, "portrait", min_duration)
        if link:
            if download_file(link, output_path):
                return True

    for q in queries:
        link = fetch_pexels_video(q, "landscape", min_duration)
        if link:
            if download_file(link, output_path):
                return True

    for q in queries:
        link = fetch_pixabay_video(q, min_duration)
        if link:
            if download_file(link, output_path):
                return True

    for q in FALLBACK_QUERIES:
        link = fetch_pexels_video(q, "portrait", min_duration)
        if link:
            if download_file(link, output_path):
                return True

    return False


def _wikimedia_license_rank(license_name: str) -> int:
    """ライセンスの優先度。パブリックドメイン/CC0 を最優先にする。"""
    name = (license_name or "").lower()
    if "public domain" in name or "cc0" in name:
        return 0
    if name.startswith("cc by") and "sa" not in name:
        return 1
    if "cc by-sa" in name:
        return 2
    return 3


def fetch_wikimedia_image(queries: list[str], output_path: str) -> dict | None:
    """Wikimedia Commons から使える画像を1枚取得する。

    queries を順に試し、最初に見つかった使える画像をダウンロードする。
    検索には filetype:bitmap を付け、書籍スキャン（PDF/DjVu）など
    ビットマップ写真・図版以外を弾く。タイトル一致（intitle:）を先に
    試して精度を上げ、ダメなら全文検索に落とす。長い自然文クエリは
    ヒットしにくいため、全文→先頭2語→先頭1語の順にも試す。
    候補内ではパブリックドメイン/CC0 を優先し、次に解像度の高いものを選ぶ。
    成功したら帰属情報の dict を返す。1枚も無ければ None。
    """
    if _wikimedia_search is None or _wikimedia_download is None:
        return None
    # 試す順番（上から順に、最初に当たったものを使う）:
    #   1. intitle: 全文（タイトル一致＝写っているものが確実。最も精度が高い）
    #   2. intitle: 先頭2語
    #   3. 全文（全文検索。説明文の語にも当たるため、関係の薄いものが混ざる）
    #   4. 先頭2語
    #   5. 先頭1語
    # クエリ単位で短縮するのではなく、短縮レベルごとに全クエリを回す
    # （関係の薄い短縮語が、他のクエリの全文より先に当たるのを防ぐ）。
    queries = [q for q in (queries or []) if q]

    def _intitle(q: str) -> str:
        return f'intitle:"{q}"' if " " in q else f"intitle:{q}"

    ordered: list[str] = []
    for q in queries:
        ordered.append(_intitle(q))
    for q in queries:
        words = q.split()
        if len(words) > 2:
            ordered.append(_intitle(" ".join(words[:2])))
    for q in queries:
        ordered.append(q)
    for q in queries:
        words = q.split()
        if len(words) > 2:
            ordered.append(" ".join(words[:2]))
    for q in queries:
        words = q.split()
        if len(words) > 1:
            ordered.append(words[0])
    seen = set()
    for variant in ordered:
        if variant in seen:
            continue
        seen.add(variant)
        try:
            results = _wikimedia_search(
                variant + " filetype:bitmap", limit=5, width=WIKIMEDIA_WIDTH
            )
        except Exception as e:
            print(f"⚠️ Wikimedia検索に失敗 ({variant}): {e}")
            time.sleep(0.5)
            continue
        # 検索の合間に少し間を置く（Commons の混雑エラーを減らす）
        time.sleep(0.5)
        usable = [
            r for r in results
            if r.get("image_url")
            and (r.get("width") or 0) >= 800
            and (r.get("height") or 0) >= 500
            and not (r.get("title", "").lower().endswith((".pdf", ".djvu")))
            and "icon" not in r.get("title", "").lower()
            and "logo" not in r.get("title", "").lower()
        ]
        if not usable:
            continue
        usable.sort(key=lambda r: (
            _wikimedia_license_rank(r.get("license", "")),
            -(r.get("width") or 0),
        ))
        item = usable[0]
        try:
            size = _wikimedia_download(item["image_url"], output_path)
        except Exception as e:
            print(f"⚠️ Wikimediaダウンロードに失敗 ({item.get('title')}): {e}")
            continue
        if size <= 0 or not os.path.exists(output_path):
            continue
        try:
            with Image.open(output_path) as im:
                im.verify()
        except Exception as e:
            print(f"⚠️ Wikimedia画像が壊れています ({item.get('title')}): {e}")
            continue
        print(f"🖼️ Wikimedia: {item.get('title')} ({item.get('license') or 'ライセンス不明'}, {size} bytes)")
        return {
            "title": item.get("title", ""),
            "page_url": item.get("page_url", ""),
            "image_url": item.get("image_url", ""),
            "license": item.get("license", ""),
            "license_url": item.get("license_url", ""),
            "artist": item.get("artist", ""),
            "credit": item.get("credit", ""),
            "query": variant,
            "local_path": output_path,
            "size_bytes": size,
        }
    return None


def image_cover_clip(image_path: str, duration: float) -> ImageClip:
    """静止画を 1080x1920 にカバー（中央クロップ）して ImageClip にする。"""
    with Image.open(image_path) as im:
        im = im.convert("RGB")
        w, h = im.size
        scale = max(VIDEO_WIDTH / w, VIDEO_HEIGHT / h)
        nw, nh = int(round(w * scale)), int(round(h * scale))
        im = im.resize((nw, nh), Image.Resampling.LANCZOS)
        x0 = (nw - VIDEO_WIDTH) // 2
        y0 = (nh - VIDEO_HEIGHT) // 2
        im = im.crop((x0, y0, x0 + VIDEO_WIDTH, y0 + VIDEO_HEIGHT))
        frame = np.asarray(im)
    return ImageClip(frame).set_duration(duration)


async def generate_voice(text: str, output_path: str, voice: str) -> float:
    """Edge TTSを使用して音声を生成し、音声の長さを秒数で返す"""
    communicate = edge_tts.Communicate(text, voice, rate=CONFIG["voice_rate"])
    await communicate.save(output_path)
    
    y, sr = librosa.load(output_path, sr=None)
    duration = librosa.get_duration(y=y, sr=sr)
    return duration


def create_text_image(text: str, font: ImageFont.FreeTypeFont, text_color="yellow", bg_box=True,
                      highlight_word: str = "", highlight_color: str = "cyan") -> Image.Image:
    """字幕用のテキスト画像を生成する。
    highlight_word が text に含まれる場合、その語だけ highlight_color で描く（キネティック字幕風）。
    """
    padding_x = 30
    padding_y = 20

    dummy_img = Image.new("RGBA", (1080, 300), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy_img)

    lines = text.split("\n")
    max_w = 0
    total_h = 0
    line_heights = []

    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        max_w = max(max_w, w)
        line_heights.append(h)
        total_h += h + 10

    img_w = max_w + padding_x * 2
    img_h = total_h + padding_y * 2

    img = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    if bg_box:
        opacity = CONFIG["subtitle_bg_opacity"]
        draw.rounded_rectangle(
            [(0, 0), (img_w, img_h)],
            radius=15,
            fill=(0, 0, 0, opacity)
        )

    def draw_outlined(x: int, y: int, s: str, fill):
        for adj_x in [-3, 0, 3]:
            for adj_y in [-3, 0, 3]:
                draw.text((x + adj_x, y + adj_y), s, font=font, fill=(0, 0, 0, 255))
        draw.text((x, y), s, font=font, fill=fill)

    y_text = padding_y
    for i, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=font)
        w = bbox[2] - bbox[0]
        x_text = (img_w - w) // 2

        draw_outlined(x_text, y_text, line, text_color)

        # 強調語がこの行にあれば、その部分だけ別色で上書きする
        if highlight_word and highlight_word in line:
            prefix = line.split(highlight_word)[0]
            offset_x = draw.textlength(prefix, font=font) if prefix else 0
            draw_outlined(x_text + int(offset_x), y_text, highlight_word, highlight_color)

        y_text += line_heights[i] + 10

    return img


def find_emphasis_times(narration: str, words: list, duration: float,
                        punch_duration: float) -> list:
    """強調語の出現位置（文字位置の割合）から、ズームパンチの中心時刻を推定する。"""
    times = []
    if not narration or duration <= 0:
        return times
    for w in words or []:
        if not w:
            continue
        pos = narration.find(w)
        if pos < 0:
            continue
        center = (pos + len(w) / 2) / len(narration) * duration
        half = punch_duration / 2
        if duration > punch_duration:
            center = max(half, min(duration - half, center))
        else:
            center = duration / 2
        times.append(round(center, 2))
    return sorted(set(times))


def _zoomed_segment(clip, ratio: float):
    """クリップを ratio だけズームし、元のサイズに中央クロップして返す。"""
    if ratio <= 0:
        return clip
    zoomed = clip.resize(1 + ratio)
    w, h = zoomed.size
    x1 = max(0, (w - VIDEO_WIDTH) // 2)
    y1 = max(0, (h - VIDEO_HEIGHT) // 2)
    return zoomed.crop(x1=x1, y1=y1, x2=x1 + VIDEO_WIDTH, y2=y1 + VIDEO_HEIGHT)


def generate_spectrum_overlay(
    audio_path: str, duration: float, box_size: int, icon_diameter: int, fps: int = 30,
    bar_power: float = 0.7, max_bar_ratio: float = 0.28,
    attack: float = 0.85, release: float = 0.10,
    pulse_amount: float = 0.07, bar_color=(0, 225, 255),
    rotation_deg_per_sec: float = 0.0,
    freq_min: float = 100.0, freq_max: float = 8000.0,
    idle_sway: float = 2.0,
    focus_width_deg: float = 150.0, focus_floor: float = 0.2,
    focus_smooth: float = 0.08,
) -> ImageSequenceClip:
    """スペクトラムアナライザーを動的生成。アイコンの周りに音声連動の円形バーを描く。

    旧実装はRMS（全体の音量ひとつ）で40本すべてのバーを同じ長さにしていたが、
    ここではメルスペクトログラム（n_mels=40、バー40本に対応）で周波数帯域ごとに
    エネルギーを取り、バー1本1本が別々に動くようにする。
    ダイナミズム強化（2026-12-21）：バーの最大長を伸ばしてレンジを拡大し、
    アタックを速くして音の立ち上がりに鋭く反応させる。さらに全体の音量に
    合わせてアイコンがわずかに脈打つ。アイコンが無い場合は白系の円、音声が
    読めない・無音の場合はバーを最小長で描くフォールバックで動き続ける。
    帯域の絞り込み（2026-12-21修正）：ナレーション音声は約9kHz以上に
    ほぼエネルギーがなく、全帯域（0〜sr/2）に40本を割り当てると上位
    3バンドが死にバーになっていたため、声の帯域（100Hz〜8kHz）に
    絞って再配分する。無音区間でも完全に止まって見えないよう、
    最小長に小さなアイドリングの揺れを加える。
    圧縮雑学風（2026-12-22）：通常動画「海中に両生類が一匹も存在しない理由」
    0:35付近の円形バーに似せる。色は単色（参考映像は淡いグレー背景に
    チャコールの単色）。白系は骨みたいに見えるため、明るいシアンの単色に
    する。バーは1本の連続した棒（断片にはしない）。リングの回転はしない
    （参考映像にもない）。音声エネルギーのある帯域だけバーが伸びる。
    偏在（2026-12-22）：40本全部が上がると変に見えるため、最もエネルギー
    の強い方向を中心に幅120度程度のなだらかな山型の窓を掛け、長いバーが
    一部の扇形だけに出るようにする。中心は音に合わせてゆっくり移動する。
    窓の外のバーも重みの下限とアイドリングの揺れで短く動き続ける。
    """
    icon_size = (icon_diameter, icon_diameter)

    if os.path.exists(ICON_PATH):
        icon_raw = Image.open(ICON_PATH).convert("RGBA")
    else:
        icon_raw = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
        draw_ico = ImageDraw.Draw(icon_raw)
        draw_ico.ellipse((5, 5, 155, 155), fill=(0, 200, 255, 255))

    icon_raw = icon_raw.resize(icon_size, Image.Resampling.LANCZOS)

    mask = Image.new("L", icon_size, 0)
    draw_mask = ImageDraw.Draw(mask)
    draw_mask.ellipse((0, 0, icon_size[0], icon_size[1]), fill=255)

    icon_img = Image.new("RGBA", icon_size, (0, 0, 0, 0))
    icon_img.paste(icon_raw, (0, 0), mask)

    num_bars = 40
    total_frames = max(1, int(duration * fps))

    # バンドごとのエネルギー [num_bars, total_frames]（0〜1）。各バンド独立の値。
    band_energy = np.zeros((num_bars, total_frames))
    try:
        y, sr = librosa.load(audio_path)
        hop_length = max(1, int(sr / fps))
        # 声の帯域に絞る（fmin/fmax）。全帯域にすると上位バンドに
        # エネルギーがなく死にバーになる（ナレーションは約9kHz以上がほぼ無音）。
        mel = librosa.feature.melspectrogram(
            y=y, sr=sr, n_mels=num_bars, hop_length=hop_length,
            fmin=freq_min, fmax=min(freq_max, sr / 2),
        )
        mel_max = float(np.max(mel)) if mel.size else 0.0
        if mel_max > 0:
            mel_db = librosa.power_to_db(mel, ref=mel_max)
            # dBを0〜1に変換（-80dB以下を0、0dBを1）。バンド間で共通の尺度なので
            # 低い帯域と高い帯域でバーの長さも動きも変わる。
            mel_norm = np.clip((mel_db + 80.0) / 80.0, 0.0, 1.0)
            n = min(mel_norm.shape[1], total_frames)
            if n > 0:
                band_energy[:, :n] = mel_norm[:, :n]
        # 無音（mel_max == 0）の場合はゼロのまま。ref=0 で power_to_db を呼ぶと
        # 0dB扱いになって全バーが最大長になるため、ここでは呼ばない。
    except Exception as e:
        print(f"⚠️ スペクトラム解析に失敗しました ({e})。無音として描画します。")

    # バーごとの平滑化：速いアタック・遅いリリースの指数平滑。
    # 立ち上がりはすぐ追従し、減衰はゆっくりにしてガタつきを抑える。
    smoothed = np.zeros_like(band_energy)
    prev = np.zeros(num_bars)
    for t in range(total_frames):
        cur = band_energy[:, t]
        coef = np.where(cur >= prev, attack, release)
        prev = coef * cur + (1.0 - coef) * prev
        smoothed[:, t] = prev
    # べき乗でカーブを付ける（0.7乗：静かな音も見えつつ、大きい音との差が付く）
    smoothed = np.power(smoothed, bar_power)

    # ビートパルス用：全バンドの平均エネルギー（0〜1）。アイコンの拡大率に使う。
    overall = smoothed.mean(axis=0) if total_frames else np.zeros(1)

    # 偏在フォーカス：各フレームで最もエネルギーの強い方向を中心とする。
    # エネルギー二乗重みの円周平均で中心を求め、指数平滑でゆっくり追従させる
    # （フレームごとに跳ばないようにする）。無音時は中心を維持する。
    bar_angles = np.deg2rad(np.arange(num_bars) * (360.0 / num_bars))
    focus_centers = np.zeros(total_frames)
    _center = 0.0
    for t in range(total_frames):
        e = smoothed[:, t]
        w = np.power(e, 2.0)
        s = float(w.sum())
        if s > 1e-9:
            target = math.atan2(float(np.sum(w * np.sin(bar_angles))),
                                float(np.sum(w * np.cos(bar_angles))))
        else:
            target = _center
        if t == 0:
            _center = target
        else:
            d = (target - _center + math.pi) % (2 * math.pi) - math.pi
            _center = _center + focus_smooth * d
        focus_centers[t] = _center
    half_focus = np.deg2rad(focus_width_deg / 2.0)

    radius_base = int(icon_diameter * 0.58)
    center_x = box_size / 2
    center_y = box_size / 2
    # バーの先端がボックスからはみ出して切れないよう、最大長をボックス内に収める
    max_bar_length = min(int(box_size * max_bar_ratio), int(center_x - radius_base))

    frames = []
    for i in range(total_frames):
        frame_img = Image.new("RGBA", (box_size, box_size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(frame_img)

        # バーリング全体の緩やかな回転（シーン内で0から始まる）
        rot = np.deg2rad(rotation_deg_per_sec * (i / fps))
        focus_center = float(focus_centers[i])

        for b in range(num_bars):
            angle = (360 / num_bars) * b
            rad = np.deg2rad(angle) + rot

            # 偏在：フォーカス中心からの角距離でなだらかな山型の窓を掛ける。
            # 中心付近だけ重みが1に近く、離れるほど下限（focus_floor）に近づく。
            # これで長いバーが一部の扇形だけに出る。
            d_ang = (rad - focus_center + math.pi) % (2 * math.pi) - math.pi
            ad = abs(d_ang)
            if ad < half_focus:
                win = 0.5 * (1.0 + math.cos(math.pi * ad / half_focus))
            else:
                win = 0.0
            weight = focus_floor + (1.0 - focus_floor) * win

            volume = float(smoothed[b, i]) * weight
            # アイドリングの揺れ：無音区間でもバーが完全に止まって見えないよう、
            # 最小長にバーごとの位相をずらした小さなサイン波を加える（控えめに）。
            if idle_sway > 0:
                sway = idle_sway * (0.5 + 0.5 * math.sin(2 * math.pi * 0.8 * (i / fps) + b * 0.9))
            else:
                sway = 0.0
            bar_len = int(max(6 + sway, volume * max_bar_length))

            start_r = radius_base

            # バーは1本の連続した棒（断片にはしない）。
            bar_width = 7
            end_r = start_r + bar_len
            dir_x, dir_y = float(np.cos(rad)), float(np.sin(rad))
            perp_x, perp_y = -dir_y, dir_x
            hw = bar_width / 2
            color = (int(bar_color[0]), int(bar_color[1]), int(bar_color[2]), 235)
            corners = [
                (center_x + start_r * dir_x - hw * perp_x, center_y + start_r * dir_y - hw * perp_y),
                (center_x + end_r * dir_x - hw * perp_x, center_y + end_r * dir_y - hw * perp_y),
                (center_x + end_r * dir_x + hw * perp_x, center_y + end_r * dir_y + hw * perp_y),
                (center_x + start_r * dir_x + hw * perp_x, center_y + start_r * dir_y + hw * perp_y),
            ]
            draw.polygon(corners, fill=color)

        # アイコンのビートパルス：全体の音量に合わせてわずかに拡大縮小
        pulse_scale = 1.0 + pulse_amount * float(overall[i])
        if pulse_scale > 1.0:
            ps = max(1, int(icon_diameter * pulse_scale))
            icon_frame = icon_img.resize((ps, ps), Image.Resampling.LANCZOS)
        else:
            icon_frame = icon_img
        icon_x = center_x - icon_frame.size[0] / 2
        icon_y = center_y - icon_frame.size[1] / 2
        frame_img.paste(icon_frame, (int(icon_x), int(icon_y)), icon_frame)

        frames.append(np.array(frame_img))

    clip = ImageSequenceClip(frames, fps=fps)
    return clip.set_duration(duration)


def _make_zoom_scale_fn(levels, ramp_duration):
    """区間ごとの目標倍率 levels=[(開始, 終了, 倍率), ...] から、
    時刻 t におけるズーム倍率を返す関数を作る。
    境界ではランプ幅だけコサイン曲線でなだらかにつなぐ。
    ランプの半幅は「ランプ幅の半分」「前後の区間の長さの半分」の
    小さい方にし、短い区間でもランプが重ならないようにする。"""
    bounds = []
    for i in range(1, len(levels)):
        b = levels[i][0]
        s_prev = levels[i - 1][2]
        s_next = levels[i][2]
        if s_prev == s_next:
            continue
        prev_len = levels[i - 1][1] - levels[i - 1][0]
        next_len = levels[i][1] - levels[i][0]
        h = min(ramp_duration / 2.0, prev_len / 2.0, next_len / 2.0)
        if h <= 0:
            continue
        bounds.append((b, s_prev, s_next, h))

    def scale_at(t):
        for b, s_prev, s_next, h in bounds:
            if b - h <= t <= b + h:
                x = (t - (b - h)) / (2.0 * h)
                w = 0.5 - 0.5 * math.cos(math.pi * x)
                return s_prev + (s_next - s_prev) * w
        for a, e, s in levels:
            if a <= t < e:
                return s
        return levels[-1][2] if levels else 1.0

    return scale_at


def _zoom_frame(frame, scale):
    """フレームを scale 倍に拡大し、中央を元のサイズにクロップする。
    scale が 1.0 ならそのまま返す。"""
    if scale <= 1.0 + 1e-9:
        return frame
    if frame.dtype != np.uint8:
        # ColorClip のフレームは int64 になることがあり、Image.fromarray が
        # 扱えず TypeError になる（Pexels 未取得時の単色背景で発生し、ビルド
        # 全体がクラッシュする）。uint8 に正規化してから処理する。
        frame = np.clip(frame, 0, 255).astype(np.uint8)
    img = Image.fromarray(frame)
    w, h = img.size
    nw, nh = int(round(w * scale)), int(round(h * scale))
    resized = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = (nw - w) // 2
    y0 = (nh - h) // 2
    return np.asarray(resized.crop((x0, y0, x0 + w, y0 + h)))


def build_scene_video(bg_clip, duration: float, narration: str, emphasis_words: list):
    """シーンの背景映像を作る。MoviePyの範囲でのテンプレート強化：
    - 2〜4秒ごとの細かいカット（交互にわずかにズームを変えてカット感を出す）
    - 強調語のタイミングで軽くズームインするズームパンチ
    カクカク修正（2026-12-23）：従来は区間ごとに _zoomed_segment で
    一定倍率にし、区間の境目で倍率が1フレームで4%・12%変わるため、
    背景が3秒ごと＋強調語のたびにジャンプして見えていた（実動画で測定し、
    境界の前後フレームの最適倍率が 1.04/0.96・1.12/1.08/0.93/0.90 と
    コードの倍率に一致することを確認）。区間を切り分けてつなぐのをやめ、
    シーン全体に1本の連続したズーム（ケン・バーンズ風）を掛ける。
    ベースの交互ズーム（4%）は境界をコサイン曲線でなだらかにつなぎ、
    ズームパンチ（12%）は区間ではなく強調語を中心としたなめらかな
    コサインの山（パルス）として加算する。どちらも1フレームでの段差を
    作らない。テンポ感（3秒ごとのうねり・強調語での寄り）は残す。
    """
    cut_interval = CONFIG.get("cut_interval_seconds", CONFIG.get("max_cut_duration", 3.0))
    punch_ratio = CONFIG.get("zoom_punch_ratio", 0.12)
    punch_duration = CONFIG.get("zoom_punch_duration", 0.7)
    step_ratio = CONFIG.get("zoom_step_ratio", 0.04)
    ramp_duration = CONFIG.get("zoom_ramp_duration", 0.3)
    punch_times = find_emphasis_times(narration, emphasis_words, duration, punch_duration)

    # ベース：3秒ごとの交互ズーム（1.00 / 1.00+step_ratio）。境界はコサインでつなぐ。
    base_levels = []
    t = 0.0
    idx = 0
    while t < duration:
        nxt = min(t + cut_interval, duration)
        if nxt - t < 0.05:
            break
        scale = 1.0 + step_ratio if idx % 2 == 1 else 1.0
        base_levels.append((t, nxt, scale))
        t = nxt
        idx += 1
    if not base_levels:
        return bg_clip
    base_at = _make_zoom_scale_fn(base_levels, ramp_duration)

    def scale_at(t):
        s = base_at(t)
        # ズームパンチ：強調語を中心としたなめらかなコサインの山。
        # 両端で微分が0になるので、パンチの出入りにも段差ができない。
        half = punch_duration / 2.0
        for c in punch_times:
            if c - half <= t <= c + half:
                x = (t - (c - half)) / punch_duration
                bump = 0.5 - 0.5 * math.cos(2.0 * math.pi * x)
                s *= (1.0 + punch_ratio * bump)
        return s

    def _apply_zoom(get_frame, t):
        return _zoom_frame(get_frame(t), scale_at(t))

    return bg_clip.fl(_apply_zoom)


def _wrap_text(text: str, width: int) -> str:
    """指定文字数で折り返す。"""
    lines = []
    for i in range(0, len(text), width):
        lines.append(text[i:i + width])
    return "\n".join(lines) or text


def build_title_card(title: str, duration: float, temp_files: list):
    """ハウススタイルの冒頭タイトルカード。ブランド背景＋アクセントバー＋タイトル＋チャンネル名。"""
    bg_color = tuple(CONFIG.get("brand_bg_color", [16, 24, 48]))
    accent_color = tuple(CONFIG.get("brand_accent_color", [255, 210, 0]))
    card = ColorClip(size=(VIDEO_WIDTH, VIDEO_HEIGHT), color=bg_color, duration=duration)
    layers = [card]

    accent = ColorClip(size=(VIDEO_WIDTH, 16), color=accent_color, duration=duration)
    accent = accent.set_position(("center", 400))
    layers.append(accent)

    display_title = title.replace(" #Shorts", "").replace("#Shorts", "").strip()
    title_img = create_text_image(
        _wrap_text(display_title, 10), get_available_font(84),
        text_color="white", bg_box=False,
    )
    title_path = "temp_title_card.png"
    temp_files.append(title_path)
    title_img.save(title_path)
    title_clip = ImageClip(title_path).set_duration(duration)
    title_clip = title_clip.set_position(("center", 620))
    layers.append(title_clip)

    channel_name = CONFIG.get("channel_name", "")
    if channel_name:
        ch_img = create_text_image(
            channel_name, get_available_font(48),
            text_color="yellow", bg_box=False,
        )
        ch_path = "temp_title_channel.png"
        temp_files.append(ch_path)
        ch_img.save(ch_path)
        ch_clip = ImageClip(ch_path).set_duration(duration)
        ch_clip = ch_clip.set_position(("center", 1400))
        layers.append(ch_clip)

    return CompositeVideoClip(layers).set_duration(duration)


def build_closing_card(comment_prompt: str, duration: float, temp_files: list):
    """ハウススタイルの締めカード。コメント誘発文＋チャンネル名。loop結末以外で使う。"""
    bg_color = tuple(CONFIG.get("brand_bg_color", [16, 24, 48]))
    accent_color = tuple(CONFIG.get("brand_accent_color", [255, 210, 0]))
    card = ColorClip(size=(VIDEO_WIDTH, VIDEO_HEIGHT), color=bg_color, duration=duration)
    layers = [card]

    accent = ColorClip(size=(VIDEO_WIDTH, 16), color=accent_color, duration=duration)
    accent = accent.set_position(("center", 400))
    layers.append(accent)

    prompt_text = comment_prompt or "あなたはどう思う？"
    prompt_img = create_text_image(
        _wrap_text(prompt_text, 12), get_available_font(72),
        text_color="white", bg_box=False,
    )
    prompt_path = "temp_closing_prompt.png"
    temp_files.append(prompt_path)
    prompt_img.save(prompt_path)
    prompt_clip = ImageClip(prompt_path).set_duration(duration)
    prompt_clip = prompt_clip.set_position(("center", 700))
    layers.append(prompt_clip)

    channel_name = CONFIG.get("channel_name", "")
    if channel_name:
        ch_img = create_text_image(
            channel_name + " ／ チャンネル登録お願いします",
            get_available_font(44), text_color="yellow", bg_box=False,
        )
        ch_path = "temp_closing_channel.png"
        temp_files.append(ch_path)
        ch_img.save(ch_path)
        ch_clip = ImageClip(ch_path).set_duration(duration)
        ch_clip = ch_clip.set_position(("center", 1400))
        layers.append(ch_clip)

    return CompositeVideoClip(layers).set_duration(duration)


def build_intro_thumbnail(script, scene_clips: list, temp_files: list):
    """シーンのクリップが揃った後、冒頭表示用のサムネイルを作る。

    シーンの途中フレームを2枚抜いて build_thumbnail.py に渡す
    （動画ファイルはまだ無いため、フレーム画像を直接渡す）。
    成功すれば "thumbnail.png" のパス、失敗すれば None を返す。
    冒頭情報（表示秒数・SHA-256）を thumbnail_intro.json に書き出す。
    """
    try:
        from build_thumbnail import build_thumbnail, pick_accent_number
    except Exception as e:
        print(f"⚠️ build_thumbnail の読み込みに失敗 ({e})。冒頭サムネイルは作りません。")
        return None
    # 主役画像用のフレーム：シーンを散らして2枚（2番目と4番目のシーンの途中）
    hero_frames = []
    n = len(scene_clips)
    pick_idx = [i for i in (1, 3) if i < n] or ([0] if n > 0 else [])
    for j, idx in enumerate(pick_idx):
        try:
            clip = scene_clips[idx]
            t = max(0.1, min(clip.duration / 2, clip.duration - 0.1))
            frame = np.asarray(clip.get_frame(t))
            # フレームの型を uint8 に正規化する。ColorClip などは int64 の
            # フレームを返し、Image.fromarray が受け付けないため
            # （フェーズ2の _zoom_frame と同じ問題）。
            if frame.dtype != np.uint8:
                if np.issubdtype(frame.dtype, np.floating) and frame.size and float(frame.max()) <= 1.0:
                    frame = frame * 255.0
                frame = np.clip(frame, 0, 255).astype(np.uint8)
            frame_path = f"temp_thumb_hero_{j}.png"
            temp_files.append(frame_path)
            Image.fromarray(frame).save(frame_path)
            hero_frames.append(frame_path)
        except Exception as e:
            print(f"⚠️ 冒頭サムネイル用のフレーム抜き出しに失敗（シーン {idx + 1}: {e}）。")
    if not hero_frames:
        print("⚠️ 冒頭サムネイル用のフレームが取れませんでした。")
        return None
    try:
        number = pick_accent_number(
            getattr(script, "key_facts", []) or [],
            getattr(script, "hook", "") or "",
            title=getattr(script, "title", "") or "",
        )
        out = build_thumbnail(
            scenario_path="pending_scenario.json",
            video_path=None,
            extra_images=hero_frames,
            icon_path=ICON_PATH,
            output_path="thumbnail.png",
            title_override=getattr(script, "title", "") or "",
            number_override=number,
        )
    except Exception as e:
        print(f"⚠️ 冒頭サムネイルの生成に失敗 ({e})。")
        return None
    # 冒頭情報のサイドカー（judge_thumbnail.py の差し替え時に使う）
    try:
        import hashlib
        h = hashlib.sha256()
        with open(out, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        sidecar = {
            "duration": CONFIG.get("thumbnail_opening_duration", 2.5),
            "thumbnail": os.path.basename(out),
            "sha256": h.hexdigest(),
        }
        with open("thumbnail_intro.json", "w", encoding="utf-8") as f:
            json.dump(sidecar, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"⚠️ 冒頭情報の書き出しに失敗 ({e})。")
    return out


def load_sfx_clip(path: str, volume: float):
    """効果音ファイルを読み込む。パスが空・ファイル無し・読み込み失敗なら None（無音で動く）。"""
    if not path or not os.path.exists(path):
        return None
    try:
        clip = AudioFileClip(path)
        return clip.volumex(volume)
    except Exception as e:
        print(f"⚠️ 効果音の読み込みに失敗 ({path}): {e}")
        return None


def _silent_stereo_frame(t):
    """無音クリップ用のフレーム関数（ステレオ）。

    ナレーション（edge-tts の mp3）はステレオ (n, 2) なので、無音も (n, 2) を
    返さないと CompositeAudioClip の合成でブロードキャストエラーになる
    （モノラル (n,) に再生マスク (n, 1) を掛けると (n, n) の行列になる）。
    t が配列なら (len(t), 2) のゼロ配列、スカラーなら (2,) のゼロ配列を返す。
    """
    if isinstance(t, np.ndarray):
        return np.zeros((len(t), 2))
    return np.zeros(2)


def build_loop_ending_clip(first_bg_clip, hook_text: str, comment_prompt: str, duration: float, temp_files: list):
    """ループ結末クリップを作る。冒頭の背景＋フック文＋コメント誘発文を重ね、無音で返す。

    戻り値: (video_clip, silent_audio_clip)。first_bg_clip が None の場合は None を返す。
    """
    if first_bg_clip is None:
        return None

    end_dur = min(duration, first_bg_clip.duration)
    if end_dur <= 0:
        return None

    end_bg = first_bg_clip.subclip(0, end_dur)

    layers = [end_bg]

    # フック文を大きく表示
    hook_font = get_available_font(CONFIG["hook_font_size"])
    hook_img = create_text_image(
        hook_text, hook_font,
        text_color=CONFIG["hook_subtitle_color"],
        bg_box=CONFIG["subtitle_bg_box"],
    )
    hook_path = "temp_end_hook.png"
    temp_files.append(hook_path)
    hook_img.save(hook_path)
    hook_clip = ImageClip(hook_path).set_duration(end_dur)
    hook_clip = hook_clip.set_position(("center", CONFIG["subtitle_y_offset"]))
    layers.append(hook_clip)

    # コメント誘発文を小さめに下部へ表示
    if comment_prompt:
        comment_font = get_available_font(56)
        comment_img = create_text_image(
            comment_prompt, comment_font,
            text_color="white",
            bg_box=CONFIG["subtitle_bg_box"],
        )
        comment_path = "temp_end_comment.png"
        temp_files.append(comment_path)
        comment_img.save(comment_path)
        comment_clip = ImageClip(comment_path).set_duration(end_dur)
        comment_clip = comment_clip.set_position(("center", CONFIG["subtitle_y_offset"] + 260))
        layers.append(comment_clip)

    end_clip = CompositeVideoClip(layers).set_duration(end_dur)
    silent_audio = AudioClip(make_frame=_silent_stereo_frame, duration=end_dur, fps=44100)
    return end_clip, silent_audio


async def build_main():
    print("🎬 ショート動画の自動生成を開始します...")
    
    # pending_scenario.json が存在すればそれを優先的に読み込む
    scenario_file = "pending_scenario.json"
    if os.path.exists(scenario_file):
        print(f"📖 '{scenario_file}' から編集済み台本を読み込んでいます...")
        try:
            with open(scenario_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            script = DetailedScript(**data)
        except Exception as e:
            print(f"⚠️ 編集済み台本の読み込みに失敗しました ({e})。新規生成にフォールバックします。")
            script = generate_script()
    else:
        print("⚠️ pending_scenario.json が見つからないため、新規生成します...")
        script = generate_script()

    print(f"📝 タイトル: {script.title}")
    print(f"📚 分野: {getattr(script, 'field', '') or '—'} / テーマ: {script.theme}")
    print(f"🪝 フック: {getattr(script, 'hook', script.opening_line)}")
    print(f"📝 シーン数: {len(script.scenes)}")
    if getattr(script, 'key_facts', None):
        print(f"📦 詰め込んだ事実: {len(script.key_facts)}個")
    
    selected_voice = random.choice(AVAILABLE_VOICES)
    print(f"🗣️ 使用音声: {selected_voice}")
    
    scene_clips = []
    audio_clips = []

    temp_files = []
    first_bg_clip = None
    wikimedia_attribution = []  # この動画で使った Wikimedia 画像の帰属情報
    
    try:
        # 冒頭タイトルカード（ハウススタイル）
        # サムネイル冒頭表示が有効なときは出さない。サムネイル自体がタイトルを
        # 大きく含むため、同じ内容を2回出すのは冗長になる。サムネイル生成に
        # 失敗した場合は、下の冒頭サムネイル挿入ブロックでタイトルカードに
        # フォールバックする。
        if CONFIG.get("title_card_enabled") and not CONFIG.get("thumbnail_opening_enabled", False):
            card_dur = CONFIG.get("title_card_duration", 1.2)
            title_card = build_title_card(script.title, card_dur, temp_files)
            scene_clips.append(title_card)
            audio_clips.append(AudioClip(make_frame=_silent_stereo_frame, duration=card_dur, fps=44100))
            print(f"🪧 タイトルカードを追加しました（{card_dur}秒）。")

        for i, scene in enumerate(script.scenes):
            print(f"--- シーン {i+1}/{len(script.scenes)} 処理中 ---")
            
            audio_path = f"temp_audio_{i}.mp3"
            temp_files.append(audio_path)
            duration = await generate_voice(scene.narration, audio_path, selected_voice)
            
            # --- ポリゴン描画（フェーズ1＋フェーズ2の自動選択） ---
            # render_engine=polygon かつ polygon_enabled のシーンだけ Three.js で描く。
            # 失敗したらそのシーンを MoviePy にフォールバックする（動画全体は止めない）。
            # 生き物シーンの可否は polygon.scene_plan.resolve_scene が決める
            # （型のある生き物はポリゴン、型のない生き物は MoviePy）。ここで
            # 改めて生き物チェックはしない。
            # フェーズ2：polygon_template 未指定のシーンは、判定の直前に
            # polygon.scene_plan.resolve_scene で型を自動選択する。Scene モデルは
            # 書き換えず、解決結果はローカル変数と build_polygon_scene に渡す dict
            # で扱う。明示指定がある場合と polygon_enabled が False の場合は従来通り。
            polygon_ok = False
            scene_dict = scene.model_dump()
            # 2026-12-31 方向転換：ポリゴン廃止。polygon_enabled が False の
            # ときは型の自動選択自体を呼ばず、全シーン MoviePy にする。
            if not CONFIG.get("polygon_enabled", False):
                resolved_engine, resolved_templates = "moviepy", []
            else:
                resolved_engine = getattr(scene, "render_engine", "moviepy") or "moviepy"
                explicit_template = getattr(scene, "polygon_template", "") or ""
                if explicit_template:
                    resolved_templates = [
                        t.strip() for t in explicit_template.split("+") if t.strip()
                    ]
                else:
                    try:
                        from polygon.scene_plan import resolve_scene as _resolve_scene
                        resolved_engine, resolved_templates = _resolve_scene(
                            scene_dict, script.theme, getattr(script, "field", ""),
                            label=f"シーン {i+1}",
                        )
                    except Exception as e:
                        print(f"⚠️ シーン {i+1}: 型の自動選択に失敗 ({e})。MoviePyで作ります。")
                        resolved_engine, resolved_templates = "moviepy", []
            if (resolved_engine == "polygon"
                    and CONFIG.get("polygon_enabled", False)
                    and resolved_templates):
                try:
                    from polygon import build_polygon as _polygon_builder
                    # 解決結果を build_polygon_scene に渡す dict に反映する。
                    poly_scene = dict(scene_dict)
                    poly_scene["render_engine"] = "polygon"
                    poly_scene["polygon_template"] = "+".join(resolved_templates)
                    poly_path = _polygon_builder.build_polygon_scene(
                        poly_scene, duration, audio_path,
                        index=i, config=CONFIG,
                    )
                    temp_files.append(poly_path)
                    v_clip = VideoFileClip(poly_path)
                    if v_clip.duration < duration:
                        v_clip = v_clip.fx(vfx.loop, n=math.ceil(duration / v_clip.duration))
                    bg_clip = v_clip.subclip(0, duration)
                    polygon_ok = True
                    print(f"⬟ シーン {i+1} をポリゴン描画しました（{'+'.join(resolved_templates)}）。")
                except Exception as e:
                    print(f"⚠️ シーン {i+1} のポリゴン描画に失敗 ({e})。MoviePyにフォールバックします。")

            if not polygon_ok:
                # 正しい属性名 visual_search_queries を使用
                queries = scene.visual_search_queries if scene.visual_search_queries else [script.title]
                # 2026-12-31 方向転換：主素材は Wikimedia Commons の画像。
                # 使える画像が無いときだけ従来の Pexels/Pixabay 動画に
                # フォールバックし、それも無ければ単色背景になる。
                wiki_path = f"temp_wikimedia_{i}.img"
                temp_files.append(wiki_path)
                wiki_info = fetch_wikimedia_image(queries, wiki_path)
                if wiki_info is not None:
                    wiki_info["scene_index"] = i + 1
                    wikimedia_attribution.append(wiki_info)
                    bg_clip = image_cover_clip(wiki_path, duration)
                    print(f"🖼️ シーン {i+1} は Wikimedia 画像を使います。")
                    success = True
                else:
                    video_path = f"temp_video_{i}.mp4"
                    temp_files.append(video_path)
                    success = download_best_video(queries, video_path, min_duration=2.0)

                if wiki_info is not None:
                    pass  # bg_clip は Wikimedia 画像で設定済み
                elif not success or not os.path.exists(video_path):
                    print(f"⚠️ シーン {i+1} の素材取得に失敗。単色背景にフォールバックします。")
                    bg_clip = ColorClip(size=(VIDEO_WIDTH, VIDEO_HEIGHT), color=(20, 20, 30), duration=duration)
                else:
                    v_clip = VideoFileClip(video_path)
                    if v_clip.duration < duration:
                        n_loops = math.ceil(duration / v_clip.duration)
                        v_clip = v_clip.fx(vfx.loop, n=n_loops)

                    v_clip = v_clip.subclip(0, duration)

                    w, h = v_clip.size
                    target_aspect = VIDEO_WIDTH / VIDEO_HEIGHT
                    current_aspect = w / h

                    if current_aspect > target_aspect:
                        new_h = VIDEO_HEIGHT
                        new_w = int(new_h * current_aspect)
                        v_clip = v_clip.resize(height=new_h)
                        x_center = new_w // 2
                        v_clip = v_clip.crop(x1=x_center - VIDEO_WIDTH//2, y1=0, x2=x_center + VIDEO_WIDTH//2, y2=VIDEO_HEIGHT)
                    else:
                        new_w = VIDEO_WIDTH
                        new_h = int(new_w / current_aspect)
                        v_clip = v_clip.resize(width=new_w)
                        y_center = new_h // 2
                        v_clip = v_clip.crop(x1=0, y1=y_center - VIDEO_HEIGHT//2, x2=VIDEO_WIDTH, y2=y_center + VIDEO_HEIGHT//2)

                    bg_clip = v_clip
            
            if i == 0:
                first_bg_clip = bg_clip
            
            a_clip = AudioFileClip(audio_path)
            
            # フックシーンは大きく・強い色のテロップで目を引く
            is_hook_scene = getattr(scene, "is_hook", i == 0)
            if is_hook_scene:
                font = get_available_font(CONFIG["hook_font_size"])
                text_color = CONFIG["hook_subtitle_color"]
            else:
                font = get_available_font(CONFIG["font_size"])
                text_color = CONFIG["default_subtitle_color"]

            # 強調語がテロップに含まれていればハイライト表示（キネティック字幕風）
            highlight_word = ""
            for w in getattr(scene, "emphasis_words", []) or []:
                if w and w in scene.subtitle_text:
                    highlight_word = w
                    break

            text_img = create_text_image(
                scene.subtitle_text, font, text_color=text_color,
                bg_box=CONFIG["subtitle_bg_box"],
                highlight_word=highlight_word,
                highlight_color=CONFIG.get("subtitle_highlight_color", "cyan"),
            )

            img_path = f"temp_sub_{i}.png"
            temp_files.append(img_path)
            text_img.save(img_path)

            txt_clip = ImageClip(img_path).set_duration(duration)
            txt_clip = txt_clip.set_position(("center", CONFIG["subtitle_y_offset"]))
            # 字幕のポップイン（フェードイン）
            pop_in = CONFIG.get("subtitle_pop_in_duration", 0.15)
            if pop_in and pop_in > 0:
                txt_clip = txt_clip.crossfadein(pop_in)

            # 細かいカット＋ズームパンチ（MoviePyテンプレート強化）
            # ポリゴンシーンは描画済みの映像をそのまま使う（カット・ズーム・スペクトラムなし）。
            if polygon_ok:
                scene_video = bg_clip
            else:
                scene_video = build_scene_video(
                    bg_clip, duration, scene.narration,
                    getattr(scene, "emphasis_words", []) or [],
                )
            layers = [scene_video]

            # スペクトラム表示（復活）：左下に固定。背景のカット／ズームとは別レイヤー
            # なので背景と一緒に動かない。ナレーションのあるシーンにだけ付ける
            # （タイトルカード・締めカード・ループ結末クリップには付けない）。
            # ポリゴンシーンには付けない（アイコン＋円形バーと3Dが干渉するため）。
            if not polygon_ok:
                try:
                    spectrum_clip = generate_spectrum_overlay(
                        audio_path, duration,
                        box_size=CONFIG.get("spectrum_box_size", 340),
                        icon_diameter=CONFIG.get("spectrum_icon_size", 135),
                        bar_power=CONFIG.get("spectrum_bar_power", 0.7),
                        max_bar_ratio=CONFIG.get("spectrum_max_bar_ratio", 0.28),
                        attack=CONFIG.get("spectrum_attack", 0.85),
                        release=CONFIG.get("spectrum_release", 0.10),
                        pulse_amount=CONFIG.get("spectrum_pulse_amount", 0.07),
                        bar_color=tuple(CONFIG.get("spectrum_bar_color", [0, 225, 255])),
                        rotation_deg_per_sec=CONFIG.get("spectrum_rotation_deg_per_sec", 0.0),
                        freq_min=CONFIG.get("spectrum_freq_min", 100.0),
                        freq_max=CONFIG.get("spectrum_freq_max", 8000.0),
                        idle_sway=CONFIG.get("spectrum_idle_sway", 2.0),
                        focus_width_deg=CONFIG.get("spectrum_focus_width_deg", 120.0),
                        focus_floor=CONFIG.get("spectrum_focus_floor", 0.2),
                        focus_smooth=CONFIG.get("spectrum_focus_smooth", 0.08),
                    )
                    spec_y = VIDEO_HEIGHT - CONFIG.get("spectrum_y_offset", 450)
                    spectrum_clip = spectrum_clip.set_position((40, spec_y))
                    layers.append(spectrum_clip)
                except Exception as e:
                    print(f"⚠️ スペクトラム生成をスキップします ({e})")

            # ポリゴンシーンは DOM テロップが同じ短い文言を表示するので、
            # MoviePy 字幕は付けない。付けると数字ピル（75% / 5%）と重なって
            # ピルが読めなくなる（検証動画で確認）。フォールバック時は付ける。
            if not polygon_ok:
                layers.append(txt_clip)

            # 冒頭フラッシュ: フックシーンの最初に白フラッシュを重ねる
            if is_hook_scene and CONFIG.get("opening_flash_enabled"):
                flash_dur = min(CONFIG.get("opening_flash_duration", 0.25), duration)
                flash = ColorClip(
                    size=(VIDEO_WIDTH, VIDEO_HEIGHT), color=(255, 255, 255), duration=flash_dur
                ).set_opacity(0.6)
                layers.append(flash)

            # シーン切替のテンポアップ: 2シーン目以降の冒頭に短い白フラッシュ
            if i > 0 and CONFIG.get("transition_flash_enabled"):
                trans_dur = min(CONFIG.get("transition_flash_duration", 0.12), duration)
                trans_flash = ColorClip(
                    size=(VIDEO_WIDTH, VIDEO_HEIGHT), color=(255, 255, 255), duration=trans_dur
                ).set_opacity(CONFIG.get("transition_flash_opacity", 0.35))
                layers.append(trans_flash)

            video_with_text = CompositeVideoClip(layers).set_duration(duration)
            scene_clips.append(video_with_text)
            audio_clips.append(a_clip)
            
        # ループ結末: 冒頭フックを繰り返すエンディングクリップを追加する
        ending_type = getattr(script, "ending_type", "comment")
        if ending_type == "loop":
            hook_text = getattr(script, "hook", "") or script.opening_line
            comment_prompt = getattr(script, "comment_prompt", "")
            ending = build_loop_ending_clip(
                first_bg_clip, hook_text, comment_prompt,
                CONFIG.get("ending_clip_duration", 2.0), temp_files,
            )
            if ending is not None:
                end_clip, silent_audio = ending
                scene_clips.append(end_clip)
                audio_clips.append(silent_audio)
                print("🔁 ループ結末クリップを追加しました。")
        elif CONFIG.get("closing_card_enabled"):
            # 締めカード: loop結末以外はハウススタイルの締めカードで統一する
            closing_dur = CONFIG.get("closing_card_duration", 2.0)
            closing = build_closing_card(
                getattr(script, "comment_prompt", ""), closing_dur, temp_files,
            )
            scene_clips.append(closing)
            audio_clips.append(AudioClip(make_frame=_silent_stereo_frame, duration=closing_dur, fps=44100))
            print("🪧 締めカードを追加しました。")

        # 冒頭サムネイル：シーンが揃った後で生成し、連結時に冒頭に差し込む。
        # タイトルカードの代わり（サムネイルがタイトルを大きく含むため）。
        # 生成に失敗した場合はタイトルカードにフォールバックする。
        if CONFIG.get("thumbnail_opening_enabled", False):
            intro_dur = CONFIG.get("thumbnail_opening_duration", 2.5)
            intro_path = build_intro_thumbnail(script, scene_clips[:len(script.scenes)], temp_files)
            if intro_path and os.path.exists(intro_path):
                intro_clip = ImageClip(intro_path).set_duration(intro_dur)
                scene_clips.insert(0, intro_clip)
                audio_clips.insert(0, AudioClip(
                    make_frame=_silent_stereo_frame, duration=intro_dur, fps=44100))
                print(f"🖼️ 冒頭サムネイルを挿入しました（{intro_dur}秒）。")
            elif CONFIG.get("title_card_enabled"):
                card_dur = CONFIG.get("title_card_duration", 1.2)
                title_card = build_title_card(script.title, card_dur, temp_files)
                scene_clips.insert(0, title_card)
                audio_clips.insert(0, AudioClip(
                    make_frame=_silent_stereo_frame, duration=card_dur, fps=44100))
                print(f"⚠️ 冒頭サムネイルの生成に失敗したためタイトルカードにフォールバックしました（{card_dur}秒）。")

        # Wikimedia 帰属情報を書き出す（使わなかった場合も空リストで作る。
        # アーティファクトに含めるため、ファイルは必ず存在させる）。
        try:
            with open(WIKIMEDIA_ATTRIBUTION_FILE, "w", encoding="utf-8") as f:
                json.dump(wikimedia_attribution, f, ensure_ascii=False, indent=2)
            print(f"📝 Wikimedia 帰属情報を {WIKIMEDIA_ATTRIBUTION_FILE} に記録しました（{len(wikimedia_attribution)}件）。")
        except Exception as e:
            print(f"⚠️ Wikimedia 帰属情報の書き出しに失敗 ({e})。")

        print("🔗 すべてのシーンを結合中...")
        final_video = concatenate_videoclips(scene_clips, method="compose")
        
        from moviepy.editor import concatenate_audioclips
        final_audio = concatenate_audioclips(audio_clips)

        # 効果音フック（設定がある場合のみ。無ければ無音のまま）
        sfx_clips = []
        hook_sfx = load_sfx_clip(CONFIG.get("hook_sfx_path", ""), CONFIG.get("sfx_volume", 0.5))
        if hook_sfx is not None:
            sfx_clips.append(hook_sfx.subclip(0, min(1.0, hook_sfx.duration)).set_start(0))
        trans_sfx_path = CONFIG.get("transition_sfx_path", "")
        trans_sfx_base = load_sfx_clip(trans_sfx_path, CONFIG.get("sfx_volume", 0.5)) if trans_sfx_path else None
        if trans_sfx_base is not None:
            # シーン境界の時刻を計算して、各境界に切替音を重ねる
            boundary = 0.0
            for ac in audio_clips[:-1]:
                boundary += ac.duration
                sfx_clips.append(
                    trans_sfx_base.subclip(0, min(0.8, trans_sfx_base.duration)).set_start(boundary)
                )
        if sfx_clips:
            final_audio = CompositeAudioClip([final_audio] + sfx_clips)
            print(f"🔊 効果音を {len(sfx_clips)} 箇所に重ねました。")
        else:
            print("🔇 効果音は未設定のため無音で進行します。")

        final_video = final_video.set_audio(final_audio)

        # 長さチェック: 圧縮雑学風の目標（55秒前後）に合っているか確認
        total_duration = final_video.duration
        target = CONFIG.get("target_duration_seconds", 55)
        print(f"⏱️ 合計 {total_duration:.1f}秒（目標 {target}秒前後）")
        if total_duration < target - 5 or total_duration > target + 7:
            print("⚠️ 目標の長さから外れています。台本の文字数（55秒=280〜330字目安）を確認してください。")

        print(f"💾 動画を書き出し中: {OUTPUT_VIDEO_PATH}")
        final_video.write_videofile(
            OUTPUT_VIDEO_PATH,
            fps=30,
            codec="libx264",
            audio_codec="aac",
            bitrate="4M",
            preset="medium",
            threads=4
        )
        
        print("✨ 動画生成が正常に完了しました！")
        
    finally:
        for f in temp_files:
            if os.path.exists(f):
                try:
                    os.remove(f)
                except Exception:
                    pass


if __name__ == "__main__":
    asyncio.run(build_main())
    
    if not os.path.exists(OUTPUT_VIDEO_PATH) or os.path.getsize(OUTPUT_VIDEO_PATH) == 0:
        print("❌ エラー: 動画の生成に失敗しました ('output_shorts.mp4' が存在しません)。")
        exit(1)
