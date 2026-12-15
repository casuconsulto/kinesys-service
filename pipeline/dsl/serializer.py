"""Serializer: DSL AST -> canonical DSL text (bacchus-nauer gap 6).

The python side had a parser and a compiler (AST -> staging-plan
JSON) but no way back to text; the TypeScript playground had the
serializer (playground model -> text) and python had the gap. This
module closes it for the AST: ``serialize_ast(parse_source(text))``
is canonical DSL text that reparses to the same AST (modulo line
numbers) and compiles to identical staging-plan JSON. Serializing
the reparsed AST is a fixed point: canonical text serializes to
itself.

What it serializes is the AST, not the staging plan: plan JSON is
lossy in the other direction (defaults filled, layout/palette
materialized, section voice/background flattened into the plan), so
plan -> text would invent source the author never wrote. AST ->
text loses only what the AST itself does not carry:

  * comments (the lexer drops them) and blank lines;
  * statement order across categories -- a Body stores moves,
    directives, links, uses, groups, and sections in separate lists,
    so canonical order is meta, groups, uses, moves, directives,
    links, sections (order within each category is preserved, and
    the compiler's JSON is category-shaped the same way);
  * clause order inside a prim/create/build/background line
    (canonical: duration, easing, hold, stagger, offset, on);
  * written forms the AST normalizes: fractions other than the
    stretch fraction (1/2 -> 0.5; `stretch 1/2` keeps its exact
    Fraction), percentages for stagger/dim (35% -> 0.35), ms
    durations (350ms -> 0.35s), named colors (white -> #ffffff),
    system-treatment sugar (rgb-split -> use "@system/rgb-split"),
    target-first prim form, on-target blocks (the target rides each
    prim's `on` clause), the rotate alias, wordy `over`/`easing`
    clauses, and bare-vs-quoted names;
  * explicit-vs-default for fields the parser fills in (create
    duration/lifetime, output fps, strategy version are emitted
    explicitly; linear easing and zero hold are omitted).

Everything the compiler emits is preserved, including the odd
corners: `0.35s stretch` (a duration value with stretch mode), a
stretch fraction of exactly 1, arc clauses only when written, and
ease-in-cubic/snap (declared 2026-12-15, gap 5) in hyphen spelling.

A hand-built AST that cannot be written as DSL the parser accepts
(a prim with no value, a create offset with no anchor, arc clauses
on a non-arc build, a named link action) raises DSLError instead of
silently dropping the field.
"""

import re

from . import ast_nodes as ast
from .errors import DSLError

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")


def serialize_source(source, filename="<string>", namespaces=None):
    """Parse DSL text and return its canonical serialization."""
    from .parser import parse_source
    return serialize_ast(parse_source(source, filename, namespaces))


def serialize_ast(node):
    """Serialize a Strategy or Playbook AST node to canonical text."""
    if isinstance(node, ast.Strategy):
        lines = _strategy_lines(node)
    elif isinstance(node, ast.Playbook):
        lines = _playbook_lines(node)
    else:
        raise DSLError(f"cannot serialize {type(node).__name__}")
    return "\n".join(lines) + "\n"


# -- scalars -----------------------------------------------------------

def _num(value):
    """Shortest round-trip spelling: 1.0 -> '1', 0.35 -> '0.35'."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DSLError(f"cannot serialize number {value!r}")
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise DSLError(f"cannot serialize number {value!r}")
        if value.is_integer():
            return str(int(value))
        return repr(value)
    return str(value)


def _quote(text):
    if not isinstance(text, str):
        raise DSLError(f"cannot serialize string {text!r}")
    out = (text.replace("\\", "\\\\").replace('"', '\\"')
           .replace("\n", "\\n").replace("\t", "\\t")
           .replace("\r", "\\r"))
    return f'"{out}"'


def _name(text):
    """Bare identifier when safe, quoted otherwise."""
    if isinstance(text, str) and _IDENT.match(text):
        return text
    return _quote(text)


def _numval(nv):
    if not isinstance(nv, ast.NumVal):
        raise DSLError(f"cannot serialize value {nv!r}")
    unit = nv.unit
    if unit in (None, "ratio"):
        return _num(nv.value)
    return f"{_num(nv.value)}{unit}"


def _coord(pair):
    return f"({_numval(pair['x'])}, {_numval(pair['y'])})"


# -- targets and ranges --------------------------------------------------

def _target(t):
    if not isinstance(t, ast.Target):
        raise DSLError(f"cannot serialize target {t!r}")
    if t.kind in ("chars", "words"):
        if t.of is None:
            raise DSLError(f"{t.kind} target needs an 'of' unit")
        rng = f" {t.range[0]}..{t.range[1]}" if t.range else ""
        return f"{t.kind}{rng} of {_target(t.of)}"
    if t.kind == "word":
        out = "word"
        if t.index is not None:
            out += f"[{t.index}]"
        if t.line is not None:
            out += f" of line {t.line}"
        return out
    if t.kind == "line":
        return "line" + (f"[{t.index}]" if t.index is not None else "")
    if t.kind == "range":
        # range is ("lines", (a, b))
        a, b = t.range[1]
        return f"lines {a}..{b}"
    if t.kind in ("group", "spawned"):
        return f"{t.kind}[{_name(t.name)}]"
    if t.kind in ("phrase", "block", "element", "section"):
        return t.kind + (f"[{t.index}]" if t.index is not None else "")
    raise DSLError(f"cannot serialize target kind {t.kind!r}")


def _lyric_range(rng):
    if "lines" in rng:
        return f"lines {rng['lines'][0]}..{rng['lines'][1]}"
    if "words" in rng:
        return (f"line {rng['line']} words "
                f"{rng['words'][0]}..{rng['words'][1]}")
    return f"line {rng['line']}"


# -- prims ---------------------------------------------------------------

def _value_text(prim):
    value = prim.value
    if value is None:
        raise DSLError(f"prim {prim.attribute!r} has no value to serialize")
    if value.replacement is not None:
        r = value.replacement
        if r["find_kind"] == "regex":
            find = f"/{r['find']}/"
        else:
            find = _quote(r["find"])
        out = f"replace {find} with {_quote(r['replace'])}"
        if r.get("morph"):
            out += " morph chars"
        return out
    if value.swap is not None:
        if "asset" in value.swap:
            return f"swap to asset {_name(value.swap['asset'])}"
        return f"swap to {_quote(value.swap['to'])}"
    parts = []
    if value.pivot is not None:
        parts.append(f"pivot {_coord(value.pivot)}")
    if value.pair is not None:
        parts.append(f"pair {_quote(value.pair)}")
    if isinstance(value.from_val, dict):
        # per-axis position/scale: x a -> b, y c -> d (stored order)
        axes = []
        for axis, frm in value.from_val.items():
            axes.append(f"{axis} {_numval(frm)} -> "
                        f"{_numval(value.to_val[axis])}")
        parts.append(", ".join(axes))
    elif isinstance(value.from_val, ast.NumVal):
        parts.append(f"{_numval(value.from_val)} -> "
                     f"{_numval(value.to_val)}")
    elif isinstance(value.from_val, str):
        # color range, already normalized to hex by the parser
        parts.append(f"{value.from_val} -> {value.to_val}")
    else:
        raise DSLError(
            f"cannot serialize {prim.attribute} value {value.from_val!r}")
    return ", ".join(parts)


def _duration_clause(prim):
    if prim.duration_fraction is not None:
        frac = prim.duration_fraction
        return f"stretch {frac.numerator}/{frac.denominator}"
    if prim.duration_value is not None:
        # covers fixed, and the `0.35s stretch` corner (value+stretch)
        return f"{_num(prim.duration_value)}s {prim.duration_mode}"
    if prim.duration_mode == "stretch":
        return "stretch"
    raise DSLError("a fixed duration needs a value to serialize")


def _prim_text(prim):
    clauses = [_duration_clause(prim)]
    if prim.easing != "linear":
        clauses.append(f"ease {prim.easing.replace('_', '-')}")
    if prim.hold:
        clauses.append(f"hold {_num(prim.hold)}s")
    if prim.stagger is not None:
        clauses.append(f"stagger {_num(prim.stagger)}")
    if prim.offset is not None:
        clauses.append(f"offset {_coord(prim.offset)}")
    if prim.target is not None:
        clauses.append(f"on {_target(prim.target)}")
    head = f"{prim.attribute}: {_value_text(prim)}"
    if prim.name is not None:
        head = f"prim {_quote(prim.name)} = {head}"
    return ", ".join([head] + clauses)


# -- directives, links, uses ----------------------------------------------

def _create_lines(create, indent):
    if create.offset is not None and create.anchor is None:
        raise DSLError(
            f"create {create.name!r} has an offset but no anchor")
    parts = [f"create {_name(create.name)}"]
    if create.unit_kind != "text" or create.content != create.name:
        if create.content is None:
            raise DSLError(
                f"create {create.name!r} has no content to serialize")
        parts.append(f"as {create.unit_kind} {_quote(create.content)}")
    if create.anchor is not None:
        at = f"at {_target(create.anchor)}"
        if create.place is not None:
            at += f" {create.place}"
        if create.offset is not None:
            at += f" offset {_coord(create.offset)}"
        parts.append(at)
    if create.duration_value is None:
        raise DSLError(
            f"create {create.name!r} has no duration to serialize")
    parts.append(f"duration {_num(create.duration_value)}s "
                 f"{create.duration_mode}")
    if create.lifetime is None:
        raise DSLError(
            f"create {create.name!r} has no lifetime to serialize")
    parts.append(f"lifetime {_num(create.lifetime)}s")
    head = indent + ", ".join(parts)
    if not create.moves:
        return [head]
    lines = [head + " {"]
    lines += [indent + "  " + _prim_text(m) for m in create.moves]
    lines.append(indent + "}")
    return lines


def _build_lines(build, indent):
    if isinstance(build.target, dict):
        target = _lyric_range(build.target)
    else:
        target = _target(build.target)
    parts = [f"build {target} as {build.shape}"]
    arc = []
    if build.arc_radius is not None:
        arc.append(f"radius {_numval(build.arc_radius)}")
    if build.arc_sweep is not None:
        arc.append(f"sweep {_numval(build.arc_sweep)}")
    if build.arc_center is not None:
        arc.append(f"center {_coord(build.arc_center)}")
    if build.arc_orientation is not None:
        arc.append(f"orientation {build.arc_orientation}")
    if build.arc_flip:
        arc.append("flip")
    if arc and build.shape != "arc":
        raise DSLError(
            f"arc clauses on a {build.shape!r} build cannot serialize")
    parts += arc
    parts.append(f"persist {build.persist}")
    head = indent + ", ".join(parts)
    if not build.moves:
        return [head]
    lines = [head + " {"]
    lines += [indent + "  " + _prim_text(m) for m in build.moves]
    lines.append(indent + "}")
    return lines


def _directive_lines(directive, indent):
    if isinstance(directive, ast.Create):
        return _create_lines(directive, indent)
    if isinstance(directive, ast.Build):
        return _build_lines(directive, indent)
    raise DSLError(f"cannot serialize directive {type(directive).__name__}")


def _link_lines(link, indent):
    if link.trigger_name is not None:
        trigger = _quote(link.trigger_name)
    elif link.trigger_target is not None:
        trigger = _target(link.trigger_target)
    else:
        raise DSLError("link has no trigger to serialize")
    if link.condition is not None:
        cond = link.condition
        if "state" in cond:
            trigger += f" is {cond['state']}"
        else:
            unit = cond.get("unit") or ""
            trigger += (f".{cond['attribute']} {cond['operator']} "
                        f"{_num(cond['value'])}{unit}")
    elif link.event is not None:
        trigger += f" {link.event}"
    else:
        raise DSLError("link has no event or condition to serialize")
    head = f"{indent}when {trigger} then "
    action = link.action
    if isinstance(action, ast.Prim):
        if action.name is not None:
            raise DSLError("a named prim cannot be a link action")
        return [head + _prim_text(action)]
    if isinstance(action, ast.Create):
        lines = _create_lines(action, "")
        return [head + lines[0]] + [indent + line for line in lines[1:]]
    raise DSLError(f"cannot serialize link action {type(action).__name__}")


def _use_text(use):
    raw = (f"@{use.namespace}/{use.strategy}"
           if use.namespace is not None else use.strategy)
    out = f"use {_quote(raw)}"
    if use.version is not None:
        out += f" @ v{use.version}"
    if use.as_name is not None:
        out += f" as {_quote(use.as_name)}"
    if use.target is not None:
        out += f" on {_target(use.target)}"
    return out


def _group_text(group):
    ranges = ", ".join(_lyric_range(r) for r in group.ranges)
    return f"group {_name(group.name)} = {ranges}"


def _background_text(bg):
    name = bg.source if bg.kind == "animation" else bg.asset
    if name is None:
        raise DSLError(f"background {bg.kind!r} has no asset/source")
    parts = [f"background {bg.kind} {_quote(name)}"]
    if bg.seed is not None:
        parts.append(f"seed {bg.seed}")
    if bg.hold is not None:
        parts.append(f"hold {_num(bg.hold)}s")
    if bg.group is not None:
        parts.append(f"group {bg.group}")
    if bg.start is not None:
        parts.append(f"from {_num(bg.start)}s to {_num(bg.end)}s")
    if bg.dim is not None:
        parts.append(f"dim {_num(bg.dim)}")
    return ", ".join(parts)


# -- bodies ----------------------------------------------------------------

def _body_lines(indent, uses=(), moves=(), directives=(), links=()):
    lines = [indent + _use_text(u) for u in uses]
    lines += [indent + _prim_text(m) for m in moves]
    for d in directives:
        lines += _directive_lines(d, indent)
    for link in links:
        lines += _link_lines(link, indent)
    return lines


def _strategy_lines(node):
    lines = [f"strategy {_quote(node.name)} version {node.version} {{"]
    if node.layout is not None:
        name, params = node.layout
        rendered = [f"layout: {name}"]
        for key, val in params.items():
            rendered.append(key)
            rendered.append(_num(val) if isinstance(val, (int, float))
                            else _name(val))
        lines.append("  " + " ".join(rendered))
    if node.default_target is not None:
        lines.append(f"  target: {node.default_target}")
    if node.palette is not None:
        if "name" in node.palette:
            lines.append(f"  palette: {node.palette['name']}")
        else:
            lines.append("  palette: "
                         + ", ".join(node.palette["colors"]))
    lines += ["  " + _group_text(g) for g in node.groups]
    lines += _body_lines("  ", node.uses, node.moves,
                         node.directives, node.links)
    lines.append("}")
    return lines


def _section_lines(section):
    header = f"  section {_name(section.name)}"
    if section.range is not None:
        header += f", {_lyric_range(section.range)}"
    if section.time is not None:
        header += (f", from {_num(section.time[0])}s "
                   f"to {_num(section.time[1])}s")
    if section.range is None and section.time is None:
        raise DSLError(
            f"section {section.name!r} has no range or time")
    if section.voice is not None:
        header += f", voice {_name(section.voice)}"
    lines = [header + " {"]
    if section.background is not None:
        lines.append("    " + _background_text(section.background))
    if section.phrase_per_line:
        lines.append("    phrase per line")
    lines += _body_lines("    ", section.uses, section.moves,
                         section.directives, section.links)
    lines.append("  }")
    return lines


def _playbook_lines(node):
    lines = [f"playbook {_quote(node.name)} for song "
             f"{_quote(node.song)} {{"]
    if node.output:
        lines.append(f"  output {node.output['width']} x "
                     f"{node.output['height']}, "
                     f"{node.output['fps']} fps")
    if node.voices:
        lines.append("  voices {")
        for name, color in node.voices.items():
            lines.append(f"    {_name(name)}: {color}")
        lines.append("  }")
    lines += ["  " + _group_text(g) for g in node.groups]
    lines += _body_lines("  ", node.uses, node.moves,
                         node.directives, node.links)
    for section in node.sections:
        lines += _section_lines(section)
    lines.append("}")
    return lines
