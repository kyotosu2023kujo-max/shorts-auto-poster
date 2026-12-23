#!/usr/bin/env python3
"""流行動画・圧縮雑学の分析エージェント (`analyze_trends.py`).

毎日のチェック用スクリプト。3つの情報源から「今伸びているShortsの型」を集め、
`trends.json` と日次ダイジェスト (Markdown) を出す。`scenario.py` は
`trends.json` を読んで、翌日の台本テーマ選びにトレンドを反映させる
(配線は `scenario.py` の `load_trend_suggestions()` を参照)。

情報源 (すべて読み取りのみ):
  1. vidIQ `vidiq_trending_videos` — 日本語Shortsの直近急上昇 (recentVph順)。
     1回 5クレジット。`vidiq-mcp` CLI (このVM専用) を subprocess で呼ぶ。
     CLIが無い環境 (GitHub Actions等) では自動でスキップし、他情報源だけで続行する。
  2. vidIQ `vidiq_channel_videos` — 参考チャンネル「圧縮雑学」の人気Shortsと、
     自チャンネル「好奇心の集まるところ」の最新Shorts (比較用ベースライン)。
     各1回 5クレジット。1日の既定の合計は最大 15クレジット。
     【クレジット予算】2026-12-23時点で残50 (renewable 10 + add-on 40、
     リセット 2027-01-20)。毎日のフル実行 (15/日) では3日ほどで枯渇するため、
     平日は --no-vidiq で bun-cho のみ (0クレジット)、週2回だけフル実行を推奨。
     残高が尽きそうならフル実行を止め、取れた範囲のデータで続行すること。
  3. bun-cho 週間ランキング (https://bun-cho.work/shorts-ranking) — 公開ページを
     urllib で取得して正規表現で解析。認証不要・無料。ブラウザは使わない。

分析内容 (LLM不要の決定論的ルール):
  - タイトル分類: セリフ先出し / 問いかけ・理由 / 数字の衝撃 / 決定的瞬間 /
    答え伏せ / 暴露・常識否定 / ランキング / 比較・対決 / ストーリー展開
  - 冒頭フックの型への対応付け (`scenario.py` の HOOK_TYPES と同じ語彙)
  - 長さ (秒) の中央値・分布、再生速度 (再生回数/時間 = VPH) の中央値・最大値
  - ジャンル分布 (bun-cho の集計 + タイトル/タグからの推定)
  - 圧縮雑学の人気動画の長さ・タイトル型 (52〜60秒・具体名+驚き、の確認)
  - 自チャンネルとのギャップ (再生速度・長さ・タイトル型の比較)
  - `suggested_themes`: 観測された型に紐づく、当チャンネルの分野
    (大衆心理・経済・数学・物理・歴史・言語学・統計) での具体的なテーマ案。
    各案は「根拠となった流行動画・型・VPH」を持つ。テーマ案は提案であり、
    事実の真偽は台本生成時 (Gemini + `uncertain_facts`) で検証される。

出力:
  - `trends.json` (既定: カレントディレクトリ直下。`scenario.py` が同じ場所を読む)
  - 日次ダイジェスト Markdown (既定: `--digest-dir`、ファイル名 `digest-YYYY-MM-DD.md`)
  - 生データのスナップショット (`--save-raw` 指定時のみ。vidIQの生JSON。クレジット節約の
    ため再分析時は `--input` でこのディレクトリを渡す)

使い方:
  python3 analyze_trends.py [--out-dir DIR] [--digest-dir DIR]
      [--input DIR] [--save-raw DIR] [--no-vidiq] [--no-buncho]
      [--max-trending N] [--max-suggestions N]
  --input: vidIQ生JSON (trending.json / assyuku.json / own.json) のある
      ディレクトリ。再分析・検証用で、vidIQを呼ばずクレジットを使わない。
  終了コード: 0=少なくとも1情報源からデータ取得、1=全情報源が失敗。

trends.json の契約 (schema_version=1。`scenario.py` と共有):
  {
    "schema_version": 1,
    "date": "YYYY-MM-DD",            # 集計日 (JST)
    "generated_at": "ISO8601 (JST)",
    "credits_used": 15,             # この実行で使った vidIQ クレジット
    "sources": {"vidiq_trending": {"ok": true, "count": 20, ...}, ...},
    "summary": {"median_vph_trending": 70000, "median_duration_trending_s": 29,
                "median_views_buncho": 3890000, "top_velocity": {...}},
    "top_trending": [{"rank","title","channel","channel_country","video_id","url","views","vph",
                      "duration_s","published_at","engagement_rate",
                      "title_patterns": ["number_shock", ...],
                      "hook_type": "数字の衝撃"}],
                      # hook_type は分類不能のとき null。channel_country は JP/None以外
                      # (言語判定で混入した海外動画) も含むが、最速の選定では JP/None に限る。
    "buncho": {"updated_at": "...", "pool_size": 376, "median_views": 3890000,
               "top_velocity": {...}, "genre_counts": {"スポーツ": 10, ...},
               "hook_type_counts": {"セリフ先出し型": 2, ...},
               "top": [{"rank","title","channel","views","vph","duration_s",
                        "published_at","title_patterns": [...]}]},
    "assyuku": {"channel_id": "UC7_B1Zw6Cq5YjJRbykSXclw",
                "median_duration_s": 58, "title_patterns": {"expose": 9, ...},
                "top": [{"title","video_id","url","views","duration_s",
                         "published_at","title_patterns": [...]}]},
    "own_channel": {"channel_id": "UCeAvg2RoNO46JHJpE6D-RNA",
                    "median_views_recent": 1004, "median_vph_recent": 2.5,
                    "baseline_n": 10,
                    "best_recent": {"title": "...", "vph": 19},
                    "gap_notes": ["..."]},
    "patterns": {"hook_types": [{"hook_type","count","share","example_titles": [...]}],
                 "title_patterns": [{"pattern","count","share","example_titles": [...]}],
                 "length": {"median_s_trending": 29, "median_s_buncho": 32,
                            "median_s_assyuku": 58,
                            "note": "流行全体は20〜40秒中心だが、圧縮雑学型は52〜60秒"},
                 "genres": [{"genre","count","source": "buncho"}]},
    "suggested_themes": [{"theme": "給料が2倍になっても満足度が上がらない理由",
                          "field": "経済", "hook_type": "数字の衝撃",
                          "title_pattern": "number_shock",
                          "title_example": "給料が2倍になっても幸せにならない理由 #Shorts",
                          "why": "…", "evidence": {"source": "buncho",
                                     "video_title": "…", "vph": 218763}}],
    "notes": ["…"]   # 取得失敗・パース不足などの注意点
  }
  - `suggested_themes[].theme` は `scenario.py` のテーマ候補としてそのまま使える
    日本語のテーマ名。`field` は FIELD_THEMES のキーと一致する。
  - `date` が当日でない、または7日より古い `trends.json` は `scenario.py` が無視する。
  - 空の `suggested_themes` は「提案なし」を意味し、エラーではない。
"""

import argparse
import json
import math
import os
import random
import re
import subprocess
import sys
import urllib.request
from collections import Counter
from datetime import datetime, timezone, timedelta

JST = timezone(timedelta(hours=9))

# --- チャンネルID ---
ASSYUKU_CHANNEL_ID = "UC7_B1Zw6Cq5YjJRbykSXclw"   # 圧縮雑学 @AssyukuZatsugaku
OWN_CHANNEL_ID = "UCeAvg2RoNO46JHJpE6D-RNA"        # 好奇心の集まるところ
BUNCHO_URL = "https://bun-cho.work/shorts-ranking"
VIDIQ_MCP_BIN = os.environ.get("VIDIQ_MCP_BIN", "/opt/hatch/bin/vidiq-mcp")
VIDIQ_CREDITS_PER_CALL = 5

TRENDS_FILENAME = "trends.json"


# ============================================================
# タイトル分類
# ============================================================
# 優先順で判定する (1タイトルに複数パターンが付くこともある)。
# pattern -> (表示名, scenario.py の HOOK_TYPES への対応)
TITLE_PATTERNS = {
    "dialogue_first": ("セリフ先出し型", "共感の問いかけ"),
    "question_why": ("問いかけ・理由型", "常識の否定"),
    "number_shock": ("数字の衝撃型", "数字の衝撃"),
    "decisive_moment": ("決定的瞬間型", "衝撃の事実"),
    "hidden_answer": ("答え伏せ型", "衝撃の事実"),
    "expose": ("暴露・常識否定型", "損得の警告"),
    "ranking": ("ランキング型", "数字の衝撃"),
    "compare": ("比較・対決型", "常識の否定"),
    "story_arc": ("ストーリー展開型", "感情の爆発"),
}

_QUOTE_RE = re.compile(r"「[^」]{2,30}」")
_NUMBER_RE = re.compile(r"\d+(\.\d+)?\s*(%|％|倍|万|億|人|回|円|分|秒|割|位|倍)")
_NUMBER_WORD_RE = re.compile(r"(99%|100%|9割|全員|誰も|たった|わずか)")


def classify_title(title: str):
    """タイトルから流行パターンのキーを返す (複数可。優先順)。"""
    t = title or ""
    found = []
    if _QUOTE_RE.search(t) or re.search(r"(って言ったら|と言ったら|と言われたら|って言われた|と聞いたら)", t):
        found.append("dialogue_first")
    if re.search(r"(なぜ|理由|どうして|どういうこと|とは？|のか\？|のか\?|なんで|何が起き)", t):
        found.append("question_why")
    if _NUMBER_RE.search(t) or _NUMBER_WORD_RE.search(t) or re.search(r"\d+選", t):
        found.append("number_shock")
    if re.search(r"(瞬間|まさかの|予想外|その瞬間|衝撃の|奇跡の|神対応)", t):
        found.append("decisive_moment")
    if re.search(r"(秘密|正体|実は|裏側|隠れた|知られざる|暴露|運命は|結末|どうなる|その後|取り出したのは|のは…)", t):
        found.append("hidden_answer")
    if re.search(r"(すぎる|ヤバ|知らない|騙|罠|損する|アホ|バカ|すごすぎ)", t):
        found.append("expose")
    if re.search(r"(TOP\d*|トップ\d*|\d+選|ランキング|ベスト\d*)", t, re.IGNORECASE):
        found.append("ranking")
    if re.search(r"( vs |違い|比較|どっち|対決|反応の違い)", t, re.IGNORECASE):
        found.append("compare")
    if re.search(r"(した結果|った結果|したらこうなる|したあと|してみた|やってみた|〜したら)", t):
        found.append("story_arc")
    return found


def hook_for_patterns(patterns):
    """パターン一覧から代表フック型 (scenario.py の HOOK_TYPES) を1つ選ぶ。
    パターンが1つも無いタイトルは None (分類不能として扱い、集計から除く)。"""
    for p in patterns:
        if p in TITLE_PATTERNS:
            return TITLE_PATTERNS[p][1]
    return None


GENRE_KEYWORDS = [
    ("スポーツ", ["サッカー", "野球", "フリーキック", "スポーツ", "選手", "試合", "優勝", "記録", "シュート", "始球式"]),
    ("お笑い・コント", ["コント", "お笑い", "爆笑", "漫才", "さんま", "浜田", "松本", "芸人"]),
    ("恋愛・修羅場", ["恋愛", "告白", "彼氏", "彼女", "結婚", "元カノ", "モテ", "修羅場", "プロポーズ"]),
    ("アニメ・ゲーム", ["ドラえもん", "アニメ", "ポケモン", "ゲーム", "マイクラ", "クレヨンしんちゃん", "イーブイ", "呪術", "五条"]),
    ("動物", ["猫", "犬", "モモンガ", "イルカ", "鳥", "ハムスター", "ダチョウ", "ペンギン", "カニ"]),
    ("料理・グルメ", ["料理", "グルメ", "レシピ", "食べ", "ハイチュウ", "お菓子", "飴", "レモン"]),
    ("音楽", ["演奏", "トランペット", "歌", "ライブ", "コンサート", "アイドル"]),
    ("雑学・解説", ["理由", "なぜ", "仕組み", "雑学", "実験", "確率", "歴史", "正体", "秘密"]),
]


def guess_genre(title: str, tags=None):
    text = (title or "") + " " + " ".join(tags or [])
    for genre, keywords in GENRE_KEYWORDS:
        if any(k in text for k in keywords):
            return genre
    return "その他"


# ============================================================
# ユーティリティ
# ============================================================
def parse_duration_iso(value):
    """PT59S / PT1M / PT1M5S / 秒数int を秒に変換。失敗時は None。"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", str(value))
    if not m:
        return None
    h, mi, s = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mi * 60 + s


def parse_iso_time(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def hours_since(published_at, now):
    dt = parse_iso_time(published_at)
    if dt is None:
        return None
    hours = (now - dt).total_seconds() / 3600
    return max(hours, 0.25)


def median(values):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    n = len(vals)
    if n % 2:
        return vals[n // 2]
    return (vals[n // 2 - 1] + vals[n // 2]) / 2


def fmt_num(n):
    if n is None:
        return "—"
    return f"{n:,}"


# ============================================================
# vidIQ (vidiq-mcp CLI)
# ============================================================
def vidiq_call(tool: str, arguments: dict):
    """vidiq-mcp CLI を1回呼ぶ。structuredContent を返す。失敗時は None。
    1回 5クレジット。CLIが無ければ (None, 0) でスキップ扱いにする。"""
    if not os.path.exists(VIDIQ_MCP_BIN):
        return None, 0, "vidiq-mcp CLI が無いためスキップ"
    try:
        proc = subprocess.run(
            [VIDIQ_MCP_BIN, "call-tool", "--name", tool,
             "--arguments-json", json.dumps(arguments, ensure_ascii=False)],
            capture_output=True, text=True, timeout=120,
        )
    except Exception as e:
        return None, 0, f"vidiq-mcp 実行失敗: {e}"
    if proc.returncode != 0:
        return None, 0, f"vidiq-mcp 終了コード {proc.returncode}: {proc.stderr[:300]}"
    try:
        data = json.loads(proc.stdout)
    except Exception as e:
        return None, 0, f"vidiq-mcp 出力のパース失敗: {e}"
    sc = data.get("structuredContent") or {}
    used = 0
    credits = sc.get("_credits") or {}
    if isinstance(credits, dict):
        used = credits.get("used") or 0
    return sc, used, ""


# ============================================================
# bun-cho ランキング
# ============================================================
def fetch_text(url: str, timeout=30):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; trends-agent/1.0; +https://www.youtube.com/@user-ug3wx3mb9i)",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def html_to_text(html: str) -> str:
    text = re.sub(r"<script.*?</script>", " ", html, flags=re.S)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.S)
    text = re.sub(r"<[^>]+>", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text


def _clean_lines(block: str):
    return [ln.strip() for ln in block.split("\n") if ln.strip()]


_SKIP_LINE_RES = [
    re.compile(r"前回比"), re.compile(r"登録者比"), re.compile(r"累計再生回数"),
    re.compile(r"公開後平均再生速度"), re.compile(r"前回からの増加"),
    re.compile(r"登録者数比"), re.compile(r"このネタで台本"), re.compile(r"ネタ作成プロンプト"),
    re.compile(r"YouTubeで見る"), re.compile(r"公開日:"), re.compile(r"^#"),
    re.compile(r"^\d+位$"), re.compile(r"^\d+秒$"), re.compile(r"^1分$"),
    re.compile(r"^\d[\d,]* 回"), re.compile(r"^約 ?[\d,]+ 回/時$"),
    re.compile(r"^\+[\d,]+ 回$"), re.compile(r"^[\d,]+%$"),
    # ランキング枠の直後に付く「冒頭の型」分析ブロックの見出し・本文
    re.compile(r"型$"), re.compile(r"型（"), re.compile(r"^【作り】"), re.compile(r"^【なぜ伸びたか】"),
    re.compile(r"^【自分の動画に使うなら】"), re.compile(r"^例:"),
    re.compile(r"^【0〜3秒】"), re.compile(r"^【中盤】"), re.compile(r"^【終盤】"),
    re.compile(r"^【25〜45秒"), re.compile(r"^【50〜60秒"),
]


def _entry_title(block: str):
    """ランキング1枠のテキストからタイトル行を推定する。
    タイトルは枠の先頭付近にあるため、残った候補のうち最初の行を採用する
    (最長行だと後続の分析ブロックの見出しを拾ってしまう)。"""
    cands = []
    for ln in _clean_lines(block):
        if any(rx.search(ln) for rx in _SKIP_LINE_RES):
            continue
        if len(ln) < 4:
            continue
        cands.append(ln)
    if not cands:
        return ""
    return cands[0]


def parse_buncho(text: str):
    """bun-cho ランキングページのテキストを解析する。"""
    result = {"entries": [], "genre_counts": {}, "hook_type_counts": {},
              "median_views": None, "top_velocity": None, "pool_size": None,
              "updated_at": None}
    m = re.search(r"最終更新日時:\s*([^\n]+)", text)
    if m:
        result["updated_at"] = m.group(1).strip()
    m = re.search(r"分析対象プール:\s*[^0-9]*([0-9,]+)\s*本", text)
    if m:
        result["pool_size"] = int(m.group(1).replace(",", ""))
    m = re.search(r"再生数の中央値は\s*約\s*([0-9,]+)\s*万回", text)
    if m:
        result["median_views"] = int(m.group(1).replace(",", "")) * 10000
    m = re.search(r"最も公開後平均再生速度が高い動画は「(.+?)」で、1時間あたり約\s*([\d,]+)\s*回", text, re.S)
    if m:
        result["top_velocity"] = {
            "title": re.sub(r"\s+", " ", m.group(1)).strip(),
            "vph": int(m.group(2).replace(",", "")),
        }
    # 冒頭の型の集計: 「N 本 / 50 本」の直後の「〜型」
    for count, name in re.findall(r"(\d+)\s*本\s*/\s*50\s*本\s*\n\s*([^\n]+型)", text):
        result["hook_type_counts"][name.strip()] = int(count)
    # ジャンル内訳
    sec = text.find("このページの 50 本のジャンルの内訳")
    if sec >= 0:
        tail = text[sec:sec + 3000]
        for genre, count in re.findall(r"\n\s*([^\n]{1,20}?)\s*\n\s*(\d+)\s*本", tail):
            genre = genre.strip()
            if genre and "代表動画" not in genre and "このページ" not in genre:
                result["genre_counts"][genre] = int(count)
    # ランキング本体: 「N位」「M秒」または「1分」ではじまる枠
    starts = [(m.start(), int(m.group(1)), m.group(2))
              for m in re.finditer(r"(?m)^(\d+)位\s*\n\s*(\d+秒|1分)\s*$", text)]
    # 「1位 24秒」のように同行の場合も拾う
    if len(starts) < 10:
        starts = [(m.start(), int(m.group(1)), m.group(2))
                  for m in re.finditer(r"(\d+)位\s*\n\s*(\d+秒|1分)", text)]
    for i, (pos, rank, dur) in enumerate(starts):
        if rank > 50:
            continue
        end = starts[i + 1][0] if i + 1 < len(starts) else pos + 4000
        block = text[pos:end]
        duration_s = 60 if dur == "1分" else int(dur.replace("秒", ""))
        views = None
        mv = re.search(r"累計再生回数\s*\n\s*([\d,]+)", block)
        if mv:
            views = int(mv.group(1).replace(",", ""))
        vph = None
        mp = re.search(r"公開後平均再生速度\s*\n\s*約\s*([\d,]+)", block)
        if mp:
            vph = int(mp.group(1).replace(",", ""))
        published = None
        md = re.search(r"公開日:\s*([0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日)", block)
        if md:
            published = md.group(1)
        channel = ""
        mc = re.search(r"\n\s*([^ \n][^\n]{1,40}?)\s*・\s*公開日:", block)
        if mc:
            channel = mc.group(1).strip()
        title = _entry_title(block)
        if not title or views is None:
            continue
        result["entries"].append({
            "rank": rank, "title": title, "channel": channel,
            "views": views, "vph": vph, "duration_s": duration_s,
            "published_at": published,
        })
    result["entries"].sort(key=lambda e: e["rank"])
    return result


# ============================================================
# テーマ提案プール (観測された型にだけ紐づける)
# ============================================================
# 各案: pattern / field / theme / title_example / hook_type / why
THEME_PLAYBOOK = [
    {"pattern": "expose", "field": "経済",
     "theme": "「手数料無料」の裏で取られているお金の話",
     "title_example": "「手数料無料」の裏で取られているお金の話 #Shorts",
     "hook_type": "損得の警告",
     "why": "「暴露・常識否定型」が今週最多の型。損得の裏側を暴く経済ネタと相性が良い。"},
    {"pattern": "expose", "field": "大衆心理",
     "theme": "「残り1個」の表示に騙される心理",
     "title_example": "「残り1個」に騙される心理 #Shorts",
     "hook_type": "損得の警告",
     "why": "暴露型の流行に合わせ、日常の買い物の罠を暴く心理ネタ。"},
    {"pattern": "number_shock", "field": "経済",
     "theme": "給料が2倍になっても満足度が上がらない理由",
     "title_example": "給料が2倍になっても幸せにならない理由 #Shorts",
     "hook_type": "数字の衝撃",
     "why": "「数字ギャップを冒頭に置く型」が流行の上位で強い。金額の前後比較は数字型と相性が良い。"},
    {"pattern": "number_shock", "field": "数学",
     "theme": "1%の差が100倍の差になる話（複利と指数の罠）",
     "title_example": "1%の差が100倍になる話 #Shorts",
     "hook_type": "数字の衝撃",
     "why": "小さな数字と大きな結果のギャップは「数字の衝撃型」の定番。数学の指数ネタと相性が良い。"},
    {"pattern": "number_shock", "field": "統計",
     "theme": "平均年収の「平均」に騙されている話",
     "title_example": "平均年収に騙されている話 #Shorts",
     "hook_type": "数字の衝撃",
     "why": "スポーツの数字比較ネタが上位に多い日は、数字の裏側を暴く統計ネタが刺さりやすい。"},
    {"pattern": "number_shock", "field": "統計",
     "theme": "プロ野球の「打率3割」のすごさを確率で見た話",
     "title_example": "打率3割がどれだけすごいか確率で見た話 #Shorts",
     "hook_type": "数字の衝撃",
     "why": "スポーツ系が週間ランキング最多の日は、スポーツ×数字の橋渡しネタが作りやすい。"},
    {"pattern": "dialogue_first", "field": "大衆心理",
     "theme": "「みんなやってるよ」の一言で財布が開く仕組み",
     "title_example": "「みんなやってるよ」と言われたら財布が開く理由 #Shorts",
     "hook_type": "共感の問いかけ",
     "why": "「セリフ先出し型」が冒頭の型で最多。強いセリフを題名と1カット目に置く型を心理ネタに転用する。"},
    {"pattern": "dialogue_first", "field": "大衆心理",
     "theme": "「あと1人だけ」と言われると断れなくなる心理",
     "title_example": "「あと1人だけ」と言われると断れない理由 #Shorts",
     "hook_type": "共感の問いかけ",
     "why": "セリフ先出し型の流行に合わせ、日常のセリフをフックにした心理ネタ。"},
    {"pattern": "decisive_moment", "field": "大衆心理",
     "theme": "行列の先頭の人が止まった瞬間に後ろ全員が止まる理由",
     "title_example": "行列の先頭が止まった瞬間、全員が止まる理由 #Shorts",
     "hook_type": "衝撃の事実",
     "why": "「決定的瞬間の切り取り型」が上位に多い。瞬間を予告する題名を同調心理のネタに使う。"},
    {"pattern": "decisive_moment", "field": "経済",
     "theme": "株価が暴落する「その瞬間」に市場で起きていること",
     "title_example": "株価が暴落する瞬間に起きていること #Shorts",
     "hook_type": "衝撃の事実",
     "why": "決定的瞬間型の流行に合わせ、経済の「瞬間」を切り取る。"},
    {"pattern": "question_why", "field": "数学",
     "theme": "宝くじを買う人ほど損をするのに買い続ける理由",
     "title_example": "宝くじを買う人ほど損するのに買い続ける理由 #Shorts",
     "hook_type": "常識の否定",
     "why": "「答えを伏せる型（理由）」が流行。答えを最後まで伏せる構成と期待値ネタの相性が良い。"},
    {"pattern": "question_why", "field": "大衆心理",
     "theme": "「無料」という言葉に弱いのは脳の仕組みだった話",
     "title_example": "「無料」に弱いのは脳の仕組みだった話 #Shorts",
     "hook_type": "常識の否定",
     "why": "「なぜ・理由」型の問いかけタイトルが強い日は、日常の違和感を問う心理ネタが作りやすい。"},
    {"pattern": "hidden_answer", "field": "経済",
     "theme": "「お得」の正体は値上げだった話",
     "title_example": "「お得」の正体は値上げだった話 #Shorts",
     "hook_type": "損得の警告",
     "why": "「正体・秘密」型の答え伏せが流行。値段の裏側を暴く経済ネタに転用する。"},
    {"pattern": "hidden_answer", "field": "大衆心理",
     "theme": "好きな人に告白される確率を上げる「単純接触効果」",
     "title_example": "好きな人に告白される確率を上げる方法 #Shorts",
     "hook_type": "共感の問いかけ",
     "why": "恋愛・修羅場系がランクインする日は、恋愛×心理の橋渡しネタが作りやすい。"},
    {"pattern": "ranking", "field": "数学",
     "theme": "確率が一番ヤバい日常の場面TOP3",
     "title_example": "確率が一番ヤバい日常の場面TOP3 #Shorts",
     "hook_type": "数字の衝撃",
     "why": "ランキング形式（TOP・3選）が流行の型として使われている。カウントダウン構成と相性が良い。"},
    {"pattern": "compare", "field": "経済",
     "theme": "現金とキャッシュレス、結局どっちがお金を使いすぎるのか",
     "title_example": "現金とキャッシュレス、どっちがお金を使いすぎるのか #Shorts",
     "hook_type": "常識の否定",
     "why": "比較・対決型のタイトルが目立つ日は、比較構成の経済ネタが作りやすい。"},
    {"pattern": "story_arc", "field": "大衆心理",
     "theme": "「みんなが間違えた」と聞いた瞬間に答えを変えてしまう心理",
     "title_example": "「みんなが間違えた」と聞いたら答えを変えてしまう理由 #Shorts",
     "hook_type": "共感の問いかけ",
     "why": "「〜した結果」型のストーリー展開が流行。同調実験の物語仕立てと相性が良い。"},
]


def build_suggestions(pattern_counts, evidence_by_pattern, max_n=8):
    """観測されたパターンの多い順にテーマ案を並べる。
    evidence_by_pattern: pattern -> 証拠動画のリスト (VPH順)。
    同じ証拠動画の使い回しを避けるため、パターンごとに順番に振り分ける。"""
    ranked = sorted(pattern_counts.items(), key=lambda kv: -kv[1])
    order = [p for p, _ in ranked]
    picked = []
    seen_themes = set()
    used_evidence = Counter()
    for pattern in order:
        for item in THEME_PLAYBOOK:
            if item["pattern"] != pattern or item["theme"] in seen_themes:
                continue
            pool = evidence_by_pattern.get(pattern, [])
            ev = {}
            if pool:
                ev = pool[used_evidence[pattern] % len(pool)]
                used_evidence[pattern] += 1
            picked.append({
                "theme": item["theme"],
                "field": item["field"],
                "hook_type": item["hook_type"],
                "title_pattern": item["pattern"],
                "title_example": item["title_example"],
                "why": item["why"],
                "evidence": {
                    "source": ev.get("source", ""),
                    "video_title": ev.get("video_title", ""),
                    "vph": ev.get("vph"),
                },
            })
            seen_themes.add(item["theme"])
            if len(picked) >= max_n:
                return picked
    return picked


# ============================================================
# メイン分析
# ============================================================
def analyze(trending_sc, assyuku_sc, own_sc, buncho, now):
    notes = []
    credits_used = 0  # 呼び出し側で加算する (ここでは集計しない)

    # --- vidIQ トレンド ---
    top_trending = []
    non_jp_count = 0
    if trending_sc:
        for i, v in enumerate(trending_sc.get("videos", []), 1):
            published = v.get("videoPublishedAt")
            hrs = hours_since(published, now)
            vph = v.get("vph")
            if vph is None and v.get("viewCount") and hrs:
                vph = v["viewCount"] / hrs
            title = v.get("videoTitle", "")
            patterns = classify_title(title)
            # videoTitleLanguage=ja でも海外チャンネルの動画が混じることがある。
            # 最速の選定では日本 (JP) または国不明のチャンネルだけを対象にする。
            country = v.get("channelCountry")
            if country not in ("JP", None):
                non_jp_count += 1
            top_trending.append({
                "rank": i,
                "title": title,
                "channel": v.get("channelTitle", ""),
                "channel_country": country,
                "video_id": v.get("videoId", ""),
                "url": f"https://www.youtube.com/shorts/{v.get('videoId','')}" if v.get("videoId") else "",
                "views": v.get("viewCount"),
                "vph": round(vph) if vph else None,
                "duration_s": v.get("videoDuration"),
                "published_at": published,
                "engagement_rate": v.get("engagementRate"),
                "title_patterns": patterns,
                "hook_type": hook_for_patterns(patterns),
                "genre": guess_genre(title, v.get("videoTags") or []),
            })
        if non_jp_count:
            notes.append(f"vidIQトレンド {len(top_trending)}本のうち {non_jp_count}本は"
                         f"日本国外チャンネルの動画 (言語判定の混入)。最速の選定からは除いた。")
    else:
        notes.append("vidIQトレンドが取得できなかった (CLI不在・失敗・--no-vidiq)。")

    # --- 圧縮雑学 ---
    assyuku = {"channel_id": ASSYUKU_CHANNEL_ID, "median_duration_s": None,
               "title_patterns": {}, "top": []}
    if assyuku_sc:
        vids = assyuku_sc.get("videos", [])
        durations = [parse_duration_iso(v.get("duration")) for v in vids]
        assyuku["median_duration_s"] = median(durations)
        pat_counter = Counter()
        for v in vids[:15]:
            title = v.get("title", "")
            pats = classify_title(title)
            for p in pats:
                pat_counter[p] += 1
            assyuku["top"].append({
                "title": title,
                "video_id": v.get("videoId", ""),
                "url": f"https://www.youtube.com/shorts/{v.get('videoId','')}" if v.get("videoId") else "",
                "views": v.get("viewCount"),
                "duration_s": parse_duration_iso(v.get("duration")),
                "published_at": v.get("publishedAt"),
                "title_patterns": pats,
            })
        assyuku["title_patterns"] = dict(pat_counter)
    else:
        notes.append("圧縮雑学の人気動画が取得できなかった。")

    # --- 自チャンネル (直近10本をベースラインにする。古い動画まで含めると
    #     VPHが時間で薄まって中央値が意味をなさなくなるため) ---
    own = {"channel_id": OWN_CHANNEL_ID, "median_views_recent": None,
           "median_vph_recent": None, "best_recent": None, "gap_notes": [],
           "baseline_n": 0}
    if own_sc:
        vids = sorted(own_sc.get("videos", []),
                      key=lambda v: v.get("publishedAt") or "", reverse=True)[:10]
        own["baseline_n"] = len(vids)
        views = [v.get("viewCount") for v in vids]
        mv = median(views)
        own["median_views_recent"] = round(mv) if mv is not None else None
        vphs = []
        for v in vids:
            hrs = hours_since(v.get("publishedAt"), now)
            vph = v.get("vph")
            if vph is None and v.get("viewCount") and hrs:
                vph = v["viewCount"] / hrs
            vphs.append(vph)
        mp = median(vphs)
        own["median_vph_recent"] = round(mp, 1) if mp is not None else None
        if vids:
            best = max(vids, key=lambda v: v.get("viewCount") or 0)
            best_vph = best.get("vph")
            if best_vph is None:
                hrs = hours_since(best.get("publishedAt"), now)
                if best.get("viewCount") and hrs:
                    best_vph = best["viewCount"] / hrs
            own["best_recent"] = {
                "title": best.get("title", ""),
                "video_id": best.get("videoId", ""),
                "views": best.get("viewCount"),
                "published_at": best.get("publishedAt"),
                "duration_s": parse_duration_iso(best.get("duration")),
                "vph": round(best_vph) if best_vph else None,
            }
    else:
        notes.append("自チャンネルの最新動画が取得できなかった。")

    # --- bun-cho ---
    buncho_out = {"updated_at": None, "pool_size": None, "median_views": None,
                  "top_velocity": None, "genre_counts": {}, "hook_type_counts": {},
                  "top": []}
    if buncho:
        buncho_out.update({
            "updated_at": buncho.get("updated_at"),
            "pool_size": buncho.get("pool_size"),
            "median_views": buncho.get("median_views"),
            "top_velocity": buncho.get("top_velocity"),
            "genre_counts": buncho.get("genre_counts", {}),
            "hook_type_counts": buncho.get("hook_type_counts", {}),
        })
        for e in buncho.get("entries", [])[:20]:
            pats = classify_title(e["title"])
            buncho_out["top"].append({
                "rank": e["rank"], "title": e["title"], "channel": e["channel"],
                "views": e["views"], "vph": e["vph"], "duration_s": e["duration_s"],
                "published_at": e["published_at"], "title_patterns": pats,
                "hook_type": hook_for_patterns(pats),
            })
    else:
        notes.append("bun-cho ランキングが取得できなかった。")

    # --- パターン集計 (トレンド + bun-cho上位) ---
    pat_counter = Counter()
    hook_counter = Counter()
    unclassified = 0
    examples = {}
    evidence_pool = {}  # pattern -> 証拠動画の上位3本 (VPH順)
    for v in top_trending:
        if not v["title_patterns"]:
            unclassified += 1
        for p in v["title_patterns"]:
            pat_counter[p] += 1
            examples.setdefault(p, []).append(v["title"])
            evidence_pool.setdefault(p, []).append(
                {"source": "vidiq_trending", "video_title": v["title"],
                 "vph": v.get("vph")})
    for v in buncho_out["top"]:
        if not v["title_patterns"]:
            unclassified += 1
        for p in v["title_patterns"]:
            pat_counter[p] += 1
            examples.setdefault(p, []).append(v["title"])
            evidence_pool.setdefault(p, []).append(
                {"source": "buncho", "video_title": v["title"], "vph": v.get("vph")})
    for v in assyuku["top"]:
        for p in v["title_patterns"]:
            pat_counter[p] += 1
            examples.setdefault(p, []).append(v["title"])
    for v in top_trending + buncho_out["top"]:
        if v.get("hook_type"):
            hook_counter[v["hook_type"]] += 1
    # 証拠はパターンごとにVPH上位3本まで。同じ動画の重複 (情報源違い) は除く。
    # テーマ案では使い回しを避けて振り分ける。
    evidence_by_pattern = {}
    for p, pool in evidence_pool.items():
        best_by_title = {}
        for e in pool:
            key = e.get("video_title", "")
            if key not in best_by_title or (e.get("vph") or 0) > (best_by_title[key].get("vph") or 0):
                best_by_title[key] = e
        deduped = sorted(best_by_title.values(), key=lambda e: -(e.get("vph") or 0))
        evidence_by_pattern[p] = deduped[:3]
    if unclassified:
        notes.append(f"タイトルから型を分類できなかった動画が {unclassified}本ある"
                     f"(切り抜き・タグだけのタイトル等)。フック型の集計からは除いた。")

    total_pat = sum(pat_counter.values()) or 1
    title_patterns = [{
        "pattern": p,
        "name_ja": TITLE_PATTERNS[p][0],
        "count": c,
        "share": round(c / total_pat, 3),
        "example_titles": examples.get(p, [])[:3],
    } for p, c in pat_counter.most_common()]
    total_hook = sum(hook_counter.values()) or 1
    hook_types = [{
        "hook_type": h, "count": c, "share": round(c / total_hook, 3),
    } for h, c in hook_counter.most_common()]

    # --- 長さ・速度サマリ ---
    med_dur_trend = median([v.get("duration_s") for v in top_trending])
    med_dur_buncho = median([v.get("duration_s") for v in buncho_out["top"]])
    med_vph_trend = median([v.get("vph") for v in top_trending])
    top_velocity = None
    # 日本 (JP) または国不明のチャンネルに限って最速を選ぶ
    cands = [v for v in top_trending
             if v.get("vph") and v.get("channel_country") in ("JP", None)]
    if cands:
        best = max(cands, key=lambda v: v["vph"])
        top_velocity = {"title": best["title"], "channel": best["channel"],
                        "vph": best["vph"], "views": best["views"],
                        "url": best["url"]}
    elif buncho_out.get("top_velocity"):
        top_velocity = dict(buncho_out["top_velocity"])

    # --- 自チャンネルとのギャップ ---
    if own.get("median_vph_recent") is not None and med_vph_trend:
        own_med = round(own["median_vph_recent"])
        own["gap_notes"].append(
            f"流行Shortsの中央VPHは約{fmt_num(round(med_vph_trend))}回/時で、"
            f"自チャンネル直近{own.get('baseline_n', 0)}本の中央VPH 約{fmt_num(own_med)}回/時 "
            f"とは桁が違う。冒頭3秒のフックと具体的なタイトルが差の主因とみられる。")
        if own.get("best_recent", {}).get("vph"):
            own["gap_notes"].append(
                f"自チャンネルで最も速い直近動画は「{own['best_recent']['title']}」で"
                f"約{fmt_num(own['best_recent']['vph'])}回/時。"
                f"流行の中央値に届くには、まずこの2〜3倍の初速を目指すのが現実的な目標。")
    if assyuku.get("median_duration_s"):
        own["gap_notes"].append(
            f"圧縮雑学の人気動画の長さ中央値は {assyuku['median_duration_s']}秒 "
            f"(52〜60秒中心)。自チャンネルの直近は短めの動画が多く、"
            f"55秒前後・事実3〜4個の圧縮構成が差別化になる。")
    if (own.get("best_recent") or {}).get("title", "").startswith("自動生成雑学ショート"):
        own["gap_notes"].append(
            "自チャンネルの直近動画は汎用タイトル「自動生成雑学ショート」のままのものが多い。"
            "固有タイトル化の修正は viral-mode に入っているため、次回以降の投稿から反映される。")

    # --- ジャンル集計 ---
    genres = []
    for g, c in sorted(buncho_out["genre_counts"].items(), key=lambda kv: -kv[1]):
        genres.append({"genre": g, "count": c, "source": "buncho"})
    genre_counter = Counter(v["genre"] for v in top_trending)
    for g, c in genre_counter.most_common(5):
        if not any(x["genre"] == g and x["source"] == "vidiq_trending" for x in genres):
            genres.append({"genre": g, "count": c, "source": "vidiq_trending"})

    suggestions = build_suggestions(pat_counter, evidence_by_pattern)

    trends = {
        "schema_version": 1,
        "date": now.astimezone(JST).strftime("%Y-%m-%d"),
        "generated_at": now.astimezone(JST).isoformat(timespec="seconds"),
        "credits_used": 0,  # main() で設定
        "sources": {},       # main() で設定
        "summary": {
            "median_vph_trending": round(med_vph_trend) if med_vph_trend else None,
            "median_duration_trending_s": med_dur_trend,
            "median_duration_buncho_s": med_dur_buncho,
            "median_duration_assyuku_s": assyuku.get("median_duration_s"),
            "median_views_buncho": buncho_out.get("median_views"),
            "top_velocity": top_velocity,
        },
        "top_trending": top_trending,
        "buncho": buncho_out,
        "assyuku": assyuku,
        "own_channel": own,
        "patterns": {
            "hook_types": hook_types,
            "title_patterns": title_patterns,
            "length": {
                "median_s_trending": med_dur_trend,
                "median_s_buncho": med_dur_buncho,
                "median_s_assyuku": assyuku.get("median_duration_s"),
                "note": "流行全体は20〜40秒中心だが、圧縮雑学型は52〜60秒。"
                        "当チャンネルは55秒前後の圧縮構成を維持する。",
            },
            "genres": genres,
        },
        "suggested_themes": suggestions,
        "notes": notes,
    }
    return trends


# ============================================================
# ダイジェスト Markdown
# ============================================================
def render_digest(trends: dict) -> str:
    date = trends["date"]
    s = trends["summary"]
    lines = []
    lines.append(f"# トレンドダイジェスト {date}")
    lines.append("")
    lines.append(f"生成: {trends['generated_at']} (JST) / vidIQ使用クレジット: {trends['credits_used']}")
    lines.append("")
    lines.append("## サマリ")
    lines.append("")
    lines.append(f"- 流行Shorts (vidIQ・日本語・直近急上昇) の中央VPH: "
                 f"{fmt_num(s['median_vph_trending'])}回/時")
    lines.append(f"- 長さの中央値: 流行 {s['median_duration_trending_s']}秒 / "
                 f"bun-cho {s['median_duration_buncho_s']}秒 / "
                 f"圧縮雑学 {s['median_duration_assyuku_s']}秒")
    lines.append(f"- bun-cho週間ランキングの再生数中央値: {fmt_num(s['median_views_buncho'])}回")
    if s.get("top_velocity"):
        tv = s["top_velocity"]
        lines.append(f"- 最速の動画: 「{tv.get('title','')}」"
                     f"({tv.get('channel','')}、約{fmt_num(tv.get('vph'))}回/時)")
    lines.append("")
    lines.append("## 流行りの型 (タイトル・フック)")
    lines.append("")
    for p in trends["patterns"]["title_patterns"][:6]:
        lines.append(f"- **{p['name_ja']}** {p['count']}件 (シェア{p['share']:.0%})"
                     f" — 例: 「{p['example_titles'][0]}」" if p["example_titles"] else
                     f"- **{p['name_ja']}** {p['count']}件")
    lines.append("")
    lines.append("フック型の内訳:")
    for h in trends["patterns"]["hook_types"]:
        lines.append(f"- {h['hook_type']}: {h['count']}件 ({h['share']:.0%})")
    lines.append("")
    lines.append("## ジャンル (bun-cho週間ランキング)")
    lines.append("")
    for g in trends["patterns"]["genres"]:
        if g["source"] == "buncho":
            lines.append(f"- {g['genre']}: {g['count']}本")
    lines.append("")
    lines.append("## 急上昇トップ10 (vidIQ)")
    lines.append("")
    lines.append("| # | タイトル | 再生速度 | 再生回数 | 長さ |")
    lines.append("|---|---|---|---|---|")
    for v in trends["top_trending"][:10]:
        lines.append(f"| {v['rank']} | {v['title']} | {fmt_num(v.get('vph'))}回/時 | "
                     f"{fmt_num(v.get('views'))}回 | {v.get('duration_s')}秒 |")
    lines.append("")
    lines.append("## bun-cho週間ランキング上位10")
    lines.append("")
    lines.append("| 順位 | タイトル | 再生速度 | 再生回数 | 長さ |")
    lines.append("|---|---|---|---|---|")
    for v in trends["buncho"]["top"][:10]:
        lines.append(f"| {v['rank']} | {v['title']} | {fmt_num(v.get('vph'))}回/時 | "
                     f"{fmt_num(v.get('views'))}回 | {v.get('duration_s')}秒 |")
    lines.append("")
    lines.append("## 圧縮雑学の人気動画 (上位5)")
    lines.append("")
    for v in trends["assyuku"]["top"][:5]:
        lines.append(f"- 「{v['title']}」 {fmt_num(v.get('views'))}回・{v.get('duration_s')}秒")
    lines.append("")
    lines.append("## 自チャンネルとの比較")
    lines.append("")
    own = trends["own_channel"]
    lines.append(f"- 直近{own.get('baseline_n', '')}本の再生数中央値: {fmt_num(own.get('median_views_recent'))}回、"
                 f"中央VPH: {fmt_num(own.get('median_vph_recent'))}回/時")
    for note in own.get("gap_notes", []):
        lines.append(f"- {note}")
    lines.append("")
    lines.append("## 明日のテーマ案 (suggested_themes)")
    lines.append("")
    for i, t in enumerate(trends["suggested_themes"], 1):
        ev = t.get("evidence", {})
        lines.append(f"{i}. **{t['theme']}** ({t['field']} / フック: {t['hook_type']} / "
                     f"型: {t['title_pattern']})")
        lines.append(f"   - タイトル案: 「{t['title_example']}」")
        lines.append(f"   - 根拠: {t['why']}")
        if ev.get("video_title"):
            lines.append(f"   - 証拠動画 ({ev.get('source','')}): 「{ev['video_title']}」"
                         f" 約{fmt_num(ev.get('vph'))}回/時")
    lines.append("")
    if trends.get("notes"):
        lines.append("## 注意点")
        lines.append("")
        for n in trends["notes"]:
            lines.append(f"- {n}")
        lines.append("")
    lines.append("## 情報源")
    lines.append("")
    for key, src in trends["sources"].items():
        lines.append(f"- {key}: {'OK' if src.get('ok') else 'NG'}"
                     f"{' (' + str(src.get('count')) + '件)' if src.get('count') is not None else ''}"
                     f"{' — ' + src['error'] if src.get('error') else ''}")
    lines.append("")
    return "\n".join(lines)


# ============================================================
# CLI
# ============================================================
def load_input_file(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("structuredContent") or data


def main(argv=None):
    ap = argparse.ArgumentParser(description="流行動画・圧縮雑学の分析エージェント")
    ap.add_argument("--out-dir", default=".", help="trends.json の出力先 (既定: カレント)")
    ap.add_argument("--digest-dir", default=None, help="ダイジェストMarkdownの出力先 (既定: --out-dir)")
    ap.add_argument("--input", default=None, help="vidIQ生JSONのあるディレクトリ (再分析用・クレジット不使用)")
    ap.add_argument("--save-raw", default=None, help="vidIQ生JSONの保存先ディレクトリ")
    ap.add_argument("--no-vidiq", action="store_true", help="vidIQを呼ばない")
    ap.add_argument("--no-buncho", action="store_true", help="bun-choを取得しない")
    ap.add_argument("--max-trending", type=int, default=20, help="vidIQトレンド取得件数 (既定20)")
    ap.add_argument("--max-suggestions", type=int, default=8, help="テーマ案の上限 (既定8)")
    ap.add_argument("--date", default=None, help="集計日 YYYY-MM-DD (既定: 今日 JST。テスト用)")
    args = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    if args.date:
        y, m, d = (int(x) for x in args.date.split("-"))
        now = datetime(y, m, d, 12, 0, tzinfo=JST)

    credits_used = 0
    sources = {}
    trending_sc = assyuku_sc = own_sc = None
    buncho = None

    # --- vidIQ ---
    if args.input:
        for key, fname in (("trending", "trending.json"),
                           ("assyuku", "assyuku.json"), ("own", "own.json")):
            path = os.path.join(args.input, fname)
            if os.path.exists(path):
                try:
                    sc = load_input_file(path)
                    if key == "trending":
                        trending_sc = sc
                    elif key == "assyuku":
                        assyuku_sc = sc
                    else:
                        own_sc = sc
                    n = len((sc or {}).get("videos", []))
                    sources[f"vidiq_{key}"] = {"ok": True, "count": n, "from": "input"}
                except Exception as e:
                    sources[f"vidiq_{key}"] = {"ok": False, "count": 0, "error": str(e)}
            else:
                sources[f"vidiq_{key}"] = {"ok": False, "count": 0, "error": f"{fname} が無い"}
        print("vidIQ: --input から読み込み (クレジット不使用)")
    elif not args.no_vidiq:
        week_ago = (now - timedelta(days=7)).strftime("%Y-%m-%d")
        sc, used, err = vidiq_call("vidiq_trending_videos", {
            "videoFormat": "short", "videoTitleLanguage": "ja",
            "sortBy": "recentVph", "limit": args.max_trending,
            "videoPublishedAfter": week_ago,
            "userGoal": "Find fast-growing Japanese Shorts trends to pick tomorrow video themes for a Japanese trivia Shorts channel",
        })
        credits_used += used
        trending_sc = sc
        sources["vidiq_trending"] = {"ok": sc is not None,
                                     "count": len((sc or {}).get("videos", [])),
                                     "credits": used, "error": err or None}
        if args.save_raw and sc is not None:
            os.makedirs(args.save_raw, exist_ok=True)
            with open(os.path.join(args.save_raw, "trending.json"), "w", encoding="utf-8") as f:
                json.dump({"structuredContent": sc}, f, ensure_ascii=False, indent=2)
        for key, channel_id, goal in (
                ("assyuku", ASSYUKU_CHANNEL_ID, "Check the reference channel Assyuku Zatsugaku most popular Shorts to learn title and length patterns"),
                ("own", OWN_CHANNEL_ID, "Check our own channel recent Shorts performance as baseline")):
            sc, used, err = vidiq_call("vidiq_channel_videos", {
                "channelId": channel_id,
                "popular": key == "assyuku", "videoFormat": "short",
                "userGoal": goal,
            })
            credits_used += used
            if key == "assyuku":
                assyuku_sc = sc
            else:
                own_sc = sc
            sources[f"vidiq_{key}"] = {"ok": sc is not None,
                                       "count": len((sc or {}).get("videos", [])),
                                       "credits": used, "error": err or None}
            if args.save_raw and sc is not None:
                os.makedirs(args.save_raw, exist_ok=True)
                with open(os.path.join(args.save_raw, f"{key}.json"), "w", encoding="utf-8") as f:
                    json.dump({"structuredContent": sc}, f, ensure_ascii=False, indent=2)
    else:
        print("vidIQ: --no-vidiq のためスキップ")

    # --- bun-cho ---
    if not args.no_buncho:
        try:
            html = fetch_text(BUNCHO_URL)
            buncho = parse_buncho(html_to_text(html))
            n = len(buncho["entries"])
            sources["buncho"] = {"ok": n > 0, "count": n,
                                 "error": None if n > 0 else "エントリが0件 (ページ構造の変化の疑い)"}
            print(f"bun-cho: {n}件取得 (更新 {buncho.get('updated_at')})")
        except Exception as e:
            sources["buncho"] = {"ok": False, "count": 0, "error": str(e)}
            print(f"bun-cho 取得失敗: {e}")
    else:
        print("bun-cho: --no-buncho のためスキップ")

    trends = analyze(trending_sc, assyuku_sc, own_sc, buncho, now)
    trends["credits_used"] = credits_used
    trends["sources"] = sources
    # --max-suggestions が既定と違う場合の切り詰め
    if len(trends["suggested_themes"]) > args.max_suggestions:
        trends["suggested_themes"] = trends["suggested_themes"][:args.max_suggestions]

    os.makedirs(args.out_dir, exist_ok=True)
    out_path = os.path.join(args.out_dir, TRENDS_FILENAME)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(trends, f, ensure_ascii=False, indent=2)

    digest_dir = args.digest_dir or args.out_dir
    os.makedirs(digest_dir, exist_ok=True)
    digest_path = os.path.join(digest_dir, f"digest-{trends['date']}.md")
    with open(digest_path, "w", encoding="utf-8") as f:
        f.write(render_digest(trends))

    ok_sources = sum(1 for s in sources.values() if s.get("ok"))
    print(f"完了: {out_path}")
    print(f"ダイジェスト: {digest_path}")
    print(f"情報源 OK {ok_sources}/{len(sources)} / vidIQクレジット使用 {credits_used}")
    print(f"テーマ案 {len(trends['suggested_themes'])}件")
    if ok_sources == 0:
        print("全情報源が失敗したため終了コード1を返す")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
