"""Semantic HTML checks for tests that must survive restyling.

Assert on what an element does (tag, behaviour attributes, text), not on its exact markup:
attribute order, whitespace and styling classes are free to change. Pass ``classes`` only
when a class is itself the behaviour under test (a JS hook, a state such as ``is-active``).
"""
from django.test.html import Element, parse_html


def elements(node):
    """Every element under ``node`` (inclusive), depth first."""
    if isinstance(node, str):
        return
    yield node
    for child in node.children:
        yield from elements(child)


def text(node):
    """Element text with whitespace collapsed, as a reader sees it."""
    if isinstance(node, str):
        return node
    return " ".join(" ".join(text(child) for child in node.children).split())


def find(html, tag, *, text_is=None, classes=(), **attrs):
    """Elements of ``tag`` whose attributes include ``attrs`` and whose text equals ``text_is``.

    Attribute names use ``_`` for ``-`` (``data_calendar_close=True`` for a bare
    ``data-calendar-close``); ``True`` matches a present attribute of any value.
    ``classes`` must all be present; other classes are ignored.
    """
    if isinstance(html, bytes):
        html = html.decode()
    root = html if isinstance(html, Element) else parse_html(html)
    wanted = {name.replace("_", "-"): value for name, value in attrs.items()}
    found = []
    for node in elements(root):
        if node.name != tag:
            continue
        have = dict(node.attributes)
        if any(name not in have or (value is not True and have[name] != value)
               for name, value in wanted.items()):
            continue
        if not set(classes) <= set((have.get("class") or "").split()):
            continue
        if text_is is not None and text(node) != text_is:
            continue
        found.append(node)
    return found
