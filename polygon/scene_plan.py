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

# Templates implemented in polygon/lib/types/ (phase 1).
KNOWN_TEMPLATES = {"doors", "people_row", "line_board", "number_pill"}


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
        engine = scene.get("render_engine", "moviepy") or "moviepy"
        template = scene.get("polygon_template", "") or ""
        templates = []
        if engine == "polygon" and template:
            # A scene may combine templates, e.g. people_row + number_pill.
            # polygon_template may be a single name or a list of names.
            if isinstance(template, str):
                templates = [t.strip() for t in template.split("+") if t.strip()]
            else:
                templates = list(template)
            unknown = [t for t in templates if t not in KNOWN_TEMPLATES]
            if unknown:
                print(f"⚠️ シーン {i+1}: 未知のテンプレート {unknown} を指定。MoviePyにフォールバックします。")
                engine = "moviepy"
                templates = []
        if engine == "polygon" and scene_has_living_creature(
            {**scene, "theme": script.get("theme", "")}
        ):
            print(f"⚠️ シーン {i+1}: 生き物キーワードを含むため MoviePy にフォールバックします。")
            engine = "moviepy"
            templates = []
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
