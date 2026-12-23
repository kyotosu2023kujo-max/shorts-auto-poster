#!/usr/bin/env python3
"""押したくなるサムネイルを PIL で描く（画像生成AIは使わない）。

構成（1080x1920、Shorts縦型）:
  - 背景: 動画から抜いたフレーム1枚を暗く・ぼかして敷く
  - 主役画像1〜3枚: 動画フレームの切り抜き／ポリゴン描画のフレーム／
    Wikimedia Commonsの画像などを角丸＋黄色枠で配置
  - チャンネルアイコン: youtubeicon.png を円形に切り抜いて配置
  - タイトル文字: 台本の固有タイトルから短いフック文言を大きく表示
    （文字がはみ出さない自動サイズ調整付き）
  - アクセント数字: 台本の key_facts から数字を1つ拾って大きく表示（例: 75%）

クリックされやすさの型:
  - 文字要素は最大3つまで（タイトル／数字／チャンネル名）
  - コントラストを強く（ネイビー背景に白・黄・シアン）
  - 数字か問いかけを1つ目立たせる
  - ブランド色（ネイビー #101830／黄 #FFD200／シアン #00E1FF）で統一

フォント: Mochiy Pop One（見出し・数字・補助文字すべて同じフォント。
ウェイトは1種類のみ）。Noto Sans CJK Bold は「AI感がある」との指摘を
受け使わない。Dela Gothic One と M PLUS Rounded 1c も使わない。
フォントファイルはリポジトリの fonts/ に入っており、SIL Open Font License
（OFL）のフォントである（fonts/README.md 参照）。見つからない場合は
ローカルの ~/workspace/fonts/、最後にシステムの Noto Sans CJK を使う
（その場合は警告を出す）。

使い方:
    python build_thumbnail.py
    python build_thumbnail.py --scenario pending_scenario.json --video output_shorts.mp4
    python build_thumbnail.py --video asch.mp4 --extra-images img1.png,img2.png --output thumb.png
    python build_thumbnail.py --title "ドアを変えたら2倍になる話" --number "2倍"

入力の既定値: 台本 pending_scenario.json、動画 output_shorts.mp4、
アイコン youtubeicon.png。出力の既定値: thumbnail.png（動画と同じ場所）。
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

W, H = 1080, 1920
NAVY = (16, 24, 48)
NAVY_DARK = (8, 12, 26)
YELLOW = (255, 210, 0)
CYAN = (0, 225, 255)
WHITE = (255, 255, 255)

DEFAULT_SCENARIO = "pending_scenario.json"
DEFAULT_VIDEO = "output_shorts.mp4"
DEFAULT_ICON = "youtubeicon.png"
DEFAULT_OUTPUT = "thumbnail.png"
DEFAULT_CHANNEL = "好奇心の集まるところ"

FONT_FILE = "MochiyPopOne.ttf"


def resolve_font(filename: str) -> str:
    """Mochiy Pop One のフォントファイルを探す。

    優先順: リポジトリの fonts/ → ~/workspace/fonts/ → システムの Noto Sans CJK。
    最後の手段だけ Noto を使い、その場合は警告を出す。
    """
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "fonts", filename),
        os.path.join(os.path.expanduser("~"), "workspace", "fonts", filename),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    # 最後の手段（CIで fonts/ が無い場合などの保険）
    noto = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
    if os.path.exists(noto):
        print(f"⚠️ {filename} が見つからないため Noto Sans CJK で代用します。", file=sys.stderr)
        return noto
    raise FileNotFoundError(f"フォントが見つかりません: {filename}")


def thumb_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(resolve_font(FONT_FILE), size)


def fit_font(draw: ImageDraw.ImageDraw, text: str, max_w: int, start: int) -> ImageFont.FreeTypeFont:
    """テキストが max_w に収まる最大サイズのフォントを返す（自動サイズ調整）。"""
    size = start
    while size > 40:
        f = thumb_font(size)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 10
    return thumb_font(40)


def strip_tags(title: str) -> str:
    """タイトル末尾の #Shorts / #雑学 などのタグを落とす。"""
    text = (title or "").strip()
    text = re.sub(r"\s*#\S+", "", text).strip()
    return text


# 助詞など、直後で改行して自然な区切り（長いものから試す）。
# 第1候補（文の切れ目になりやすい助詞）を優先し、無ければ第2候補を使う。
# 「に」は動詞の途中（〜になる）を切りやすいため第2候補に回す。
BREAK_AFTER_T1 = ["からは", "まで", "より", "たら", "れば", "けど", "ので", "のに",
                  "なら", "は", "が", "を", "から"]
BREAK_AFTER_T2 = ["に", "へ", "と", "で", "も", "の"]


def _find_break(window: str, min_chars: int) -> int:
    """window 内で改行に適した位置（助詞の直後）を探す。見つからなければ -1。"""
    for tier in (BREAK_AFTER_T1, BREAK_AFTER_T2):
        best = -1
        for p in tier:
            idx = window.rfind(p)
            if idx >= min_chars - 1 and idx + len(p) > best:
                best = idx + len(p)
        if best >= min_chars:
            return best
    return -1


def _break_segment(seg: str, max_chars: int = 9, min_chars: int = 6) -> list:
    """1つの文節を自然な位置で改行する。助詞の直後を優先し、数字と単位の間では切らない。"""
    lines, rest = [], seg
    while len(rest) > max_chars:
        best = _find_break(rest[:max_chars], min_chars)
        if best < min_chars:
            # 少しだけはみ出してよいなら、直後の助詞で切る
            for tier in (BREAK_AFTER_T1, BREAK_AFTER_T2):
                for p in tier:
                    idx = rest.find(p, max_chars, max_chars + 3)
                    if idx >= 0:
                        best = idx + len(p)
                        break
                if best >= min_chars:
                    break
        if best < min_chars:
            best = max_chars
        # 数字と単位（倍・%）の間では切らない
        if best < len(rest) and rest[best] in "倍％%" and best > 0 and rest[best - 1].isdigit():
            best += 1
        lines.append(rest[:best])
        rest = rest[best:]
    if rest:
        lines.append(rest)
    # 末尾が1〜2文字だけの行は前の行にくっつける（句読点だけの行も同様）
    while len(lines) >= 2 and (len(lines[-1]) <= 2 or set(lines[-1]) <= set("、。")):
        if len(lines[-2]) + len(lines[-1]) <= max_chars + 3:
            lines[-2] += lines[-1]
            lines.pop()
        else:
            break
    return lines


def split_title_lines(title: str, max_chars: int = 9, max_lines: int = 4) -> list:
    """タイトルを短い行に分ける。句読点・疑問符で区切り、長い行は助詞の直後で切る。"""
    text = strip_tags(title)
    if not text:
        return []
    # 句読点・疑問符・感嘆符の後で分割（句読点は行末に残す）
    parts = re.split(r"(?<=[、。？！])", text)
    lines = []
    for part in parts:
        part = part.strip().rstrip("、")
        if not part:
            continue
        lines.extend(_break_segment(part, max_chars=max_chars))
    # 4行を超えたら末尾をまとめていく
    while len(lines) > max_lines:
        lines[-2] += lines[-1]
        lines.pop()
    return lines


# 数字の拾い方: % を最優先、次に「倍」、次に分数（1/3 など）
NUMBER_PATTERNS = [
    re.compile(r"約?\s*\d+(?:\.\d+)?\s*%"),
    re.compile(r"約?\s*\d+(?:\.\d+)?\s*倍"),
    re.compile(r"\d+\s*/\s*\d+"),
]


def pick_accent_number(key_facts: list, hook: str = "", title: str = "") -> str:
    """key_facts からアクセントに使える数字を1つ拾う。見つからなければ ""。

    タイトルに既に出ている数字は使わない（タイトルと大きな数字が重複すると
    「同じ数字が2回出てくる」見た目になるため。審査の duplicate_number 対応）。
    """
    texts = [f for f in (key_facts or []) if isinstance(f, str)]
    if hook:
        texts.append(hook)
    title_digits = re.sub(r"\D", "", title or "")
    for pattern in NUMBER_PATTERNS:
        for text in texts:
            m = pattern.search(text)
            if not m:
                continue
            cand = re.sub(r"\s+", "", m.group(0))
            cand_digits = re.sub(r"\D", "", cand)
            if cand_digits and title_digits and cand_digits in title_digits:
                continue  # タイトルと重複する数字は使わない
            return cand
    return ""


def load_scenario(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"⚠️ 台本の読み込みに失敗しました ({e})。", file=sys.stderr)
        return {}


def video_duration(video_path: str) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", video_path],
            capture_output=True, text=True, timeout=30,
        )
        return float(out.stdout.strip())
    except Exception:
        return 0.0


def extract_frame(video_path: str, at_seconds: float, out_path: str) -> bool:
    try:
        r = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-ss", str(at_seconds),
             "-i", video_path, "-frames:v", "1", out_path],
            capture_output=True, timeout=60,
        )
        return r.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 0
    except Exception:
        return False


def rounded_image(img: Image.Image, size: tuple, radius: int,
                  border_color=None, border_width: int = 0,
                  crop_top: bool = False, inset: float = 0.0,
                  fit: str = "cover") -> Image.Image:
    """画像を指定サイズに切り抜きリサイズし、角丸＋枠付きで返す。

    crop_top=True のときは上寄せで切り抜く（動画フレームの下部にある
    字幕帯を避けるため。主役画像用）。
    inset>0 のときは元画像の四辺をその割合だけ先に切り落とす
    （動画フレームの端で切れた字幕・ラベルをタイルに入れないため。
    既定 0.08 = 左右・下辺8%）。ただし上辺だけは inset の1/4 にする。
    ポリゴン動画のテロップはフレームの上寄りにあり、上辺を8%切ると
    テロップ自体の上半分が切れてタイルの上端で切れた文字になるため。
    fit="contain" のときは画像全体がタイルに収まるよう縮小し、余白は
    紺で埋める（何も切れないため、端で文字が切れる欠陥が出ない）。
    """
    img = img.convert("RGB")
    if inset > 0:
        iw, ih = img.size
        dx = int(iw * inset)
        dy_top = int(ih * inset * 0.25)
        dy_bottom = int(ih * inset)
        img = img.crop((dx, dy_top, iw - dx, ih - dy_bottom))
    target_w, target_h = size
    if fit == "contain":
        # 全体が収まるよう縮小し、紺の背景に中央配置する
        w, h = img.size
        scale = min(target_w / w, target_h / h)
        resized = img.resize((max(1, math.ceil(w * scale)), max(1, math.ceil(h * scale))),
                             Image.LANCZOS)
        base = Image.new("RGB", size, NAVY)
        base.paste(resized, ((target_w - resized.width) // 2,
                             (target_h - resized.height) // 2))
        cropped = base
    else:
        # 中央切り抜きでアスペクトを合わせる
        w, h = img.size
        scale = max(target_w / w, target_h / h)
        resized = img.resize((math.ceil(w * scale), math.ceil(h * scale)), Image.LANCZOS)
        left = (resized.width - target_w) // 2
        top = 0 if crop_top else (resized.height - target_h) // 2
        cropped = resized.crop((left, top, left + target_w, top + target_h))
    mask = Image.new("L", size, 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([0, 0, target_w, target_h], radius=radius, fill=255)
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    out.paste(cropped, (0, 0), mask)
    if border_color and border_width > 0:
        bd = ImageDraw.Draw(out)
        bd.rounded_rectangle(
            [border_width // 2, border_width // 2,
             target_w - border_width // 2 - 1, target_h - border_width // 2 - 1],
            radius=radius, outline=border_color + (255,), width=border_width,
        )
    return out


def circular_icon(icon_path: str, diameter: int, ring_color=YELLOW, ring_width: int = 6):
    """アイコン画像を円形に切り抜き、リング付きで返す。無ければ None。"""
    if not icon_path or not os.path.exists(icon_path):
        return None
    try:
        img = Image.open(icon_path).convert("RGB")
    except Exception as e:
        print(f"⚠️ アイコンの読み込みに失敗しました ({e})。", file=sys.stderr)
        return None
    side = min(img.size)
    left = (img.width - side) // 2
    top = (img.height - side) // 2
    img = img.crop((left, top, left + side, top + side)).resize(
        (diameter, diameter), Image.LANCZOS)
    mask = Image.new("L", (diameter, diameter), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse([0, 0, diameter, diameter], fill=255)
    out = Image.new("RGBA", (diameter + ring_width * 2, diameter + ring_width * 2), (0, 0, 0, 0))
    rd = ImageDraw.Draw(out)
    rd.ellipse([0, 0, out.width, out.height], fill=ring_color + (255,))
    out.paste(img, (ring_width, ring_width), mask)
    return out


def build_background(video_path: str) -> Image.Image:
    """背景を作る。動画があれば中間フレームを暗く・ぼかして敷き、無ければネイビー単色。"""
    base = Image.new("RGB", (W, H), NAVY)
    if video_path and os.path.exists(video_path):
        duration = video_duration(video_path)
        tmp = "/tmp/_thumb_bg.jpg"
        at = duration * 0.5 if duration > 0 else 1.0
        if extract_frame(video_path, at, tmp):
            try:
                frame = Image.open(tmp).convert("RGB")
                frame = frame.resize((W, H), Image.LANCZOS)
                frame = ImageEnhance.Brightness(frame).enhance(0.42)
                frame = frame.filter(ImageFilter.GaussianBlur(16))
                base = Image.blend(base, frame, 0.75)
                # ネイビーの色味を重ねる
                tint = Image.new("RGB", (W, H), NAVY)
                base = Image.blend(base, tint, 0.25)
            except Exception as e:
                print(f"⚠️ 背景フレームの処理に失敗しました ({e})。単色背景を使います。", file=sys.stderr)
    return base


# バリエーション（審査で却下されたときの作り直し用）。
# 変えるのは主役画像の抜き出し位置・切り抜き方・タイトルの改行幅。
# レイアウトの骨格（帯の位置・アイコン・数字の位置）は変えない。
VARIANT_FRAME_FRACS = {
    0: (0.30, 0.70, 0.85),
    1: (0.15, 0.50, 0.90),
    2: (0.45, 0.60, 0.95),
}
VARIANT_CROP_TOP = {0: True, 1: False, 2: True}
VARIANT_TITLE_CHARS = {0: 9, 1: 8, 2: 10}
# バリエーション2だけ contain（全体表示）にする。cover だとフレームの端の
# テロップや線がタイルの端で切れることがあり、審査の hero_edge_cut に
# 引っかかる。contain なら何も切れないため、端切れの欠陥が出ない。
VARIANT_FIT = {0: "cover", 1: "cover", 2: "contain"}


def collect_hero_images(video_path: str, extra_images: list, work_dir: str = "/tmp",
                        variant: int = 0) -> list:
    """主役画像を最大3枚集める。動画フレームを優先し、足りない分を extra で補う。"""
    images = []
    if video_path and os.path.exists(video_path):
        duration = video_duration(video_path)
        if duration > 0:
            fracs = VARIANT_FRAME_FRACS.get(variant, VARIANT_FRAME_FRACS[0])
            for frac in fracs:
                if len(images) >= 2:
                    break
                tmp = os.path.join(work_dir, f"_thumb_hero_{len(images)}.jpg")
                if extract_frame(video_path, duration * frac, tmp):
                    images.append(tmp)
    for path in extra_images or []:
        if len(images) >= 3:
            break
        if path and os.path.exists(path):
            images.append(path)
    return images[:3]


def build_thumbnail(scenario_path: str = DEFAULT_SCENARIO,
                    video_path: str = DEFAULT_VIDEO,
                    extra_images: list | None = None,
                    icon_path: str = DEFAULT_ICON,
                    output_path: str = DEFAULT_OUTPUT,
                    title_override: str = "",
                    number_override: str = "",
                    channel_name: str = DEFAULT_CHANNEL,
                    no_number: bool = False,
                    variant: int = 0,
                    hero_inset: float = 0.08,
                    skip_if_exists: bool = False) -> str:
    if skip_if_exists and os.path.exists(output_path) and os.path.getsize(output_path) > 0:
        print(f"⏭️ 既存のサムネイルがあるため生成を省略しました: {output_path}")
        return output_path
    scenario = load_scenario(scenario_path)
    title = title_override or scenario.get("title", "") or scenario.get("hook", "")
    title_lines = split_title_lines(
        title, max_chars=VARIANT_TITLE_CHARS.get(variant, 9))
    if not title_lines:
        title_lines = ["雑学ショート"]
    number = ""
    if not no_number:
        number = number_override or pick_accent_number(
            scenario.get("key_facts", []), scenario.get("hook", ""), title=title)

    img = build_background(video_path)
    draw = ImageDraw.Draw(img, "RGBA")

    # 上部のブランドバー
    draw.rectangle([0, 0, W, 28], fill=YELLOW)

    # タイトル（最大4行、最後の行＝問いかけ・締めは黄色）
    y = 130
    for i, line in enumerate(title_lines):
        color = YELLOW if i == len(title_lines) - 1 else WHITE
        f = fit_font(draw, line, W - 180, 150)
        draw.text((90, y), line, font=f, fill=color)
        y += f.size + 25

    # 主役画像1〜3枚（y 740〜1260 の帯）
    hero_paths = collect_hero_images(video_path, extra_images, variant=variant)
    crop_top = VARIANT_CROP_TOP.get(variant, True)
    band_top, band_h = 740, 520
    if len(hero_paths) == 1:
        slots = [(90, band_top, 900, band_h)]
    elif len(hero_paths) == 2:
        slots = [(90, band_top, 440, band_h), (550, band_top, 440, band_h)]
    elif len(hero_paths) >= 3:
        slots = [(90, band_top, 900, 300),
                 (90, band_top + 316, 440, 204),
                 (550, band_top + 316, 440, 204)]
    else:
        slots = []
    hero_boxes = []
    for path, (x, sy, sw, sh) in zip(hero_paths, slots):
        try:
            hero = Image.open(path)
            tile = rounded_image(hero, (sw, sh), radius=36,
                                 border_color=YELLOW, border_width=6,
                                 crop_top=crop_top, inset=hero_inset,
                                 fit=VARIANT_FIT.get(variant, "cover"))
            img.paste(tile, (x, sy), tile)
            hero_boxes.append([x, sy, sw, sh])
        except Exception as e:
            print(f"⚠️ 主役画像の処理に失敗しました: {path} ({e})", file=sys.stderr)

    # アクセント数字（大きく1つ。無ければこの帯は空ける）
    if number:
        f_num = fit_font(draw, number, W - 180, 320)
        draw.text((90, 1330), number, font=f_num, fill=CYAN)

    # 下部バー：アイコン＋チャンネル名
    draw.rectangle([0, H - 130, W, H], fill=NAVY_DARK)
    icon = circular_icon(icon_path, 96)
    if icon is not None:
        img.paste(icon, (84, H - 118), icon)
        name_x = 84 + icon.width + 28
    else:
        name_x = 90
    f_name = thumb_font(56)
    draw.text((name_x, H - 100), channel_name, font=f_name, fill=YELLOW)

    img.save(output_path)
    print(f"✅ サムネイルを保存しました: {output_path} ({W}x{H})")
    print(f"   タイトル: {' / '.join(title_lines)}")
    print(f"   数字: {number or '(なし)'} / 主役画像: {len(hero_paths)}枚 / "
          f"アイコン: {'あり' if icon is not None else 'なし'}")
    # 審査用のメタ情報（judge_thumbnail.py が読む）
    # font は実際に使ったフォントファイル名（Noto で代用した場合はそれが記録される）
    try:
        actual_font = os.path.basename(resolve_font(FONT_FILE))
    except Exception:
        actual_font = FONT_FILE
    meta = {
        "title": title,
        "title_lines": title_lines,
        "number": number,
        "hero_count": len(hero_paths),
        "hero_boxes": hero_boxes,
        "icon": icon is not None,
        "font": actual_font,
        "text_elements": 3 if number else 2,  # タイトル＋数字（あれば）＋チャンネル名
        "variant": variant,
        "hero_inset": hero_inset,
    }
    meta_path = os.path.join(
        os.path.dirname(os.path.abspath(output_path)),
        os.path.splitext(os.path.basename(output_path))[0] + "_meta.json")
    # 既定の出力名 thumbnail.png の場合は従来通り thumbnail_meta.json になる。
    # バリエーション（thumbnail_v1.png など）は自分の meta を持つため、
    # 元のサムネイルの meta を上書きしない。
    try:
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"⚠️ メタ情報の書き込みに失敗しました ({e})。", file=sys.stderr)
    return output_path


def main() -> int:
    parser = argparse.ArgumentParser(description="押したくなるサムネイルを作る。")
    parser.add_argument("--scenario", default=DEFAULT_SCENARIO, help="台本JSON（既定: pending_scenario.json）")
    parser.add_argument("--video", default=DEFAULT_VIDEO, help="動画ファイル（既定: output_shorts.mp4）")
    parser.add_argument("--extra-images", default="", help="追加の主役画像（カンマ区切り）")
    parser.add_argument("--icon", default=DEFAULT_ICON, help="チャンネルアイコン（既定: youtubeicon.png）")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="出力先（既定: thumbnail.png）")
    parser.add_argument("--title", default="", help="タイトルを上書きする")
    parser.add_argument("--number", default="", help="アクセント数字を上書きする")
    parser.add_argument("--no-number", action="store_true", help="数字を出さない")
    parser.add_argument("--channel-name", default=DEFAULT_CHANNEL, help="チャンネル名")
    parser.add_argument("--variant", type=int, default=0, choices=[0, 1, 2],
                        help="レイアウトのバリエーション（0=既定、1/2=審査却下時の作り直し用）")
    parser.add_argument("--hero-inset", type=float, default=0.08,
                        help="主役画像の四辺を切り落とす割合（既定 0.08）")
    parser.add_argument("--skip-if-exists", action="store_true",
                        help="出力先に既存のサムネイルがあれば生成を省略する")
    args = parser.parse_args()

    extra = [p.strip() for p in args.extra_images.split(",") if p.strip()]
    try:
        build_thumbnail(
            scenario_path=args.scenario,
            video_path=args.video,
            extra_images=extra,
            icon_path=args.icon,
            output_path=args.output,
            title_override=args.title,
            number_override=args.number,
            channel_name=args.channel_name,
            no_number=args.no_number,
            variant=args.variant,
            hero_inset=args.hero_inset,
            skip_if_exists=args.skip_if_exists,
        )
    except Exception as e:
        print(f"❌ サムネイルの生成に失敗しました: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
