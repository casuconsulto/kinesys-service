"""Easings drift pin (bacchus-nauer section 12.1).

Truth, established from the renderer: pipeline/kinetic.py implements
the easing functions, Tween asserts membership, and
render_plan._check_easing raises on anything else -- so an unknown
name reaching render is a hard error, never a fallback. The DSL spec
says the same ("easings (same names as kinetic.py)"). The agreed set
was the renderer's five until 2026-12-15, when ease-in-cubic and snap
(the playground's easeIn/snap, whose serializer spellings both parsers
rejected) were declared end to end -- declaration, both parsers,
renderer -- closing bacchus-nauer gap 5. The agreed set is now seven,
and every hand list
on the python/service side must equal it bacchus-nauer slice 1
single-sources the list in pipeline/declaration.json; parser and
server derive from the generated tables
(pipeline/_bacchus_tables.py), the builder prompt is the generated
pipeline/llm-prompt.txt (bacchus-nauer spec §4.11 — the easings
list inside it is a vocabulary expansion), and this test pins the
derivations plus the two remaining hand copies (kinetic.py
functions, the dsl spec prose).

Run from ~/workspace/kinesys-service/pipeline:
    python -m unittest test_easings -v
"""
import os
import re
import unittest

import kinetic
import render_plan as rp
from dsl.parser import EASINGS as PARSER_EASINGS

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

AGREED = {"linear", "ease_out_quad", "ease_out_cubic",
          "ease_in_out_cubic", "ease_out_back",
          "ease_in_cubic", "snap"}
# still undeclared: names neither parser nor renderer knows
UNDECLARED = {"ease_in_quad", "ease_in_out_quad", "ease_in_back"}


def _server_easings():
    # server.py needs fastapi to import; it derives EASINGS from the
    # generated tables, so pin the derivation in source and evaluate
    # the same expression against the tables
    with open(os.path.join(ROOT, "server.py"), encoding="utf-8") as fh:
        text = fh.read()
    if 'EASINGS = [name.replace("-", "_") for name in ' \
            '_tables.ENUMS["easings"]]' not in text:
        raise AssertionError("server.py no longer derives EASINGS "
                             "from _bacchus_tables")
    import _bacchus_tables as tables
    return {name.replace("-", "_") for name in tables.ENUMS["easings"]}


def _builder_prompt_easings():
    # the builder serves the generated prompt; pin the wiring in
    # builder.py, then read the easings list out of the generated
    # text itself (the "easings:" name-list line)
    with open(os.path.join(HERE, "builder.py"), encoding="utf-8") as fh:
        text = fh.read()
    if "_generated_prompt_text" not in text or "llm-prompt.txt" not in text:
        raise AssertionError("builder.py no longer serves the "
                             "generated llm-prompt.txt")
    with open(os.path.join(HERE, "llm-prompt.txt"), encoding="utf-8") as fh:
        prompt = fh.read()
    m = re.search(r"^easings: (.+)$", prompt, re.MULTILINE)
    if not m:
        raise AssertionError("no easings list in generated llm-prompt.txt")
    return {name.strip().replace("-", "_")
            for name in m.group(1).split(",")}


def _spec_easings():
    path = os.path.join(HERE, "dsl", "dsl-spec-2026-12-04.md")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(r"easings \(same names as `kinetic\.py`[^)]*\):\n"
                  r"(.+?)\n\n", text, re.DOTALL)
    if not m:
        raise AssertionError("no easings list in the dsl spec")
    return {name.replace("-", "_")
            for name in re.findall(r"`([^`]+)`", m.group(1))}


class TestEasingsAgree(unittest.TestCase):
    def test_renderer_implements_exactly_the_agreed_seven(self):
        self.assertEqual(set(kinetic.EASINGS), AGREED)
        for name, fn in kinetic.EASINGS.items():
            self.assertAlmostEqual(fn(0.0), 0.0, msg=name)
            self.assertAlmostEqual(fn(1.0), 1.0, msg=name)

    def test_every_hand_list_equals_the_agreed_seven(self):
        self.assertEqual(set(PARSER_EASINGS), AGREED, "dsl parser")
        self.assertEqual(_server_easings(), AGREED, "server /prims")
        self.assertEqual(_builder_prompt_easings(), AGREED,
                         "builder prompt")
        self.assertEqual(_spec_easings(), AGREED, "dsl spec")

    def test_unimplemented_easing_is_a_render_error(self):
        for name in sorted(UNDECLARED):
            with self.assertRaises(rp.RenderPlanError, msg=name):
                rp._check_easing({"easing": name})
            with self.assertRaises(AssertionError, msg=name):
                kinetic.Tween("opacity", 0.0, 1.0, 0.0, 1.0,
                              easing=name)
        for name in sorted(AGREED):
            self.assertEqual(rp._check_easing({"easing": name}), name)


class TestNewEasingsParity(unittest.TestCase):
    # gap 5: ease_in_cubic/snap must match the playground formulas
    # exactly (prims.ts ease(): easeIn t^3, snap 1-(1-t)^6), pinned
    # as literal values so a formula edit on either side fails here
    # or in the ts probe, never silently.
    SAMPLES = {
        "ease_in_cubic": {0.25: 0.015625, 0.5: 0.125, 0.75: 0.421875},
        "snap": {0.25: 0.822021484375, 0.5: 0.984375,
                 0.75: 0.999755859375},
    }

    def test_numeric_parity_with_playground(self):
        for name, samples in self.SAMPLES.items():
            for t, want in samples.items():
                self.assertAlmostEqual(kinetic.EASINGS[name](t), want,
                                       places=12, msg=f"{name}({t})")

    def test_new_easings_parse_and_render(self):
        from dsl import compile_source
        for written, internal in (("ease-in-cubic", "ease_in_cubic"),
                                  ("ease_in_cubic", "ease_in_cubic"),
                                  ("snap", "snap")):
            for clause in (written, f"ease {written}"):
                plan = compile_source(
                    'strategy "t" {\n'
                    f'  scale: 1.4 -> 1.0, 0.35s fixed, {clause}\n'
                    '}\n', filename="t.strat")
                self.assertEqual(plan["moves"][0]["easing"], internal)
            tween = kinetic.Tween("opacity", 0.0, 1.0, 0.0, 1.0,
                                  easing=internal)
            self.assertAlmostEqual(tween.value_at(0.5),
                                   self.SAMPLES[internal][0.5],
                                   places=12)


if __name__ == "__main__":
    unittest.main()
