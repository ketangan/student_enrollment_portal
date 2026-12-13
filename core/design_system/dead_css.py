"""Find and remove provably dead rules in page stylesheets (docs/design-system.md, "Dead CSS").

A selector is dead only when both hold:

1. Static: it needs a class or id that no product source (templates, JavaScript including
   third-party bundles, Python, school YAML) can produce. Names built at runtime count as
   present through their literal prefix (``status-{{ state }}``, `` `x-${y}` ``, ``"x-" + y``).
2. Observed: it matched nothing in a coverage run (``PONTORA_CSS_AUDIT=1`` fixture captures,
   or any JSON holding "matched" selector lists), and the browser could parse it.

A rule whose selectors are all dead is removed; a rule with some live selectors keeps those.
At-rule blocks left empty are removed. Comments stay: review them by hand.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path

COMMENT = re.compile(r"/\*.*?\*/", re.S)
KEYFRAMES = re.compile(r"@(-\w+-)?keyframes\b")
NAME = re.compile(r"[A-Za-z_][\w-]*")
# A literal prefix directly followed by a runtime value: {{ / {% (Django), ${ (JS), ' + / " +, f"..{
DYNAMIC = re.compile(r"""([A-Za-z_][\w-]*[-_])(?:\{\{|\{%|\$\{|['"]\s*\+|\{[A-Za-z_])""")
CORPUS_ROOTS = ("templates", "static", "core", "scheduling", "config", "configs", "testing")
CORPUS_SUFFIXES = {".html", ".txt", ".js", ".cjs", ".mjs", ".py", ".yaml", ".yml", ".json", ".svg"}


@dataclass
class Rule:
    start: int        # offset of the selector text
    end: int          # offset just past the closing brace
    head_end: int     # offset of the opening brace
    parts: list       # top-level selectors, whitespace collapsed (as audit.css_selectors gives them)


def _blank(text):
    """Comments replaced by spaces, so offsets still point into the original text."""
    return COMMENT.sub(lambda m: " " * len(m.group()), text)


def split_selectors(head):
    depth, part, parts = 0, [], []
    for c in head + ",":
        depth += (c in "([") - (c in ")]")
        if c == "," and depth == 0:
            parts.append(" ".join("".join(part).split()))
            part = []
        else:
            part.append(c)
    return [p for p in parts if p]


def parse(text):
    """Style rules in source order; at-rule preludes and keyframe steps are not style rules."""
    clean, rules, stack, head_start = _blank(text), [], [], 0
    for i, ch in enumerate(clean):
        if ch == "{":
            head = clean[head_start:i].strip()
            if head.startswith("@"):
                stack.append(("keyframes" if KEYFRAMES.match(head) else "at", None))
            elif stack and stack[-1][0] == "keyframes":
                stack.append(("step", None))
            else:
                start = head_start + len(clean[head_start:i]) - len(clean[head_start:i].lstrip())
                stack.append(("style", Rule(start, -1, i, split_selectors(head))))
            head_start = i + 1
        elif ch == "}":
            if stack:
                kind, rule = stack.pop()
                if rule:
                    rule.end = i + 1
                    rules.append(rule)
            head_start = i + 1
        elif ch == ";":
            head_start = i + 1
    return sorted(rules, key=lambda r: r.start)


def required_names(selector):
    """Classes and ids a selector needs. Function arguments (:not, :is, :has, ...) and attribute
    values are skipped: they need not be present, and [href$=".pdf"] is not a class."""
    text = re.sub(r"""(["']).*?\1""", "", selector)
    text = re.sub(r"\[[^\]]*\]", "", text)
    while True:
        stripped = re.sub(r"\([^()]*\)", "", text)
        if stripped == text:
            break
        text = stripped
    return re.findall(r"[.#](-?[A-Za-z_][\w-]*)", text)


def corpus(root):
    """Every name-like token in product source, and the literal prefixes of runtime names.
    Stylesheets are left out on purpose: a class defined in CSS is not a use of it."""
    tokens, prefixes = set(), set()
    for folder in CORPUS_ROOTS:
        for path in (root / folder).rglob("*"):
            rel = path.relative_to(root).as_posix()
            if not path.is_file() or path.suffix not in CORPUS_SUFFIXES or "/tests/" in f"/{rel}/":
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            tokens.update(NAME.findall(text))
            prefixes.update(m for m in DYNAMIC.findall(text) if len(m) >= 3)
    return tokens, frozenset(prefixes)


def statically_dead(selector, tokens, prefixes):
    return any(name not in tokens and not name.startswith(tuple(prefixes))
               for name in required_names(selector))


def observed(paths):
    """(matched, unknown) selector sets from coverage JSON files or folders of them."""
    matched, unknown = set(), set()

    def collect(node):
        if isinstance(node, dict):
            matched.update(node.get("matched") or [])
            unknown.update(node.get("unknown") or [])
            for value in node.values():
                if isinstance(value, dict):
                    collect(value)

    for path in paths:
        files = sorted(Path(path).rglob("*.json")) if Path(path).is_dir() else [Path(path)]
        for file in files:
            collect(json.loads(file.read_text(encoding="utf-8")))
    return matched, unknown


def dead_parts(rule, tokens, prefixes, matched, unknown):
    return [part for part in rule.parts
            if part not in matched and part not in unknown and statically_dead(part, tokens, prefixes)]


def _drop_line(text, start, end):
    """Remove text[start:end] and, when nothing else is left on those lines, the lines too."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    line_end = len(text) if line_end == -1 else line_end
    if not text[line_start:start].strip() and not text[end:line_end].strip():
        after = min(line_end + 1, len(text))
        # A rule set off by blank lines on both sides leaves one separator, not two.
        if text[max(line_start - 2, 0):line_start] == "\n\n" and text[after:after + 1] == "\n":
            after += 1
        return text[:line_start] + text[after:]
    return text[:start] + text[end:]


def _drop_empty_blocks(text):
    """At-rule blocks (@media, @supports) whose body is only whitespace."""
    empty = re.compile(r"[ \t]*@(media|supports|container|layer)\b[^{};]*\{\s*\}[ \t]*\n?")
    while True:
        changed = empty.sub("", text)
        if changed == text:
            return text
        text = changed


def remove(text, tokens, prefixes, matched, unknown):
    """(new text, removed selectors). Works from the end so earlier offsets stay valid."""
    removed = []
    for rule in reversed(parse(text)):
        dead = dead_parts(rule, tokens, prefixes, matched, unknown)
        if not dead:
            continue
        removed += dead
        live = [part for part in rule.parts if part not in dead]
        if live:
            separator = ",\n" if "\n" in text[rule.start:rule.head_end] else ", "
            text = text[:rule.start] + separator.join(live) + " " + text[rule.head_end:]
        else:
            text = _drop_line(text, rule.start, rule.end)
    return _drop_empty_blocks(text), sorted(removed)
