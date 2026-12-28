import json
import os
import random
import urllib.parse
from collections import defaultdict
from typing import Any, Dict, List, Literal, Optional
from datetime import date, datetime
from google import genai
from pydantic import BaseModel, Field

# --- 定数・パス設定 ---
HISTORY_FILE = "history.json"
SYSTEM_PROMPT_FILE = "system_prompt.txt"
BOOK_OUTPUT_FILE = "reference_book.txt"
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
AMAZON_TRACKING_ID = os.environ.get("AMAZON_TRACKING_ID", "yourtrackingid-22")

# --- トレンド連携 (analyze_trends.py が作る trends.json) ---
TRENDS_FILE = os.environ.get("TRENDS_FILE", "trends.json")
TRENDS_MAX_AGE_DAYS = 7       # これより古い trends.json は無視する
TRENDS_USE_PROBABILITY = 0.5  # 提案テーマを使う確率 (残りは従来のランダム選択)
RECENT_N_FOR_THEME_AVOID = 14  # テーマ重複チェックの対象にする直近の履歴件数（1日1本なら約14日分）

# --- 探索設定 ---
EXPLORE_RATIO = 0.7          # 探索の比率（活用は残り）
MIN_SAMPLES_TO_LEARN = 5     # この本数たまるまでフィードバックを使わない
RECENT_N_FOR_AVOID = 3       # 直近何本と型の組み合わせを被らせないか

# --- 変数1: ジャンル（圧縮雑学風。大衆心理・経済・数学を中心に。生物・動物の生態は扱わない） ---
FIELD_THEMES: Dict[str, List[str]] = {
    "大衆心理": [
        "バンドワゴン効果", "同調圧力の実験", "損失回避の心理",
        "アンカリング効果", "確証バイアス", "デマが広がる仕組み",
        "プラシーボ効果", "選択肢が多すぎると選べない話",
        "行列に並びたくなる心理", "口コミが広がる仕組み",
        "権威への服従（ミルグラム実験）", "傍観者効果",
        "ハロー効果", "サンクコストの罠", "フレーミング効果",
        "社会的証明", "希少性の心理", "デフォルト効果",
        "ピークエンドの法則", "ザイガルニク効果",
    ],
    "経済": [
        "デフレと価格の硬直性", "需要と供給の逆説", "公共財のジレンマ",
        "オークションの勝者の呪い", "インフレの仕組み",
        "金利とお金の価値", "行動経済学のナッジ",
        "ジニ係数と格差", "外部性と環境税",
        "囚人のジレンマ", "ナッシュ均衡",
        "情報の非対称性（レモン市場）", "バブルと群集心理",
        "サブスクリプションの罠", "価格差別の仕組み",
        "機会費用の話", "限界効用逓減", "共有地の悲劇",
    ],
    "数学": [
        "モンティ・ホール問題", "誕生日のパラドックス",
        "ベンフォードの法則", "ゼノンのパラドックス",
        "無限ホテルのパラドックス", "確率の直感に反する話",
        "黄金比の誤解", "フェルマーの最終定理",
        "素数の不思議", "パスカルの賭け", "期待値の罠",
        "条件付き確率の罠", "大数の法則",
        "正規分布と中心極限定理", "フラクタル",
        "四色問題", "鳩の巣原理",
    ],
    "物理": [
        "相対性理論のパラドックス", "光速の限界", "真空崩壊",
        "シュレーディンガーの猫", "時間の遅れ",
    ],
    "歴史": [
        "歴史の裏側の意外な話", "お金の歴史の意外な話",
        "世界の珍しい地理・風習", "暦と時間の意外な話",
        "単位の由来の意外な話",
    ],
    "言語学": [
        "言葉の由来の意外な変遷", "数字の読み方の意外な話",
        "敬語の仕組みの意外な話", "方言に残る古い日本語",
    ],
    "統計": [
        "シンプソンのパラドックス", "平均への回帰",
        "生存者バイアス", "相関と因果の違い",
        "標本の罠", "ベイズの定理",
    ],
}

THEMES = [t for themes in FIELD_THEMES.values() for t in themes]
FIELD_OF_THEME = {t: f for f, themes in FIELD_THEMES.items() for t in themes}

# --- バズり軸1: フックの型（冒頭1〜2秒で引き込む） ---
HOOK_TYPES = [
    "衝撃の事実",      # 「実は〜だった」
    "常識の否定",      # 「〜だと思ってない？」
    "共感の問いかけ",  # 「〜で困ったことない？」
    "数字の衝撃",      # 「99%の人が知らない」
    "損得の警告",      # 「知らないと損する」
    "感情の爆発",      # 「信じられない」
]

# --- バズり軸2: 狙う感情トーン ---
EMOTIONS = [
    "驚き", "怒り・モヤモヤ", "感動", "共感", "好奇心", "笑い",
]

# --- バズり軸3: 結末の型 ---
# loop: 最後の1文が冒頭フックに戻り、ループ再生されやすい
# comment: 視聴者に問いかける一言で締め、コメントを誘う
# question: 問いを残す / twist: 反転オチ
ENDING_TYPES = ["loop", "comment", "question", "twist"]

# --- 変数2: アングル（感情トーン別に分類） ---
ANGLES_BY_EMOTION: Dict[str, List[str]] = {
    "驚き": ["常識の否定", "日常からの抽象化", "構造の合致", "統計・確率のトリック", "物理的解析"],
    "怒り・モヤモヤ": ["禁忌の暴露", "致命的リスク", "監視の恐怖", "最悪のシミュレーション"],
    "感動": ["危機からの生還", "戦時下の異例の交歓", "最期のメッセージ", "探求者の異変"],
    "共感": ["理想と実態の乖離", "予想外の回答", "不条理のゲーム理論"],
    "好奇心": ["無用の効用", "体験設計の秘密", "合理的な最適解", "心理的報酬", "構造のハッキング"],
    "笑い": ["不条理のゲーム理論", "予想外の回答", "理想と実態の乖離"],
}

# 後方互換: 旧名でも参照できるように残す
ANGLES_BY_TONE = ANGLES_BY_EMOTION

# --- 変数3〜7: 型の軸 ---
STYLE_AXES: Dict[str, List[str]] = {
    "語り口": ["圧縮雑学風（くだけた・テンポの速い解説）", "淡々としたドキュメンタリー", "友人に話す口調", "インタビュー形式",
              "軽いツッコミ", "詩的", "ニュース速報風", "先生が教える口調"],
    "構成": ["結論先出し", "問いかけ始まり", "カウントダウン", "ifストーリー",
            "反転オチ", "3つの事実", "Q&A", "比較対決", "事実の連打（3〜4個の事実をテンポよく）"],
    "視点": ["個人の体験", "視聴者本人", "第三者の観察", "モノや動物の視点", "数字の視点"],
    "結末": ["ループ", "オチ（笑い・驚き）", "問いを残す", "行動提案", "余韻"],
    "長さ": ["50秒", "55秒", "60秒"],
}

LENGTH_TO_CHARS = {"50秒": "260〜300字", "55秒": "280〜330字", "60秒": "300〜360字"}
LENGTH_TO_SCENES = {"50秒": "5シーン", "55秒": "6シーン", "60秒": "7シーン"}


class ReferenceBook(BaseModel):
    book_title: str = Field(description="動画テーマをさらに深く知るための実在する名著・学術書・新書・ノンフィクション。確実に実在するもののみ。")
    hook_comment: str = Field(description="固定コメント用の一言。視聴者が答えたくなる問いかけでもよい")
    amazon_url: str = Field(default="", description="書籍のAmazon検索URL（アフィリエイトタグ付き）。Geminiは返さないので、生成後にコード側で付与する")


class Scene(BaseModel):
    narration: str = Field(description="ナレーションの読み上げ原稿")
    visual_search_queries: List[str] = Field(description="Pexels/Pixabay検索用の英語キーワードリスト")
    camera_motion: Literal["zoom_in", "zoom_out", "static"] = Field(description="カメラワーク演出")
    subtitle_text: str = Field(description="画面に表示するテロップ（14文字以内）")
    subtitle_color: Literal["yellow", "white", "cyan"] = Field(description="テロップのフォントカラー")
    subtitle_position: Literal["bottom", "center", "top"] = Field(description="テロップの画面配置位置")
    screen_effect: Optional[Literal["flash", "none"]] = Field(default="none", description="シーン切替時の画面効果")
    is_hook: bool = Field(default=False, description="冒頭フックのシーンかどうか（最初のシーンのみTrue）")
    emphasis_words: List[str] = Field(default_factory=list, description="強調したい語（ズームパンチ・字幕ハイライト用）。ナレーション中の語を1〜3個")
    # --- ポリゴン描画（フェーズ1。デフォルトはMoviePyで旧フォーマットも読める） ---
    render_engine: Literal["moviepy", "polygon"] = Field(
        default="moviepy",
        description="シーンの描画エンジン。moviepy=現状通り、polygon=Three.js描画")
    polygon_template: str = Field(
        default="",
        description="使う型の名前（doors / people_row / line_board 等。+ で複数指定可）。"
                    "render_engine=polygon のとき必須。空ならMoviePyにフォールバック")
    polygon_params: Dict[str, Any] = Field(
        default_factory=dict,
        description="型へのパラメータ（ドアの数、人物の数、数字、色、テロップ文言等）")


class DetailedScript(BaseModel):
    title: str = Field(description="動画タイトル（#Shorts を含める）。圧縮雑学風の具体的なタイトル。テーマと驚きがひと目で分かるもの。「自動生成雑学ショート」のような汎用タイトルは禁止")
    theme: str = Field(description="選定されたテーマ")
    field: str = Field(default="", description="題材の分野（大衆心理／経済／数学／物理／歴史／言語学／統計など）")
    key_facts: List[str] = Field(default_factory=list, description="台本に詰め込んだ驚きの事実（3〜4個）。圧縮チェック用")
    angle: str = Field(description="選定された構成アングル")
    hook: str = Field(description="冒頭1〜2秒で読む強いフック文（20文字以内、挨拶・前置きなし）")
    hook_type: str = Field(description="フックの型（HOOK_TYPES のいずれか）")
    emotion: str = Field(description="狙う感情トーン（EMOTIONS のいずれか）")
    comment_prompt: str = Field(description="視聴者にコメントを促す一言。結末または固定コメントで使う")
    ending_type: Literal["loop", "comment", "question", "twist"] = Field(
        description="結末の型。loop=冒頭フックに戻る、comment=コメント誘発、question=問いを残す、twist=反転オチ"
    )
    opening_line: str = Field(description="冒頭の一文（第1シーンのナレーション冒頭と一致させる）")
    scenes: List[Scene] = Field(description="指定された長さに応じたシーン構成")
    reference_book: ReferenceBook = Field(description="実在書籍データ")
    uncertain_facts: List[str] = Field(default_factory=list, description="確信が持てない事実があれば列挙。なければ空")


# ------------------------------------------------------------
# 履歴管理
# ------------------------------------------------------------
def load_history() -> List[dict]:
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_history_record(script: DetailedScript, style: Dict[str, str], tone: str, mode: str,
                        selected_theme: Optional[str] = None):
    records = load_history()
    records.append({
        "title": script.title,
        "theme": script.theme,
        # 選定時にプロンプトへ渡したテーマ文字列（提案 or プール）。
        # script.theme はモデルが言い換えるため、重複チェックにはこちらを使う。
        # 古い記録には無いので読み側は get で扱うこと。
        "selected_theme": selected_theme,
        "field": script.field,
        "key_facts": script.key_facts,
        "angle": script.angle,
        "tone": tone,
        "hook": script.hook,
        "hook_type": script.hook_type,
        "emotion": script.emotion,
        "comment_prompt": script.comment_prompt,
        "ending_type": script.ending_type,
        "opening_line": script.opening_line,
        "style": style,           # 語り口・構成・視点・結末・長さ
        "mode": mode,             # explore / exploit
        "views": None,            # 以下は投稿後に人間またはAPIで記入
        "likes": None,
        "comments": None,
        "retention": None,
        "swipe_rate": None,
        "avg_view_duration": None,
    })
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)


# ------------------------------------------------------------
# 型の選定（直近と被らない組み合わせ）
# ------------------------------------------------------------
def pick_style(history: List[dict]) -> Dict[str, str]:
    recent_styles = [r.get("style") for r in history[-RECENT_N_FOR_AVOID:] if r.get("style")]
    recent_narration = [s.get("語り口") for s in history[-3:] if s.get("style")] if False else \
                       [r["style"].get("語り口") for r in history[-3:] if r.get("style")]

    for _ in range(50):
        style = {axis: random.choice(options) for axis, options in STYLE_AXES.items()}
        # 直近3本と同一の組み合わせは禁止
        if style in recent_styles:
            continue
        # 同じ語り口を3本連続で使わない
        if len(recent_narration) == 3 and all(n == style["語り口"] for n in recent_narration):
            continue
        return style
    return style


def pick_hook_and_emotion(history: List[dict]):
    """フックの型と感情トーンを選ぶ。直近3本と被らせない。"""
    recent_hooks = [r.get("hook_type") for r in history[-3:] if r.get("hook_type")]
    recent_emotions = [r.get("emotion") for r in history[-3:] if r.get("emotion")]

    hook_candidates = [h for h in HOOK_TYPES if h not in recent_hooks] or HOOK_TYPES
    hook_type = random.choice(hook_candidates)

    emotion_candidates = [e for e in EMOTIONS if e not in recent_emotions] or EMOTIONS
    emotion = random.choice(emotion_candidates)
    return hook_type, emotion


# ------------------------------------------------------------
# トレンド連携 (analyze_trends.py の trends.json を読む)
# ------------------------------------------------------------
def load_trend_suggestions(history: List[dict]) -> List[dict]:
    """trends.json からテーマ提案を読む。無ければ・古ければ・壊れていれば []
    を返し、呼び出し側は従来のランダム選択にフォールバックする。
    除くもの: 直近15本と重なるテーマ、直近14本で採用済みの提案テーマ
    （selected_theme。モデルが theme を言い換えるため提案文字列そのもので
    照合する）、存在しない分野、前日と同分野の提案。"""
    if not os.path.exists(TRENDS_FILE):
        return []
    try:
        with open(TRENDS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("schema_version") != 1:
            print(f"⚠️ {TRENDS_FILE} の schema_version が想定外のため無視します")
            return []
        day = date.fromisoformat(data.get("date", ""))
        if (date.today() - day).days > TRENDS_MAX_AGE_DAYS:
            print(f"⚠️ {TRENDS_FILE} は {data.get('date')} のもので古いため無視します")
            return []
    except Exception as e:
        print(f"⚠️ {TRENDS_FILE} が読めないため無視します: {e}")
        return []
    recent_themes = {r.get("theme") for r in history[-15:]}
    # 採用済みの提案テーマ（直近14本）。古い記録には無いので get で読む。
    recent_selected = {r.get("selected_theme") for r in history[-RECENT_N_FOR_THEME_AVOID:]
                       if r.get("selected_theme")}
    recent_fields = [r.get("field") for r in history[-2:] if r.get("field")]
    out = []
    for s in data.get("suggested_themes", []):
        if not isinstance(s, dict) or not s.get("theme") or not s.get("field"):
            continue
        if s["theme"] in recent_themes or s["theme"] in recent_selected:
            continue
        if s["field"] not in FIELD_THEMES:
            continue
        # 前日と同分野の提案は除く（分野の連投を防ぐ）
        if recent_fields and s["field"] == recent_fields[-1]:
            continue
        out.append(s)
    return out


def pick_theme_and_angle(history: List[dict], emotion: str = "",
                         suggestions: Optional[List[dict]] = None):
    # トレンド提案があれば確率で採用する (テーマ・分野は提案のものを使う)。
    # 戻り値の5番目は採用した提案 (無ければ None)。
    if suggestions and random.random() < TRENDS_USE_PROBABILITY:
        chosen = random.choice(suggestions)
        theme, field = chosen["theme"], chosen["field"]
        recent_tones = [r.get("tone") for r in history[-3:]]
        tones = [t for t in ANGLES_BY_EMOTION
                 if not (len(recent_tones) == 3 and all(x == t for x in recent_tones))]
        tone = emotion if emotion in tones else random.choice(tones)
        angle = random.choice(ANGLES_BY_EMOTION[tone])
        return theme, field, tone, angle, chosen
    recent_themes = {r.get("theme") for r in history[-15:]}
    # 選定時に使ったテーマ文字列（直近14本）。モデルの言い換え前の文字列で照合する。
    recent_selected = {r.get("selected_theme") for r in history[-RECENT_N_FOR_THEME_AVOID:]
                       if r.get("selected_theme")}
    recent_tones = [r.get("tone") for r in history[-3:]]
    recent_fields = [r.get("field") for r in history[-2:] if r.get("field")]

    candidates = [t for t in THEMES
                  if t not in recent_themes and t not in recent_selected] or THEMES
    theme = random.choice(candidates)
    # 同じ分野が3本続かないよう、直近2本と同分野なら選び直す
    for _ in range(10):
        if len(recent_fields) == 2 and len(set(recent_fields)) == 1 \
                and FIELD_OF_THEME.get(theme) == recent_fields[0]:
            theme = random.choice(candidates)
        else:
            break
    field = FIELD_OF_THEME.get(theme, "")

    # 同じ感情トーンを3本連続で使わない
    tones = [t for t in ANGLES_BY_EMOTION if not (len(recent_tones) == 3 and all(x == t for x in recent_tones))]
    tone = emotion if emotion in tones else random.choice(tones)
    angle = random.choice(ANGLES_BY_EMOTION[tone])
    return theme, field, tone, angle, None


# ------------------------------------------------------------
# フィードバック（条件を満たした場合のみ有効）
# ------------------------------------------------------------
def analyze_feedback(history: List[dict]) -> Dict[str, List[str]]:
    """
    軸ごとの選択肢について、MIN_SAMPLES_TO_LEARN本以上の実績があり、
    全体平均を上回るものだけを「採用候補」として返す。
    指標は retention（視聴維持率）を使用。データが足りなければ空を返す。
    バズり軸（フックの型・感情・結末タイプ）も同じ基準で評価する。
    """
    scored = [r for r in history if r.get("retention") is not None and r.get("style")]
    if len(scored) < MIN_SAMPLES_TO_LEARN * 2:
        return {}

    overall = sum(r["retention"] for r in scored) / len(scored)
    adopted: Dict[str, List[str]] = {}

    for axis in STYLE_AXES:
        bucket = defaultdict(list)
        for r in scored:
            bucket[r["style"].get(axis)].append(r["retention"])
        for option, values in bucket.items():
            if len(values) >= MIN_SAMPLES_TO_LEARN and (sum(values) / len(values)) > overall:
                adopted.setdefault(axis, []).append(option)

    # バズり軸（履歴レコードの直下フィールドから評価）
    viral_fields = {"フックの型": "hook_type", "感情": "emotion", "結末タイプ": "ending_type"}
    for axis, field in viral_fields.items():
        bucket = defaultdict(list)
        for r in scored:
            if r.get(field):
                bucket[r[field]].append(r["retention"])
        for option, values in bucket.items():
            if len(values) >= MIN_SAMPLES_TO_LEARN and (sum(values) / len(values)) > overall:
                adopted.setdefault(axis, []).append(option)

    return adopted


def decide_mode(adopted: Dict[str, List[str]]) -> str:
    if not adopted:
        return "explore"
    return "explore" if random.random() < EXPLORE_RATIO else "exploit"


def apply_exploit(style: Dict[str, str], adopted: Dict[str, List[str]]) -> Dict[str, str]:
    """活用モード: 採用済みの要素を一部の軸にだけ反映（全軸は固定しない）"""
    axes = [a for a in adopted.keys() if a in STYLE_AXES]
    axes = random.sample(axes, k=min(2, len(axes))) if axes else []
    for axis in axes:
        style[axis] = random.choice(adopted[axis])
    return style


def apply_exploit_viral(hook_type: str, emotion: str, adopted: Dict[str, List[str]]):
    """活用モード: バズり軸の採用済み要素を反映する。"""
    if adopted.get("フックの型"):
        hook_type = random.choice(adopted["フックの型"])
    if adopted.get("感情"):
        emotion = random.choice(adopted["感情"])
    return hook_type, emotion


# ------------------------------------------------------------
# 書籍リンク
# ------------------------------------------------------------
def build_amazon_url(book_title: str) -> str:
    """書籍タイトルからアフィリエイトタグ付きのAmazon検索URLを作る。"""
    encoded_query = urllib.parse.quote(book_title)
    return f"https://www.amazon.co.jp/s?k={encoded_query}&tag={AMAZON_TRACKING_ID}"


def save_reference_book(ref: ReferenceBook):
    url = ref.amazon_url or build_amazon_url(ref.book_title)
    content = (
        f"【参考文献】\n"
        f"📖 『{ref.book_title}』\n"
        f"{ref.hook_comment}\n"
        f"👉 {url}"
    )
    with open(BOOK_OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"📚 参考文献リンクを '{BOOK_OUTPUT_FILE}' に保存しました。")


# ------------------------------------------------------------
# プロンプト（探索モード既定）
# ------------------------------------------------------------
DEFAULT_PROMPT = """あなたはYouTube Shortsの制作ディレクターです。
目的は「圧縮雑学」スタイルの動画を作ることです。
1テーマに驚きの事実を3〜4個ぎゅっと詰め込み、55秒前後でテンポよく解説します。
過去の成功例を法則として固定してはいけません。指定された型（フック・感情・語り口・構成・視点・結末・長さ）に忠実に作ってください。

【圧縮雑学の型】
- 分野は大衆心理・経済・数学を中心にする（物理・歴史・言語学・統計・ゲーム理論も可）。生物・動物の生態は扱わない。
- 1動画1テーマ。テーマごとに具体的なタイトルを付ける。「自動生成雑学ショート」のような汎用タイトルは禁止。
- タイトルはテーマと驚きがひと目で分かるものにする（例：「ドアを変えたら当たる確率が2倍になる話」「行列に並ぶ人ほど損をしている理由」）。
- 事実は3〜4個。「へえ」で終わらせず、数字・実験・仕組みで裏づける。
- 語り口はくだけた・テンポの速い解説。視聴者に話しかけるように、1文は短く。
- 各シーンに1つの驚きの事実を入れる。事実の連打で最後まで見せる。

【共通ルール】
- 冒頭1〜2秒のフック文でテーマの核心（驚き・結論・違和感・疑問）を提示する。挨拶や前置きは入れない。
- 1文は短く、聞いて意味が取れる文にする。
- テロップ（subtitle_text）は14文字以内。フックのシーンのテロップは特に短く・強くする。
- 数字・固有名詞・年代は確かなものだけ使う。不確かな点は断定せず「とされる」「説がある」と書く。
- 脚色した個人のストーリーは、再現やたとえ話だと分かる表現にする。
- 確信が持てない事実は uncertain_facts に列挙する。
- reference_book は確実に実在する書籍のみ。確信がなければ、定番の入門書・新書を選ぶ。
- 結末は指定の ending_type に従う。loop なら最後の1文が冒頭フックに戻る文にする。
  comment なら視聴者に問いかける一言で締める。question なら問いを残す。twist なら反転オチにする。
- 視聴者がコメントしたくなる問いかけ（comment_prompt）を必ず1つ作る。
- key_facts には台本に詰め込んだ驚きの事実を3〜4個列挙する。"""


def get_base_system_prompt() -> str:
    """system_prompt.txt があれば優先（ただし自動上書きは行わず、人間が編集する運用を推奨）"""
    if os.path.exists(SYSTEM_PROMPT_FILE):
        try:
            with open(SYSTEM_PROMPT_FILE, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if content:
                    return content
        except Exception:
            pass
    return DEFAULT_PROMPT


def build_prompt(theme: str, tone: str, angle: str, style: Dict[str, str],
                 recent: List[dict], hook_type: str = "", emotion: str = "",
                 trend_hint: Optional[dict] = None) -> str:
    forbidden_titles = "\n".join(f"- {r['title']}" for r in recent[-15:] if r.get("title")) or "なし"
    forbidden_openings = "\n".join(f"- {r['opening_line']}" for r in recent[-10:] if r.get("opening_line")) or "なし"
    length = style["長さ"]
    # トレンド提案がある場合のみ、型のヒントを1ブロック追加する。
    # 流行の「型」だけを参考にし、事実の真偽はモデル側で検証する前提。
    trend_section = ""
    if trend_hint:
        ev_title = (trend_hint.get("evidence") or {}).get("video_title", "")
        trend_section = f"""
【トレンドのヒント (今日の流行から。型だけ参考にし、事実は自分で検証すること)】
■ 流行の型: {trend_hint.get('title_pattern', '')}
■ タイトル案: {trend_hint.get('title_example', '')}
■ 根拠となった流行動画: 「{ev_title}」
"""

    return f"""
{get_base_system_prompt()}

【今回の指定】
■ 題材ジャンル: {theme}
■ 分野: {FIELD_OF_THEME.get(theme, '')}
  （このジャンルの中から、「知っているつもりで知らない」具体的な話を自分で1つ選ぶこと。
   生物・動物の生態は扱わない）
■ フックの型: {hook_type}
■ 感情トーン: {emotion}
■ アングル: {angle}
■ 語り口: {style['語り口']}
■ 構成: {style['構成']}
■ 視点: {style['視点']}
■ 結末: {style['結末']}
■ 長さ: {length}（ナレーション合計 {LENGTH_TO_CHARS[length]}、{LENGTH_TO_SCENES[length]}構成）
{trend_section}
【重複禁止（直近のタイトル）】
{forbidden_titles}

【重複禁止（直近の冒頭の一文。似た書き出しも禁止）】
{forbidden_openings}

【出力要件】
- title: 35文字以内、末尾に #Shorts。圧縮雑学風の具体的なタイトル（テーマ+驚きが分かるもの）。
  タイトル案は3つ考え、最も「え、どういうこと？」と思わせるものを採用する。
  「自動生成雑学ショート」「雑学ショート」などの汎用タイトルは禁止。定型タグ（【暴露】【警告】など）は使用禁止。
- field: 題材の分野（上記の分野）。
- key_facts: 台本に詰め込んだ驚きの事実を3〜4個列挙する。
- hook: 冒頭1〜2秒で読む強いフック文。20文字以内。挨拶・前置きなし。
- opening_line: 第1シーンのナレーション冒頭の一文と一致させる（フック文と同じか、フック文から自然につながる文）。
- scenes: 指定の長さと構成に合わせる。各シーンに1つの驚きの事実を入れ、事実の連打になるようにする。第1シーンの is_hook は true にする。各シーンの emphasis_words に、そのシーンで強調したい語（ナレーション中の語）を1〜3個入れる。
- comment_prompt: 視聴者が思わず答えたくなる問いかけを1つ。
- ending_type: loop / comment / question / twist のいずれか。結末の型に合わせて最後の1文を作る。
- 指定された語り口・構成・視点・結末を、全シーンで一貫して守ること。
"""


# ------------------------------------------------------------
# 生成
# ------------------------------------------------------------
def _strip_code_fence(text: str) -> str:
    """JSONの前後についた ```json フェンスを除去する。"""
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines)
    return text


def _strip_additional_properties(obj):
    """JSONスキーマから additionalProperties を再帰的に除去する。

    Scene.polygon_params: Dict[str, Any] があるため
    DetailedScript.model_json_schema() には additionalProperties: true が
    1か所含まれる。Gemini Developer API はこれを拒否する（run 51335231730）。
    除去しても polygon_params は {"type": "object"} として残り、任意の
    キーを入れられる（additionalProperties 未指定＝制限なし扱い）。
    """
    if isinstance(obj, dict):
        return {k: _strip_additional_properties(v) for k, v in obj.items()
                if k != "additionalProperties"}
    if isinstance(obj, list):
        return [_strip_additional_properties(v) for v in obj]
    return obj


def _build_response_schema() -> Dict[str, Any]:
    """response_schema に渡す dict スキーマを作る。

    Pydantic モデルを直接渡すと SDK が生成するスキーマに
    additionalProperties が混ざるため、model_json_schema() から作った
    dict を掃除して渡す（SDK が $defs をインライン化してくれる）。
    構造化出力を復活させるためのもの（run 51336460996 は
    response_schema なしで必須フィールドが返らず検証失敗した）。
    """
    return _strip_additional_properties(DetailedScript.model_json_schema())


def generate_with_gemini(prompt: str) -> DetailedScript:
    client = genai.Client(api_key=GEMINI_API_KEY)
    # モデル名は実在するものに置き換えてください（要確認）
    models_to_try = ["gemini-3.8-flash", "gemini-3.7-flash"]
    for model_name in models_to_try:
        try:
            # 注意: response_schema に Pydantic モデルを直接渡すと、SDK が生成する
            # JSON スキーマに additionalProperties が含まれ、Gemini Developer API
            # が 2026-12-23 現在これを拒否する（run 51335231730 で両モデルとも失敗）。
            # そのため model_json_schema() から additionalProperties を除去した
            # dict スキーマを渡す。構造化出力の強制力はこれで復活する
            # （response_schema を外すと run 51336460996 のように必須フィールドが
            # 返らず検証失敗する）。パースは response.parsed に頼らず
            # JSON 手動パース＋検証のまま（judge_thumbnail.py / judge_video.py
            # と同じ方式で、フェンス付きでも拾える）。
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config={
                    "response_mime_type": "application/json",
                    "response_schema": _build_response_schema(),
                    "seed": random.randint(1, 10000000),
                },
            )
            return DetailedScript.model_validate(json.loads(_strip_code_fence(response.text)))
        except Exception as e:
            print(f"⚠️ {model_name} での生成失敗: {e}。次を試行します...")
    raise RuntimeError("利用可能な全Geminiモデルで台本生成に失敗しました。")


def generate_script() -> DetailedScript:
    history = load_history()

    hook_type, emotion = pick_hook_and_emotion(history)
    suggestions = load_trend_suggestions(history)
    theme, field, tone, angle, trend = pick_theme_and_angle(history, emotion, suggestions)
    style = pick_style(history)

    adopted = analyze_feedback(history)
    mode = decide_mode(adopted)
    if mode == "exploit":
        style = apply_exploit(style, adopted)
        hook_type, emotion = apply_exploit_viral(hook_type, emotion, adopted)

    # トレンド提案を採用した場合はテーマとフックを対で使う (exploit より後で上書き)
    if trend:
        print(f"   トレンド提案を採用: {trend['theme']} ({trend['field']} / {trend['title_pattern']})")
        if trend.get("hook_type") in HOOK_TYPES:
            hook_type = trend["hook_type"]
            print(f"   フックもトレンドに合わせて変更: {hook_type}")

    print("🎲 選定結果:")
    print(f"   モード: {mode}")
    print(f"   ジャンル: {theme} / 分野: {field} / トーン: {tone} / アングル: {angle}")
    print(f"   フック: {hook_type} / 感情: {emotion}")
    print(f"   型: {style}")
    if adopted:
        print(f"   採用済みの要素: {adopted}")
    else:
        print(f"   （フィードバック未反映: 実績が{MIN_SAMPLES_TO_LEARN * 2}本未満）")

    prompt = build_prompt(theme, tone, angle, style, history, hook_type, emotion, trend)
    script = generate_with_gemini(prompt)

    # 生成結果に選定したバズり軸を反映（モデルが返さなかった場合の補完）
    if not script.hook_type:
        script.hook_type = hook_type
    if not script.emotion:
        script.emotion = emotion
    if not script.field:
        script.field = field

    # 参考文献のAmazonリンクを付与（pending_scenario.json にも残る）
    if script.reference_book:
        script.reference_book.amazon_url = build_amazon_url(script.reference_book.book_title)

    print(f"\n✅ 台本生成完了: {script.title}")
    if script.uncertain_facts:
        print(f"⚠️ 要確認の事実: {script.uncertain_facts}")

    # 選定したテーマ文字列（提案 or プール）を記録する。モデルの言い換え後の
    # script.theme では重複チェックがすり抜けるため。
    save_history_record(script, style, tone, mode, selected_theme=theme)
    save_reference_book(script.reference_book)
    return script


if __name__ == "__main__":
    generated = generate_script()
    print("\n--- 生成プレビュー ---")
    print(json.dumps(generated.model_dump(), ensure_ascii=False, indent=2))

