"""Tests for polygon/scene_plan.py resolve_scene() creature rules.

Covers:
  (a) each creature keyword maps to its creature template,
  (b) a creature with no template (elephant / lion) falls back to moviepy,
  (c) an explicitly specified creature template is used,
  (d) generic creature keywords only fall back to moviepy.

Run: python test_scene_plan.py        (from polygon/)
  or: python -m pytest test_scene_plan.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scene_plan import resolve_scene  # noqa: E402


def scene(narration, subtitle="", template=""):
    s = {"narration": narration, "subtitle_text": subtitle}
    if template:
        s["polygon_template"] = template
    return s


class TestCreatureAutoSelection(unittest.TestCase):
    # (a) each creature keyword -> its template
    CREATURE_CASES = [
        ("猫は夜行性です。猫の目は暗闇でもよく見えます。", "cat"),
        ("ねこが箱に入るのはなぜでしょう。", "cat"),
        ("A cat sleeps for most of the day.", "cat"),
        ("犬は人になつく動物です。犬の嗅覚はすごい。", "dog"),
        ("いぬのしっぽは気持ちを表します。", "dog"),
        ("A dog wags its tail when it is happy.", "dog"),
        ("イルカは眠りながら泳ぎます。", "dolphin"),
        ("A dolphin sleeps with half its brain awake.", "dolphin"),
        ("鳥は飛びながら眠ることができます。", "bird"),
        ("とりが空を飛ぶ姿を見てみましょう。", "bird"),
        ("A bird can sleep while flying.", "bird"),
        ("魚は眠りながら泳ぎ続けます。", "fish"),
        ("さかなが川をさかのぼります。", "fish"),
        ("A fish keeps swimming even while asleep.", "fish"),
        ("うさぎの耳は体温を逃がします。", "rabbit"),
        ("ウサギはぴょんぴょん跳ねます。", "rabbit"),
        ("兎の耳は長いです。", "rabbit"),
        ("A rabbit twitches its long ears.", "rabbit"),
        ("A bunny hops across the field.", "rabbit"),
        ("ペンギンは南極で暮らしています。", "penguin"),
        ("A penguin waddles on the ice.", "penguin"),
    ]

    def test_creature_keywords(self):
        for narration, expected in self.CREATURE_CASES:
            with self.subTest(narration=narration):
                engine, templates = resolve_scene(
                    scene(narration), theme="生物", field="生物", quiet=True)
                self.assertEqual(engine, "polygon")
                self.assertEqual(templates, [expected])

    def test_creature_beats_other_rules(self):
        # A cat scene mentioning "％" must still pick cat, not counter.
        engine, templates = resolve_scene(
            scene("猫の睡眠時間は1日の70％にもなります。"),
            theme="生物", field="生物", quiet=True)
        self.assertEqual((engine, templates), ("polygon", ["cat"]))

    # (b) a creature with no template -> moviepy
    def test_unmapped_creature_falls_back(self):
        for narration in [
            "ゾウは陸上で最大の動物です。",
            "ライオンは群れで狩りをします。",
            "キリンの首はとても長いです。",
            "An elephant never forgets, they say.",
        ]:
            with self.subTest(narration=narration):
                engine, templates = resolve_scene(
                    scene(narration), theme="生物", field="生物", quiet=True)
                self.assertEqual(engine, "moviepy")
                self.assertEqual(templates, [])

    # (c) an explicitly specified creature template is used
    def test_explicit_creature_template(self):
        engine, templates = resolve_scene(
            scene("猫の話です。", template="cat"),
            theme="生物", field="生物", quiet=True)
        self.assertEqual((engine, templates), ("polygon", ["cat"]))
        # explicit template wins even for a scene whose keywords point elsewhere
        engine, templates = resolve_scene(
            scene("ペンギンの話です。", template="penguin"),
            theme="生物", field="生物", quiet=True)
        self.assertEqual((engine, templates), ("polygon", ["penguin"]))
        # explicit unknown template still falls back to moviepy
        engine, templates = resolve_scene(
            scene("猫の話です。", template="unicorn"),
            theme="生物", field="生物", quiet=True)
        self.assertEqual(engine, "moviepy")
        self.assertEqual(templates, [])

    # (d) generic creature keywords only -> moviepy
    def test_generic_creature_keywords_fall_back(self):
        for narration in [
            "動物たちはそれぞれの生き方を進化させてきました。",
            "生き物の不思議について考えてみましょう。",
            "生物の進化の歴史は長いです。",
        ]:
            with self.subTest(narration=narration):
                engine, templates = resolve_scene(
                    scene(narration), theme="生物", field="生物", quiet=True)
                self.assertEqual(engine, "moviepy")
                self.assertEqual(templates, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
