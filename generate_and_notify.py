import json
import os
import requests
from scenario import generate_script, BOOK_OUTPUT_FILE

DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "")
PENDING_SCENARIO_FILE = "pending_scenario.json"

ENDING_TYPE_LABEL = {
    "loop": "ループ（冒頭フックに戻る）",
    "comment": "コメント誘発",
    "question": "問いを残す",
    "twist": "反転オチ",
}

def _polygon_enabled() -> bool:
    """video_style_config.json の polygon_enabled を読む。読めなければ True（旧挙動）。"""
    try:
        with open("video_style_config.json", "r", encoding="utf-8") as f:
            return bool(json.load(f).get("polygon_enabled", True))
    except Exception:
        return True


def _engine_label(scene: dict, theme: str = "", field: str = "") -> str:
    """シーンの描画エンジン表示（例: ⬟ polygon:bar_graph / 🎬 moviepy）。

    polygon が無効（2026-12-31 の方向転換）のときは常に moviepy と表示する。
    polygon.scene_plan.resolve_scene と同じ判定を使う。import に失敗した
    場合は、明示指定の render_engine / polygon_template だけを表示する。
    """
    if not _polygon_enabled():
        return "🎬 moviepy"
    try:
        from polygon.scene_plan import resolve_scene
        engine, templates = resolve_scene(scene, theme, field, quiet=True)
        if engine == "polygon" and templates:
            return "⬟ polygon:" + "+".join(templates)
        return "🎬 moviepy"
    except Exception:
        engine = scene.get("render_engine", "moviepy") or "moviepy"
        template = scene.get("polygon_template", "") or ""
        if engine == "polygon" and template:
            return f"⬟ polygon:{template}"
        return "🎬 moviepy"


def format_discord_message(script_data: dict) -> str:
    """Discordで見やすく表示するためのテキスト整形"""
    theme = script_data.get("theme", "")
    field = script_data.get("field", "")
    scenes_text = ""
    for i, scene in enumerate(script_data.get("scenes", []), 1):
        hook_mark = "🪝 フック" if scene.get("is_hook") else f"Scene {i}"
        emphasis = scene.get("emphasis_words") or []
        emphasis_line = f"🎯 強調: `{', '.join(emphasis)}`\n" if emphasis else ""
        engine_label = _engine_label(scene, theme, field)
        scenes_text += (
            f"**【{hook_mark}】** ({scene['camera_motion']})\n"
            f"🎛️ 描画エンジン: {engine_label}\n"
            f"🗣️ ナレーション: `{scene['narration']}`\n"
            f"📺 テロップ: **{scene['subtitle_text']}** (色: {scene['subtitle_color']})\n"
            f"{emphasis_line}"
            f"🔍 検索ワード: `{', '.join(scene['visual_search_queries'])}`\n\n"
        )

    ref_book = script_data.get("reference_book", {})
    hook = script_data.get("hook", script_data.get("opening_line", ""))
    ending_type = script_data.get("ending_type", "comment")
    key_facts = script_data.get("key_facts", [])
    facts_text = "\n".join(f"  {i}. {f}" for i, f in enumerate(key_facts, 1)) or "  （なし）"
    total_chars = sum(len(s.get("narration", "")) for s in script_data.get("scenes", []))

    msg = (
        f"✅ **【台本生成完了】このまま自動で動画構築に進みます** ✅\n"
        f"----------------------------------------\n"
        f"📌 **タイトル**: {script_data.get('title')}\n"
        f"📚 **分野**: {script_data.get('field', '—')}\n"
        f"🎯 **テーマ**: {script_data.get('theme')}\n"
        f"📐 **アングル**: {script_data.get('angle')}\n"
        f"⏱️ **ナレーション合計**: 約{total_chars}字（55秒=280〜330字目安）\n\n"
        f"📦 **詰め込んだ事実（{len(key_facts)}個）**:\n{ facts_text}\n\n"
        f"🪝 **フック**: {hook}\n"
        f"🏷️ **フックの型**: {script_data.get('hook_type', '—')} / "
        f"**感情**: {script_data.get('emotion', '—')}\n"
        f"🔁 **結末**: {ENDING_TYPE_LABEL.get(ending_type, ending_type)}\n"
        f"💬 **コメント誘発**: {script_data.get('comment_prompt', '—')}\n\n"
        f"{scenes_text}"
        f"----------------------------------------\n"
        f"📖 **紹介予定の書籍**: 『{ref_book.get('book_title')}』\n"
        f"💬 **固定コメント**: {ref_book.get('hook_comment')}\n"
        f"----------------------------------------\n"
        f"🔥 **【圧縮チェック】**\n"
        f"1. 驚きの事実が3〜4個詰め込まれているか（key_facts）\n"
        f"2. 長さは55秒前後か（ナレーション280〜330字目安）\n"
        f"3. タイトルはテーマ+驚きが分かる具体的なものか（汎用タイトルでないか）\n"
        f"4. 分野は大衆心理・経済・数学などが中心か（生物中心になっていないか）\n"
        f"5. フックは1〜2秒で「続きが見たい」と思わせるか\n"
    )
    return msg


def send_to_discord(script_data: dict):
    if not DISCORD_WEBHOOK_URL:
        print("⚠️ DISCORD_WEBHOOK_URL が設定されていません。コンソール出力のみ行います。")
        return

    payload = {
        "content": format_discord_message(script_data),
        "username": "ショート自動生成"
    }

    res = requests.post(DISCORD_WEBHOOK_URL, json=payload)
    if res.status_code in [200, 204]:
        print("📲 Discordへ通知を送信しました。")
    else:
        print(f"❌ Discord送信失敗: {res.status_code} - {res.text}")


def main():
    # 台本生成
    script = generate_script()
    script_dict = script.model_dump()

    # 保留中データとして保存
    with open(PENDING_SCENARIO_FILE, "w", encoding="utf-8") as f:
        json.dump(script_dict, f, ensure_ascii=False, indent=2)

    # Discord通知
    send_to_discord(script_dict)

if __name__ == "__main__":
    main()
