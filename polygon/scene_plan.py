"""polygon/scene_plan.py — DetailedScript + measured audio lengths -> scene plans.

Rules (from the integration design):
1. BOUND (scene boundaries) is computed from MEASURED audio lengths, never
   hard-coded. Whole-script bound: [0.3, 0.3+d0, 0.3+d0+d1, ...],
   total = bound[-1] + 0.77 (lead-in 0.3s + tail 0.77s, as in the prototypes).
2. Per-scene plans are standalone clips: duration = that scene's audio length.
3. Living-creature scenes are NEVER polygon: if narration/theme/subtitle
   contains a creature keyword, the scene is forced to "moviepy" even when
   the script asks for polygon (each species would need a hand-made model).
4. Subtitles are drawn by MoviePy; the DOM telop comes from
   polygon_params["telop"] (falling back to the scene's subtitle_text).
5. Template selection lives in resolve_scene() (explicit template, then
   the AUTO_TEMPLATE_RULES keyword table, then moviepy) and is shared by
   build_plan, build_video.build_main, and generate_and_notify so all
   three agree on which scenes are polygon.

Usage:
    python scene_plan.py --script pending_scenario.json --durations durations.json
                         --out polygon/work/scene_plan.json [--fps 24]
durations.json is {"durations": [...]} or a plain JSON list of per-scene
seconds (as returned by build_video.generate_voice / librosa).
"""

import argparse
import json
import os
import sys

LEAD_IN = 0.3
TAIL = 0.77

# Creature keywords: any scene whose narration/theme/subtitle contains one of
# these is forced back to MoviePy/Pexels (templates do not cover living things).
LIVING_KEYWORDS = [
    "動物", "生き物", "魚", "鳥", "犬", "猫", "馬", "牛", "豚", "猿", "象", "熊",
    "蛇", "虫", "蝶", "蜂", "クジラ", "イルカ", "ペンギン", "カエル", "カメ",
    "人間以外", "生物", "生態", "進化", "恐竜", "微生物", "細菌", "ウイルス",
    "animal", "fish", "bird", "dog", "cat", "whale", "dolphin", "penguin",
    "frog", "turtle", "insect", "butterfly", "bee", "snake", "monkey",
    "elephant", "bear", "dinosaur", "bacteria", "virus", "creature",
]

# Templates implemented in polygon/lib/types/ (phase 1 + phase 2).
KNOWN_TEMPLATES = {
    "doors", "people_row", "line_board", "number_pill",
    "bar_graph", "corridor", "coins", "arrow_scale", "counter",
}

# Keyword table for automatic template selection (phase 2, design rule 4).
# Priority order = the order of this list: the first rule that matches wins.
# Each rule: (template, fields, keywords).
#   fields: set of field names this rule applies to, or None for any field.
#     A rule is skipped when a field is given and none of its fields appears
#     in it (substring match, so "経済・統計" matches both "経済" and "統計").
#     When no field is given, the rule matches on keywords alone.
#   keywords: matched (case-insensitive) against field + theme + narration
#     + subtitle_text. Note "確率" belongs to doors (math field only), so a
#     probability-change narration in another field can still reach counter
#     via "確率が" / "％" / "倍".
#   "得" / "損" are deliberately matched as "得する" / "損する" etc.:
#   bare "得" would also match everyday words like "得る" / "得られる".
AUTO_TEMPLATE_RULES = [
    ("doors", {"数学"},
     ["ドア", "door", "モンティ", "monty", "確率"]),
    ("people_row", {"大衆心理", "心理"},
     ["人", "集団", "同調", "投票"]),
    ("bar_graph", {"経済", "統計"},
     ["成長率", "比較", "棒グラフ", "売上", "割合", "グラフ"]),
    ("corridor", {"数学"},
     ["100", "無限", "ホテル", "スケール"]),
    ("coins", {"経済"},
     ["複利", "バブル", "貯金", "投資", "コイン", "お金"]),
    ("arrow_scale", None,
     ["トレードオフ", "比べ", "損得", "得する", "得をした", "損する", "損をした"]),
    ("counter", None,
     ["確率が", "％", "%", "カウント", "倍"]),
]


def _parse_templates(template) -> list:
    """Parse a polygon_template value (single name, "+"-joined names, or list)."""
    if isinstance(template, str):
        return [t.strip() for t in template.split("+") if t.strip()]
    if isinstance(template, (list, tuple)):
        return [str(t).strip() for t in template if str(t).strip()]
    return []


def resolve_scene(scene: dict, theme: str = "", field: str = "",
                  label: str = "", quiet: bool = False) -> tuple:
    """Decide a scene's render engine and polygon templates.

    Returns (engine, templates): engine is "polygon" or "moviepy",
    templates is the list of template names (empty for moviepy).
    Shared by scene_plan.build_plan, build_video.build_main, and
    generate_and_notify.format_discord_message so all three agree.

    Rules (in order):
    1. Living-creature scenes are ALWAYS moviepy, even when a polygon
       template is explicitly specified (no exceptions, not even for
       number-only displays like counter).
    2. An explicitly specified polygon_template is used as-is; an unknown
       template name falls back to moviepy with a warning.
    3. Otherwise guess from the keyword table (AUTO_TEMPLATE_RULES).
    4. No guess -> moviepy (do not force a polygon render).
    """
    prefix = f"{label}: " if label else ""

    # 1. Living creatures are never polygon (design rule 5, no exceptions).
    merged = {**scene, "theme": theme or scene.get("theme", "")}
    if scene_has_living_creature(merged):
        if not quiet:
            print(f"⚠️ {prefix}生き物キーワードを含むため MoviePy にフォールバックします。")
        return "moviepy", []

    # 2. Explicit template wins (unknown names fall back to moviepy).
    templates = _parse_templates(scene.get("polygon_template", "") or "")
    if templates:
        unknown = [t for t in templates if t not in KNOWN_TEMPLATES]
        if unknown:
            if not quiet:
                print(f"⚠️ {prefix}未知のテンプレート {unknown} を指定。MoviePyにフォールバックします。")
            return "moviepy", []
        return "polygon", templates

    # 3. Guess from the keyword table (first match wins).
    text = " ".join([
        str(field or ""),
        str(theme or ""),
        str(scene.get("narration", "")),
        str(scene.get("subtitle_text", "")),
    ]).lower()
    script_field = str(field or "")
    for name, fields, keywords in AUTO_TEMPLATE_RULES:
        if fields and script_field and not any(f in script_field for f in fields):
            continue
        if any(kw.lower() in text for kw in keywords):
            return "polygon", [name]

    # 4. No guess -> moviepy.
    return "moviepy", []


def scene_has_living_creature(scene: dict) -> bool:
    """True if the scene's text mentions a living creature (see LIVING_KEYWORDS)."""
    text = " ".join([
        str(scene.get("narration", "")),
        str(scene.get("subtitle_text", "")),
        str(scene.get("theme", "")),
    ])
    lowered = text.lower()
    return any(kw.lower() in lowered for kw in LIVING_KEYWORDS)


def load_durations(path: str):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        return [float(x) for x in data.get("durations", [])]
    return [float(x) for x in data]


def build_plan(script: dict, durations, fps: int = 24, brand: str = "好奇心の集まるところ") -> dict:
    scenes = script.get("scenes", [])
    if len(durations) != len(scenes):
        raise ValueError(
            f"durations ({len(durations)}) do not match scenes ({len(scenes)})"
        )
    bound = [LEAD_IN]
    for d in durations:
        bound.append(bound[-1] + d)
    total = bound[-1] + TAIL

    plan_scenes = []
    for i, (scene, dur) in enumerate(zip(scenes, durations)):
        params = dict(scene.get("polygon_params") or {})
        engine, templates = resolve_scene(
            scene,
            theme=script.get("theme", ""),
            field=script.get("field", ""),
            label=f"シーン {i+1}",
        )
        telop_text = params.get("telop") or scene.get("subtitle_text", "")
        telop_cls = params.get("telop_cls", "")
        plan_scenes.append({
            "index": i,
            "render_engine": engine,
            "templates": templates,
            "params": params,
            "telop": {"text": telop_text, "cls": telop_cls},
            "start": bound[i],
            "end": bound[i + 1],
            "duration": dur,
        })

    return {
        "title": script.get("title", ""),
        "theme": script.get("theme", ""),
        "field": script.get("field", ""),
        "total": total,
        "fps": fps,
        "bound": bound,
        "brand": brand,
        "scenes": plan_scenes,
    }


def scene_plan_filename(plan: dict, scene_index: int) -> dict:
    """Per-scene render plan for one standalone clip (render.js input)."""
    s = plan["scenes"][scene_index]
    return {
        "width": 1080,
        "height": 1920,
        "fps": plan.get("fps", 24),
        "duration": s["duration"],
        "templates": s["templates"],
        "params": s["params"],
        "telop": s["telop"],
        "brand": plan.get("brand", "好奇心の集まるところ"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Build scene_plan.json from a script + audio durations")
    ap.add_argument("--script", required=True, help="DetailedScript JSON (pending_scenario.json)")
    ap.add_argument("--durations", required=True, help="durations JSON file")
    ap.add_argument("--out", required=True, help="output scene_plan.json path")
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--scenes-out-dir", default=None,
                    help="also write per-scene plan files plan_scene_{i}.json here")
    args = ap.parse_args()

    with open(args.script, "r", encoding="utf-8") as f:
        script = json.load(f)
    durations = load_durations(args.durations)
    plan = build_plan(script, durations, fps=args.fps)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
    print(f"📋 scene_plan を '{args.out}' に保存しました（{len(plan['scenes'])}シーン、合計 {plan['total']:.2f}秒）。")

    if args.scenes_out_dir:
        os.makedirs(args.scenes_out_dir, exist_ok=True)
        for i, s in enumerate(plan["scenes"]):
            if s["render_engine"] != "polygon":
                continue
            p = os.path.join(args.scenes_out_dir, f"plan_scene_{i}.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(scene_plan_filename(plan, i), f, ensure_ascii=False, indent=2)
            print(f"   シーン {i+1}: {s['templates']} ({s['duration']:.2f}秒) -> {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
