"""Serializer round-trip tests (bacchus-nauer gap 6).

The contract: serialize_ast(parse_source(text)) reparses to the same
AST (modulo line numbers, which canonical text renumbers), compiles
to identical staging-plan JSON, and is a fixed point (serializing
the reparsed AST yields the same text byte for byte). The corpus is
every example + system strategy; the kitchen-sink sources cover the
constructs the corpus does not.

Run from ~/workspace/suno/lyric-video:
    python -m unittest dsl.tests.test_serializer -v
"""
import copy
import dataclasses
import glob
import os
import unittest

from dsl import (DSLError, compile_ast, parse_source, serialize_ast,
                 serialize_source)
from dsl import ast_nodes as ast

HERE = os.path.dirname(os.path.abspath(__file__))
DSL_ROOT = os.path.dirname(HERE)

_LINE_FIELDS = {"line", "voice_line", "voice_col"}


def _strip_lines(node):
    """Deep-copy an AST with source line numbers zeroed."""
    node = copy.deepcopy(node)

    def walk(obj):
        if dataclasses.is_dataclass(obj):
            for f in dataclasses.fields(obj):
                if f.name in _LINE_FIELDS:
                    setattr(obj, f.name, 0)
                else:
                    walk(getattr(obj, f.name))
        elif isinstance(obj, dict):
            for v in obj.values():
                walk(v)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                walk(v)

    walk(node)
    return node


class RoundTripMixin:
    def assertRoundTrip(self, source, filename="t.strat"):
        node = parse_source(source, filename=filename)
        text = serialize_ast(node)
        reparsed = parse_source(text, filename=filename)
        self.assertEqual(_strip_lines(reparsed), _strip_lines(node),
                         f"ast drift via:\n{text}")
        self.assertEqual(compile_ast(reparsed), compile_ast(node),
                         f"compiled drift via:\n{text}")
        self.assertEqual(serialize_ast(reparsed), text,
                         "canonical text is not a fixed point")
        return text


class TestCorpusRoundTrip(RoundTripMixin, unittest.TestCase):
    def test_examples_and_system_strategies(self):
        paths = sorted(glob.glob(os.path.join(DSL_ROOT, "examples", "*"))
                       + glob.glob(os.path.join(DSL_ROOT, "system", "*")))
        self.assertGreaterEqual(len(paths), 13)
        for path in paths:
            with self.subTest(path=os.path.basename(path)):
                with open(path, encoding="utf-8") as fh:
                    self.assertRoundTrip(fh.read(),
                                         filename=os.path.basename(path))


STRATEGY_SINK = '''\
strategy "sink" version 3 {
  layout: structure columns 3 mode wide
  target: phrase
  palette: #00ff66, gold
  group hook = lines 23..30, line 9 words 2..5
  use "@system/line fade" @ v2 as "fade-1" on line[9].word[3]
  prim "drop" = rotation: pivot (50%, -120%), -38deg -> 0deg, 0.35s fixed, ease snap
  position: (0px, 180px) -> (120px, 0px), 0.3s fixed, ease ease-in-cubic, hold 0.2s, stagger 35%, offset (10px, -5%)
  scale: x 1.4 -> 1.0, y 0.8 -> 1.0, stretch 1/2
  opacity: 0 -> 1, stretch 1
  blur: 8px -> 0px, 350ms fixed
  tracking: 0px -> 26px, 0.35s stretch, on chars 1..3 of word[2]
  kerning: pair "av", 0px -> -2px, stretch, on words of line[4]
  skew chars of word[2], -12deg -> 0deg, 0.3s fixed
  color: white -> #00ff66, stretch, on spawned[dust]
  content: replace /a+/ with "b" morph chars, stretch
  content: replace "old" with "new", stretch, on block[2]
  content: swap to "text", stretch, on section
  content: swap to asset pony, stretch, on element
  opacity: 0 -> 1, stretch, on lines 5..9
  opacity: 0 -> 1, stretch, on group[hook]
  on word[3] {
    scale: 1.0 -> 1.1, 0.2s fixed
  }
  create dust as svg "<circle/>", at word corner offset (4px, 5%), duration 0.3s stretch, lifetime 0.6s {
    scale: 0.4 -> 1.6, 0.6s fixed, ease-out-cubic
  }
  create label as text "hello", at phrase center, duration 0.4s, lifetime 1s
  build lines 5..22 as arc, radius 300px, sweep 120deg, center (512px, 400px), orientation upright, flip, persist phrase {
    opacity: 0 -> 1, stretch
  }
  build group[hook] as grid, persist song
  when "drop" lands then create ring at word center, lifetime 0.8s {
    opacity: 1 -> 0, 0.8s fixed
  }
  when word[3].opacity >= 50% then rotate: -10deg -> 0deg, 0.2s fixed
  when "fade-1" ends then scale: 1.0 -> 1.2, 0.2s fixed
  when word[1] is hidden then opacity: 0 -> 1, stretch
}
'''

PLAYBOOK_SINK = '''\
playbook "sink book" for song "job:abc" {
  output 1920 x 1080, 30 fps
  voices {
    dj: #00ff66
    oz: pink
  }
  group hook = lines 23..30
  use "@handle/kitchen sink"
  opacity: 0 -> 1, stretch, ease snap
  section intro, lines 1..4, voice dj {
    background animation "plasma", dim 35%
    phrase per line
    use "line fade"
    scale: 1.4 -> 1.0, 0.35s fixed, ease ease-in-cubic
  }
  section bridge, lines 5..8, from 0:24 to 0:40, voice oz {
    background sample "clip.mp4", seed 7, hold 0.5s, group 3, dim 0.3
    rgb-split on word[3]
  }
  section outro, from 1:24.5 to 1:40 {
    background clip "clip.mp4", from 1:12.5 to 1:18, dim 0.2
    build lines 39..44 as square, persist section {
      scale: 0.5 -> 1.0, 0.25s fixed, ease-out-back
    }
  }
  section tail, line 45 {
    background footage "clip.mp4"
  }
}
'''


class TestKitchenSink(RoundTripMixin, unittest.TestCase):
    def test_strategy_sink(self):
        self.assertRoundTrip(STRATEGY_SINK)

    def test_playbook_sink(self):
        self.assertRoundTrip(PLAYBOOK_SINK, filename="t.play")

    def test_palette_by_name_and_layout_params(self):
        self.assertRoundTrip(
            'strategy "p" {\n'
            '  layout: pun\n'
            '  palette: neon\n'
            '  opacity: 0 -> 1, stretch\n'
            '}\n')

    def test_easing_spellings_serialize_declared(self):
        # gap 5 + 6 together: the two new easings serialize in the
        # declared hyphen spelling and reparse to themselves
        text = self.assertRoundTrip(
            'strategy "e" {\n'
            '  scale: 1.4 -> 1.0, 0.35s fixed, ease_in_cubic\n'
            '  opacity: 0 -> 1, 0.3s fixed, snap\n'
            '}\n')
        self.assertIn("ease ease-in-cubic", text)
        self.assertIn("ease snap", text)

    def test_serialize_source_convenience(self):
        text = serialize_source(STRATEGY_SINK)
        self.assertTrue(text.startswith('strategy "sink" version 3 {'))

    def test_canonical_order_categories(self):
        # statement order across categories is not in the AST; the
        # canonical order is uses, moves, directives, links
        text = self.assertRoundTrip(
            'strategy "o" {\n'
            '  when word[1] lands then scale: 1.0 -> 1.1, 0.2s fixed\n'
            '  opacity: 0 -> 1, stretch\n'
            '  rgb-split\n'
            '}\n')
        self.assertLess(text.index('use "@system/rgb-split"'),
                        text.index("opacity:"))
        self.assertLess(text.index("opacity:"), text.index("when "))


class TestSerializerErrors(unittest.TestCase):
    def test_unknown_node(self):
        with self.assertRaises(DSLError):
            serialize_ast(object())

    def test_prim_without_value(self):
        node = ast.Strategy(name="x", moves=[ast.Prim(attribute="scale")])
        with self.assertRaises(DSLError):
            serialize_ast(node)

    def test_create_offset_without_anchor(self):
        node = ast.Strategy(name="x", directives=[ast.Create(
            name="dust",
            offset={"x": ast.NumVal(1, "px"), "y": ast.NumVal(2, "px")},
            duration_value=0.3, lifetime=1.0)])
        with self.assertRaises(DSLError):
            serialize_ast(node)

    def test_arc_clauses_on_non_arc_build(self):
        node = ast.Strategy(name="x", directives=[ast.Build(
            target={"lines": [1, 4]}, shape="square",
            arc_radius=ast.NumVal(300, "px"))])
        with self.assertRaises(DSLError):
            serialize_ast(node)


if __name__ == "__main__":
    unittest.main()
