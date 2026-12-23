#!/usr/bin/env python3
"""サムネイル審査エージェント。

視聴者としてサムネイルを押したくなるか、AI製に見えず人の手で作られた
ように見えるか、の2つの指標で合格／却下を判定する。

判定は2段:
  1. 決定的なチェック（コードで測れるもの）:
     サイズ、アイコンの有無、文字のはみ出し、タイトル帯のコントラスト、
     主役画像の端で切れた文字・ラベル、主役画像内の細かすぎる文字、
     タイトルとアクセント数字の重複、フォント（AI感のある既定フォントの検出）、
     文字要素の数、主役画像の枚数。
  2. 視覚モデルによる判定（Gemini API）:
     サムネイル画像を渡し、視聴者目線で「押したくなるか」と
     「人の手で作られたように見えるか」を0〜10で採点させ、合格／却下を
     JSONで返させる。採点は厳しめ（両方7以上で合格）。

使い方:
    python judge_thumbnail.py thumbnail.png
    python judge_thumbnail.py thumbnail.png --scenario pending_scenario.json --video output_shorts.mp4
    python judge_thumbnail.py thumbnail.png --no-vision   # 決定的なチェックだけ
    python judge_thumbnail.py thumbnail.png --title "タイトル" --number "75%"

パイプラインでの使い方（Generate Thumbnail の直後）:
    却下されたら build_thumbnail.py で別バリエーションを作り直す（最大2回）。
    それでも却下なら最も点数の高かったものを採用し、ログとDiscord通知に
    「審査を通らなかったが最良のものを採用」と明記して人の目での確認を促す。
    --video を渡すと、採用したサムネイルを動画の冒頭に差し替える
    （build_video.py が書いた thumbnail_intro.json を読んで、既存の
    冒頭サムネイル部分だけを置き換える。無ければ先頭に挿入する）。

モデル名について:
  gemini-2.5-flash / gemini-2.5-pro は 2026-12-01 に廃止されたため使わない。
  gemini-3.8-flash（Stable）と gemini-3.5-flash-lite（Stable）は
  Google の公式ドキュメント（ai.google.dev/gemini-api/docs/models、
  2026-12-23 確認）にある実在のモデル。scenario.py の gemini-3.8-flash /
  gemini-3.7-flash は同じ名前だが、こちらは公式ドキュメントで実在を確認済み。
  このVMには GEMINI_API_KEY が無いため、生の API 呼び出しはここでは
  検証できていない（CI の初回実行が初めての生テストになる）。API 呼び出しに
  失敗した場合は視覚判定を「利用不可」とし、決定的なチェックだけの判定に
  フォールバックする（パイプラインを止めない）。
"""
import argparse
import base64
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import urllib.request

from PIL import Image, ImageDraw

W, H = 1080, 1920
YELLOW = (255, 210, 0)
NAVY = (16, 24, 48)

# 視覚判定のモデル（公式ドキュメントで実在を確認済み。2.5系は廃止のため使わない）
VISION_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
# 合格ライン（厳しめ。ユーザーが3枚とも却下した水準に合わせる）
VISION_PASS_CLICKABLE = 7
VISION_PASS_HUMAN = 7

JUDGEMENT_FILE = "thumbnail_judgement.json"
META_FILE = "thumbnail_meta.json"
INTRO_SIDECAR = "thumbnail_intro.json"

JUDGE_PROMPT = """あなたはYouTubeショートの視聴者です。今から見せるサムネイル画像（1080x1920の縦型）を見て、視聴者目線で厳しく評価してください。甘く採点してはいけません。少しでも「押したくない」「AIが作ったように見える」と感じたら却下してください。

評価する観点は2つだけです。
1. 押したくなるか: 焦点が1つに絞れているか。小さく表示してもタイトルが読めるか。好奇心をそそるか。ごちゃごちゃして目が散らないか。
2. 人の手で作られたように見えるか: 文字化け・ゆがんだ形・意味不明な細部・汎用ストック写真っぽさ・無難すぎる既定の見た目など、AIっぽさの兆候がないか。タイポグラフィに意図があるか。画像の中の文字が途中で切れていないか。写真とタイトルの内容が合っているか。

次のJSONだけを返してください。説明文やコードブロックは付けないでください。
{"clickable": 0から10の整数, "human_made": 0から10の整数, "verdict": "pass" か "reject", "reasons": ["理由を短く日本語で", "..."], "fix": "直すなら何をどう直すか、1文で日本語で"}
verdict は clickable と human_made が両方7以上のときだけ "pass" にしてください。それ以外は "reject" です。"""


# ---------------------------------------------------------------------------
# 決定的なチェック
# ---------------------------------------------------------------------------

def _lum(rgb):
    """sRGB の相対輝度（WCAG式）。"""
    def ch(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb[0], rgb[1], rgb[2]
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def _contrast_ratio(l1, l2):
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _is_yellow(px):
    return px[0] > 220 and px[1] > 170 and px[2] < 110


def _is_bright_text(px):
    """白・黄・シアンの文字色らしい画素か。"""
    r, g, b = px[0], px[1], px[2]
    mx, mn = max(r, g, b), min(r, g, b)
    if mx > 225 and mn > 200:
        return True  # 白
    if r > 220 and g > 180 and b < 110:
        return True  # 黄
    if r < 110 and g > 190 and b > 220:
        return True  # シアン
    return False


def _stroke_fraction(img_small, box):
    """box 内で「文字の線」らしい画素の割合を測る。

    画素が近傍（3x3）の中央値と大きく違う（＝細い線・文字のストローク）場合に
    カウントする。ベタ塗りの面や滑らかな写真のグラデーションは拾わない。
    """
    x0, y0, x1, y1 = box
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(img_small.width, x1), min(img_small.height, y1)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return 0.0
    px = img_small.load()
    total = 0
    hits = 0
    for y in range(y0 + 1, y1 - 1):
        for x in range(x0 + 1, x1 - 1):
            total += 1
            c = px[x, y]
            # 近傍8画素の平均との差。中心画素が周囲の平均から大きく
            # 外れていれば細い線・文字のストロークとみなす（面の内側や
            # 滑らかなグラデーションでは平均とほぼ一致するため拾わない）。
            s0 = s1 = s2 = 0
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    n = px[x + dx, y + dy]
                    s0 += n[0]
                    s1 += n[1]
                    s2 += n[2]
            d = max(abs(c[0] - s0 / 8), abs(c[1] - s1 / 8), abs(c[2] - s2 / 8))
            if d > 55:
                hits += 1
    return hits / total if total else 0.0


def _true_tile_box(img, det):
    """検出したタイル枠から、黄色い枠線の内側（=主役画像の表示領域）を求める。

    枠線は縦・横に走る黄色い直線なので、タイル付近の列・行の黄色画素数を
    数えて枠線の列・行を特定し、その内側を返す。角丸で検出ボックスが
    内側に寄っていても、枠線そのものの位置から正確な内側が得られる。
    """
    import numpy as np
    a = np.asarray(img).astype(np.int16)
    yellow = (a[:, :, 0] > 220) & (a[:, :, 1] > 170) & (a[:, :, 2] < 110)
    tx0, ty0, tx1, ty1 = det
    h, w = yellow.shape
    y0s, y1s = ty0 + 30, ty1 - 30
    col_counts = yellow[y0s:y1s, :].sum(axis=0)
    need_col = 0.7 * (y1s - y0s)
    left_cols = [x for x in range(max(0, tx0 - 30), min(w, tx0 + 30))
                 if col_counts[x] > need_col]
    right_cols = [x for x in range(max(0, tx1 - 30), min(w, tx1 + 30))
                  if col_counts[x] > need_col]
    row_counts = yellow[:, tx0 + 30:tx1 - 30].sum(axis=1)
    need_row = 0.7 * (tx1 - tx0 - 60)
    top_rows = [y for y in range(max(0, ty0 - 10), min(h, ty0 + 20))
                if row_counts[y] > need_row]
    bot_rows = [y for y in range(max(0, ty1 - 20), min(h, ty1 + 10))
                if row_counts[y] > need_row]
    x0 = max(left_cols) + 1 if left_cols else tx0
    x1 = min(right_cols) - 1 if right_cols else tx1
    y0 = max(top_rows) + 1 if top_rows else ty0
    y1 = min(bot_rows) - 1 if bot_rows else ty1
    return (x0, y0, x1, y1)


def _find_yellow_tiles(img):
    """黄色い枠（主役画像のタイル）を検出し、[x0, y0, x1, y1] の一覧を返す。

    タイルの枠は横方向に長い黄色の直線（上辺・下辺）になる。行ごとに
    黄色画素の最長連続ランを測り、200px以上のランがある行を枠の辺とみなす
    （黄色い文字や黄色いドアは1文字・1枚あたり100px強までのため混ざらない）。
    上部のブランドバー（y<40）と下部のチャンネルバー（y>H-140）は除外する。
    """
    import numpy as np
    a = np.asarray(img).astype(np.int16)
    yellow = (a[:, :, 0] > 220) & (a[:, :, 1] > 170) & (a[:, :, 2] < 110)
    h, w = yellow.shape
    # 各行の 200px 以上の連続ランをすべて集める（タイルが横に並んでいても拾う）
    runs = []  # (y, x0, x1)
    for y in range(40, h - 140):
        row = yellow[y]
        padded = np.concatenate(([False], row, [False]))
        d = np.diff(padded.astype(np.int8))
        starts = np.flatnonzero(d == 1)
        ends = np.flatnonzero(d == -1)
        for s, e in zip(starts, ends):
            if e - s >= 200:
                runs.append((y, int(s), int(e) - 1))
    if not runs:
        return []
    # ランを「x範囲が近く、yが連続する」グループ（＝1つの辺）にまとめる
    clusters = []  # [x0, x1, last_y, y_min, y_max]
    for (y, x0, x1) in sorted(runs, key=lambda r: (r[1], r[0])):
        placed = False
        for c in clusters:
            if abs(x0 - c[0]) <= 20 and abs(x1 - c[1]) <= 20 and y - c[2] <= 3:
                c[0] = min(c[0], x0)
                c[1] = max(c[1], x1)
                c[2] = y
                c[3] = min(c[3], y)
                c[4] = max(c[4], y)
                placed = True
                break
        if not placed:
            clusters.append([x0, x1, y, y, y])
    edges = [(c[3], c[4], c[0], c[1]) for c in clusters]  # (y_min, y_max, x0, x1)
    # 上辺と下辺のペア（x範囲が近く、高さが150〜700px）をタイルにする
    tiles = []
    for i, (y0a, y0b, x0a, x1a) in enumerate(edges):
        best = None
        for (y1a, y1b, x0b, x1b) in edges:
            if y1a <= y0b:
                continue
            height = y1a - y0b
            if 150 <= height <= 700 and abs(x0a - x0b) <= 20 and abs(x1a - x1b) <= 20:
                if best is None or y1a < best[0]:
                    best = (y1a, y1b, x0b, x1b)
        if best is not None:
            y1a, y1b, x0b, x1b = best
            tiles.append((min(x0a, x0b), y0a, max(x1a, x1b), y1b))
    return tiles


def deterministic_judge(image_path, meta=None, title="", number=""):
    """決定的なチェックだけを行う。checks の一覧と (verdict, score) を返す。"""
    checks = []

    def add(name, passed, detail):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    img = Image.open(image_path).convert("RGB")
    w, h = img.size
    px = img.load()

    # 1. サイズ
    aspect_ok = abs(w / h - 9 / 16) < 0.02 and w >= 720
    add("size", aspect_ok, f"{w}x{h}")

    # 2. アイコンの有無（左下の円形アイコン＋黄色リングを画素で確認）
    icon_ok = False
    icon_detail = "アイコン領域に黄色リングが見つからない"
    # アイコンの想定位置（build_thumbnail.py と同じ配置）
    ix0, iy0 = 84, H - 118
    ring_hits = 0
    ring_total = 0
    center_varied = False
    for yy in range(iy0, min(h, iy0 + 108)):
        for xx in range(ix0, min(w, ix0 + 108)):
            dx, dy = xx - (ix0 + 54), yy - (iy0 + 54)
            r = (dx * dx + dy * dy) ** 0.5
            if 48 <= r <= 56:
                ring_total += 1
                if _is_yellow(px[xx, yy]):
                    ring_hits += 1
            elif r < 44:
                # 中心部が紺一色でない（＝アイコン画像がある）か
                if abs(px[xx, yy][0] - NAVY[0]) > 25 or abs(px[xx, yy][1] - NAVY[1]) > 25:
                    center_varied = True
    if ring_total > 0 and ring_hits / ring_total > 0.4 and center_varied:
        icon_ok = True
        icon_detail = f"黄色リング {ring_hits}/{ring_total}、中心に画像あり"
    add("icon_present", icon_ok, icon_detail)

    # 3. 文字のはみ出し（画像の外周に明るい文字色の画素がないか。
    # 上部の黄色いブランドバー（y 0..28）と左下のアイコン（x 60..230）は
    # 仕様のため除外する）
    border_hits = 0
    border_total = 0
    for y in range(32, h - 12):
        for x in list(range(0, 12)) + list(range(w - 12, w)):
            border_total += 1
            if _is_bright_text(px[x, y]):
                border_hits += 1
    for x in range(w):
        for y in list(range(32, 44)):
            border_total += 1
            if _is_bright_text(px[x, y]):
                border_hits += 1
    for x in list(range(0, 60)) + list(range(230, w)):
        for y in range(h - 12, h):
            border_total += 1
            if _is_bright_text(px[x, y]):
                border_hits += 1
    frac = border_hits / border_total if border_total else 0
    add("text_overflow", frac < 0.005,
        f"外周の明るい文字色画素 {border_hits}/{border_total} ({frac:.3%})")

    # 4. タイトル帯のコントラスト（上部35%の明るい5%と中央値の輝度比）
    band = img.crop((0, 28, w, int(h * 0.35))).resize((135, 240))
    lums = sorted(_lum(band.load()[x, y]) for y in range(240) for x in range(135))
    bright = lums[int(len(lums) * 0.95)]
    bg = lums[len(lums) // 2]
    ratio = _contrast_ratio(bright, bg)
    add("contrast", ratio >= 4.5, f"タイトル帯のコントラスト比 {ratio:.1f}:1（基準4.5）")

    # 5. 主役画像の端で切れた文字・ラベル（タイル内側の輪の文字ストローク率）。
    # 枠線の内側を正確に求め、その内側4〜14pxの輪だけを見る（枠線自体は含めない）。
    # タイルの位置は meta の hero_boxes（生成時に記録した配置）があればそれを使い、
    # 無ければ黄色い枠を画像から検出する（meta が無い古いサムネイル用）。
    if isinstance(meta, dict) and meta.get("hero_boxes"):
        tiles = [(b[0], b[1], b[0] + b[2], b[1] + b[3]) for b in meta["hero_boxes"]]
    else:
        tiles = _find_yellow_tiles(img)
    small = img.resize((W // 2, H // 2), Image.LANCZOS)
    edge_cut = []
    for det in tiles:
        tx0, ty0, tx1, ty1 = _true_tile_box(img, det)
        strips = {
            "左": (tx0 + 4, ty0 + 20, tx0 + 14, ty1 - 20),
            "右": (tx1 - 14, ty0 + 20, tx1 - 4, ty1 - 20),
            "上": (tx0 + 20, ty0 + 4, tx1 - 20, ty0 + 14),
            "下": (tx0 + 20, ty1 - 14, tx1 - 20, ty1 - 4),
        }
        for side, box in strips.items():
            f = _stroke_fraction(small, (box[0] // 2, box[1] // 2, box[2] // 2, box[3] // 2))
            if f > 0.02:
                edge_cut.append(f"{side}辺 {f:.1%}")
    add("hero_edge_cut", not edge_cut,
        "タイルの端で切れた文字あり: " + "、".join(edge_cut) if edge_cut else f"タイル{len(tiles)}枚、端の文字ストロークなし")

    # 6. 主役画像内の細かすぎる文字（タイル全体の文字ストローク密度）
    dense = []
    for det in tiles:
        tx0, ty0, tx1, ty1 = _true_tile_box(img, det)
        f = _stroke_fraction(small, (tx0 // 2 + 5, ty0 // 2 + 5, tx1 // 2 - 5, ty1 // 2 - 5))
        if f > 0.08:
            dense.append(f"{f:.1%}")
    add("hero_dense_text", not dense,
        "細かい文字が密集したタイルあり: " + "、".join(dense) if dense else f"タイル{len(tiles)}枚、密集なし")

    # 7. タイトルとアクセント数字の重複
    title_text = (meta or {}).get("title") or (meta or {}).get("title_text", title) \
        if isinstance(meta, dict) else title
    number_text = (meta or {}).get("number", number) if isinstance(meta, dict) else number
    dup = False
    dup_detail = "重複なし"
    if title_text and number_text:
        digits = re.sub(r"\D", "", number_text)
        if digits and digits in re.sub(r"\D", "", title_text):
            dup = True
            dup_detail = f"数字「{number_text}」がタイトルにもある"
    add("duplicate_number", not dup, dup_detail)

    # 8. フォント（AI感のある既定フォントを使っていないか）
    font_file = (meta or {}).get("font", "") or (meta or {}).get("font_file", "") \
        if isinstance(meta, dict) else ""
    font_bad = "noto" in font_file.lower() and "sans" in font_file.lower()
    add("font", not font_bad,
        f"フォント {font_file or '(metaなしのため未確認)'}" + ("（AI感のある既定フォント）" if font_bad else ""))

    # 9. 文字要素の数（metaがある場合のみ）
    if isinstance(meta, dict) and meta.get("text_elements") is not None:
        n = meta["text_elements"]
        add("text_elements", n <= 3, f"文字要素 {n}個（上限3）")
    else:
        add("text_elements", True, "metaなしのため未確認")

    # 10. 主役画像の枚数
    hero_n = (meta or {}).get("hero_count") if isinstance(meta, dict) else None
    if hero_n is None:
        hero_n = len(tiles)
    add("hero_count", 1 <= hero_n <= 3, f"主役画像 {hero_n}枚（1〜3枚）")

    fails = [c for c in checks if not c["passed"]]
    score = max(0, 10 - 2 * len(fails))
    verdict = "pass" if not fails else "reject"
    return {"verdict": verdict, "score": score, "checks": checks}


# ---------------------------------------------------------------------------
# 視覚モデルによる判定
# ---------------------------------------------------------------------------

def vision_judge(image_path, api_key=None):
    """Gemini に画像を渡して視聴者目線で採点させる。

    戻り値: {"clickable": int, "human_made": int, "verdict": str,
              "reasons": [...], "fix": str, "model": str}
    APIキー無し・呼び出し失敗時は None を返す（決定的なチェックだけにフォールバック）。
    """
    api_key = api_key or os.environ.get("GEMINI_API_KEY", "")
    if not api_key:
        print("⚠️ GEMINI_API_KEY が無いため視覚判定は利用不可（決定的なチェックだけを使います）。")
        return None
    try:
        from google import genai
        from google.genai import types
    except Exception as e:
        print(f"⚠️ google-genai の読み込みに失敗 ({e})。視覚判定は利用不可。")
        return None

    with open(image_path, "rb") as f:
        image_bytes = f.read()

    last_error = None
    for model_name in VISION_MODELS:
        try:
            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(
                model=model_name,
                contents=[
                    types.Part.from_bytes(data=image_bytes, mime_type="image/png"),
                    JUDGE_PROMPT,
                ],
                config={
                    "response_mime_type": "application/json",
                },
            )
            data = json.loads(response.text)
            clickable = int(data.get("clickable", 0))
            human_made = int(data.get("human_made", 0))
            verdict = "pass" if (clickable >= VISION_PASS_CLICKABLE
                                 and human_made >= VISION_PASS_HUMAN) else "reject"
            print(f"🔍 視覚判定 ({model_name}): 押したくなる {clickable}/10、"
                  f"人の手に見える {human_made}/10 → {verdict}")
            return {
                "clickable": clickable,
                "human_made": human_made,
                "verdict": verdict,
                "reasons": data.get("reasons", []),
                "fix": data.get("fix", ""),
                "model": model_name,
            }
        except Exception as e:
            last_error = e
            print(f"⚠️ {model_name} での視覚判定に失敗 ({e})。次を試します...")
    print(f"⚠️ 全モデルで視覚判定に失敗 ({last_error})。決定的なチェックだけを使います。")
    return None


def judge(image_path, meta=None, title="", number="", use_vision=True):
    """決定的なチェック＋視覚判定を合わせた総合判定。"""
    det = deterministic_judge(image_path, meta=meta, title=title, number=number)
    vis = vision_judge(image_path) if use_vision else None
    if vis is not None:
        vis_score = (vis["clickable"] + vis["human_made"]) / 2.0
        overall = min(det["score"], vis_score)
        verdict = "pass" if (det["verdict"] == "pass" and vis["verdict"] == "pass") else "reject"
    else:
        vis_score = None
        overall = det["score"]
        verdict = det["verdict"]
    return {
        "verdict": verdict,
        "score": overall,
        "deterministic": det,
        "vision": vis,
        "vision_unavailable": vis is None,
    }


# ---------------------------------------------------------------------------
# バリエーションの再生成・Discord通知・動画の冒頭差し替え
# ---------------------------------------------------------------------------

def load_meta(image_path):
    """サムネイルと同じ場所の meta JSON を読む（無ければ None）。

    meta は画像と同じステム名（thumbnail.png → thumbnail_meta.json、
    thumbnail_v1.png → thumbnail_v1_meta.json）。旧来の thumbnail_meta.json
    もフォールバックで読む。
    """
    base = os.path.dirname(os.path.abspath(image_path))
    stem = os.path.splitext(os.path.basename(image_path))[0]
    for name in (stem + "_meta.json", META_FILE):
        meta_path = os.path.join(base, name)
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return None
    return None


def build_variation(scenario_path, video_path, extra_images, icon_path,
                    output_path, variant, title_override="", number_override=""):
    """build_thumbnail.py で別バリエーションを作る。variant 0/1/2。"""
    from build_thumbnail import build_thumbnail
    return build_thumbnail(
        scenario_path=scenario_path,
        video_path=video_path,
        extra_images=extra_images,
        icon_path=icon_path,
        output_path=output_path,
        title_override=title_override,
        number_override=number_override,
        variant=variant,
    )


def notify_discord(message):
    """Discordへ短い通知を送る（失敗しても止めない）。"""
    url = os.environ.get("DISCORD_WEBHOOK_URL", "")
    if not url:
        print("⚠️ DISCORD_WEBHOOK_URL が無いため Discord 通知は送りません。")
        return False
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps({"content": message, "username": "ショート自動生成"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as res:
            return res.status in (200, 204)
    except Exception as e:
        print(f"⚠️ Discord通知に失敗しました ({e})。")
        return False


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def patch_video_opening(video_path, thumbnail_path, intro_duration=2.5):
    """動画の冒頭を採用したサムネイルに差し替える。

    thumbnail_intro.json があれば、既存の冒頭サムネイル部分（その秒数分）を
    切り落として新しいサムネイルを先頭に付ける。無ければ先頭に挿入する
    （動画全体がその分だけ長くなる）。採用したサムネイルと既存のものが
    同じ内容なら何もしない。
    """
    if not os.path.exists(video_path) or not os.path.exists(thumbnail_path):
        print("⚠️ 動画またはサムネイルが無いため冒頭の差し替えをしません。")
        return False

    sidecar_path = os.path.join(os.path.dirname(os.path.abspath(video_path)), INTRO_SIDECAR)
    old_intro = 0.0
    if os.path.exists(sidecar_path):
        try:
            with open(sidecar_path, "r", encoding="utf-8") as f:
                sidecar = json.load(f)
            old_intro = float(sidecar.get("duration", 0.0))
            old_sha = sidecar.get("sha256", "")
            if old_sha and old_sha == _sha256_file(thumbnail_path):
                print("ℹ️ 冒頭のサムネイルは既に採用したものと同じため差し替えません。")
                return True
        except Exception as e:
            print(f"⚠️ 冒頭情報の読み込みに失敗 ({e})。先頭に挿入します。")

    tmp_out = video_path + ".patched.mp4"
    filt = (
        "[0:v]scale=1080:1920,fps=30,format=yuv420p[v0];"
        f"[1:v]trim=start={old_intro},setpts=PTS-STARTPTS[v1];"
        f"[1:a]atrim=start={old_intro},asetpts=PTS-STARTPTS[a1];"
        f"anullsrc=r=44100:cl=stereo,atrim=0:{intro_duration},asetpts=PTS-STARTPTS[a0];"
        "[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]"
    )
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-loop", "1", "-t", str(intro_duration), "-i", thumbnail_path,
        "-i", video_path,
        "-filter_complex", filt,
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-c:a", "aac", "-r", "30",
        tmp_out,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not os.path.exists(tmp_out) or os.path.getsize(tmp_out) == 0:
        print(f"⚠️ 冒頭の差し替えに失敗しました: {r.stderr.strip()[:300]}")
        if os.path.exists(tmp_out):
            os.remove(tmp_out)
        return False
    os.replace(tmp_out, video_path)
    # 冒頭情報を更新する
    try:
        with open(sidecar_path, "w", encoding="utf-8") as f:
            json.dump({"duration": intro_duration, "thumbnail": os.path.basename(thumbnail_path),
                       "sha256": _sha256_file(thumbnail_path)}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"⚠️ 冒頭情報の更新に失敗 ({e})。")
    print(f"✅ 動画の冒頭を採用したサムネイルに差し替えました（{intro_duration}秒）。")
    return True


# ---------------------------------------------------------------------------
# CLI / パイプライン用エントリ
# ---------------------------------------------------------------------------

def run_judge_flow(image_path, scenario_path="pending_scenario.json",
                   video_path="output_shorts.mp4", extra_images=None,
                   icon_path="youtubeicon.png", max_retries=2,
                   output_path=JUDGEMENT_FILE, use_vision=True,
                   video_to_patch=None, intro_duration=2.5):
    """審査→却下なら最大 max_retries 回バリエーションを作り直して再審査。

    戻り値: 判定結果の dict（adopted には採用したサムネイルのパスが入る）。
    審査を全て通らなくても、最も点数の高かったものを採用して exit 0 で返す
    （パイプラインを止めない）。その場合は judgement に passed=False と
    「審査を通らなかったが最良のものを採用」の旨を記録し、Discordへも送る。
    """
    meta = load_meta(image_path)
    title = (meta or {}).get("title", "") or (meta or {}).get("title_text", "") \
        if isinstance(meta, dict) else ""
    number = (meta or {}).get("number", "") if isinstance(meta, dict) else ""

    attempts = []
    best = None

    result = judge(image_path, meta=meta, title=title, number=number, use_vision=use_vision)
    result["path"] = image_path
    result["attempt"] = 0
    attempts.append(result)
    best = result
    print(f"📋 審査（初回）: {result['verdict']}（スコア {result['score']:.1f}）")

    if result["verdict"] == "reject":
        for attempt in range(1, max_retries + 1):
            variant_path = image_path.replace(".png", f"_v{attempt}.png")
            try:
                build_variation(
                    scenario_path, video_path, extra_images or [], icon_path,
                    variant_path, variant=attempt,
                    title_override=title, number_override=number,
                )
            except Exception as e:
                print(f"⚠️ バリエーション {attempt} の生成に失敗 ({e})。")
                continue
            v_meta = load_meta(variant_path)
            v_title = ((v_meta or {}).get("title", "") or (v_meta or {}).get("title_text", title)) \
                if isinstance(v_meta, dict) else title
            v_number = (v_meta or {}).get("number", number) if isinstance(v_meta, dict) else number
            v_result = judge(variant_path, meta=v_meta, title=v_title, number=v_number,
                             use_vision=use_vision)
            v_result["path"] = variant_path
            v_result["attempt"] = attempt
            attempts.append(v_result)
            print(f"📋 審査（バリエーション {attempt}）: {v_result['verdict']}（スコア {v_result['score']:.1f}）")
            if v_result["score"] > best["score"]:
                best = v_result
            if v_result["verdict"] == "pass":
                break

    passed = best["verdict"] == "pass"
    adopted_path = best["path"]
    if adopted_path != image_path:
        # 採用したバリエーションを正式なサムネイルにする
        try:
            with open(adopted_path, "rb") as src, open(image_path, "wb") as dst:
                dst.write(src.read())
            adopted_path = image_path
            print(f"✅ バリエーション {best['attempt']} を採用して {image_path} にしました。")
        except Exception as e:
            print(f"⚠️ 採用したバリエーションの差し替えに失敗 ({e})。元のまま使います。")
            adopted_path = best["path"]

    judgement = {
        "passed": passed,
        "adopted": adopted_path,
        "best_score": best["score"],
        "best_attempt": best["attempt"],
        "vision_unavailable": best.get("vision_unavailable", False),
        "note": "" if passed else "審査を通らなかったが最良のものを採用。人の目での確認をお願いします。",
        "attempts": [
            {
                "attempt": a["attempt"],
                "path": a["path"],
                "verdict": a["verdict"],
                "score": a["score"],
                "deterministic": a["deterministic"],
                "vision": a["vision"],
            }
            for a in attempts
        ],
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(judgement, f, ensure_ascii=False, indent=2)
    print(f"📝 判定結果を保存しました: {output_path}（passed={passed}）")

    if not passed:
        msg = (
            "⚠️ **【サムネイル審査】通りませんでしたが最良のものを採用しました**\n"
            f"採用: {os.path.basename(adopted_path)}（スコア {best['score']:.1f}）\n"
            "人の目での確認をお願いします。"
        )
        notify_discord(msg)

    if video_to_patch:
        patch_video_opening(video_to_patch, adopted_path, intro_duration=intro_duration)

    return judgement


def main() -> int:
    parser = argparse.ArgumentParser(description="サムネイル審査エージェント。")
    parser.add_argument("image", help="審査するサムネイル画像（PNG）")
    parser.add_argument("--scenario", default="pending_scenario.json", help="台本JSON（バリエーション生成用）")
    parser.add_argument("--video", default="output_shorts.mp4", help="動画ファイル（バリエーション生成用。--patch-video とは別）")
    parser.add_argument("--patch-video", default="", help="採用したサムネイルで冒頭を差し替える動画ファイル")
    parser.add_argument("--extra-images", default="", help="バリエーション生成用の追加画像（カンマ区切り）")
    parser.add_argument("--icon", default="youtubeicon.png", help="チャンネルアイコン")
    parser.add_argument("--title", default="", help="タイトル（metaが無い場合の重複チェック用）")
    parser.add_argument("--number", default="", help="アクセント数字（metaが無い場合の重複チェック用）")
    parser.add_argument("--max-retries", type=int, default=2, help="却下時の作り直し回数（既定2）")
    parser.add_argument("--output", default=JUDGEMENT_FILE, help="判定結果JSONの出力先")
    parser.add_argument("--no-vision", action="store_true", help="視覚判定を使わず決定的なチェックだけにする")
    parser.add_argument("--intro-duration", type=float, default=2.5, help="冒頭サムネイルの長さ（秒）")
    args = parser.parse_args()

    if not os.path.exists(args.image):
        print(f"❌ サムネイルが見つかりません: {args.image}", file=sys.stderr)
        return 1

    # --title/--number が指定されていれば meta より優先して使う
    if args.title or args.number:
        meta = load_meta(args.image)
        if meta is None:
            meta = {}
        if args.title:
            meta["title"] = args.title
        if args.number:
            meta["number"] = args.number
        # meta を差し替えて judge に渡すため、run_judge_flow の前に一時的に
        # load_meta の結果を上書きする簡易な方法として、直接 judge を呼ぶ。
        result = judge(args.image, meta=meta, title=args.title, number=args.number,
                       use_vision=not args.no_vision)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["verdict"] == "pass" else 1

    extra = [p.strip() for p in args.extra_images.split(",") if p.strip()]
    judgement = run_judge_flow(
        args.image,
        scenario_path=args.scenario,
        video_path=args.video,
        extra_images=extra,
        icon_path=args.icon,
        max_retries=args.max_retries,
        output_path=args.output,
        use_vision=not args.no_vision,
        video_to_patch=args.patch_video or None,
        intro_duration=args.intro_duration,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
