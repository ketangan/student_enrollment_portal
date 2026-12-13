"""Dead-rule proof for page stylesheets (core/design_system/dead_css.py)."""
import json
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import CommandError, call_command

from core.design_system import audit, dead_css

ROOT = Path(settings.BASE_DIR)
TOKENS = {"live", "shared", "booking-admin", "card"}
PREFIXES = frozenset({"status-"})


def test_parse_matches_the_audit_on_every_real_stylesheet():
    for path in sorted((ROOT / "static").rglob("*.css")):
        text = path.read_text(encoding="utf-8")
        assert [p for r in dead_css.parse(text) for p in r.parts] == audit.css_selectors(text), path.name


def test_parse_skips_comments_at_rules_and_keyframe_steps():
    text = "/* .gone {} */ .a, .b { x: 1 }\n@media (x) { .c { y: 2 } }\n@keyframes k { from { o: 0 } }\n"
    rules = dead_css.parse(text)
    assert [r.parts for r in rules] == [[".a", ".b"], [".c"]]
    assert text[rules[0].start:rules[0].end] == ".a, .b { x: 1 }"


@pytest.mark.parametrize("selector,names", [
    (".a .b:hover", ["a", "b"]),
    (".a:not(.gone) #main", ["a", "main"]),
    (".a:is(.x, .y) > :where(.z)", ["a"]),
    ('a[href$=".pdf"]', []),
    (".a::before", ["a"]),
])
def test_required_names_ignore_function_arguments_and_attribute_values(selector, names):
    assert dead_css.required_names(selector) == names


@pytest.mark.parametrize("selector,dead", [
    (".live", False), (".gone", True), (".live .gone", True), (".live:not(.gone)", False),
    (".status-paid", False),  # built at runtime from "status-{{ state }}"
    ("table td", False),      # no class to check: never removed
])
def test_static_dead_needs_a_class_no_source_produces(selector, dead):
    assert dead_css.statically_dead(selector, TOKENS, PREFIXES) is dead


def test_corpus_finds_runtime_prefixes_and_skips_stylesheets_and_tests(tmp_path):
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "a.html").write_text('<p class="status-{{ s }} card">')
    (tmp_path / "static" / "js").mkdir(parents=True)
    (tmp_path / "static" / "js" / "a.js").write_text("el.className = `tone-${x}`; b = 'kind-' + y;")
    (tmp_path / "static" / "only.css").write_text(".css-only {}")
    (tmp_path / "core" / "tests").mkdir(parents=True)
    (tmp_path / "core" / "tests" / "t.py").write_text('"test-only"')
    tokens, prefixes = dead_css.corpus(tmp_path)
    assert "card" in tokens and "css-only" not in tokens and "test-only" not in tokens
    assert {"status-", "tone-", "kind-"} <= prefixes


def test_observed_reads_capture_folders_and_crawl_files(tmp_path):
    (tmp_path / "run" / "css-audit").mkdir(parents=True)
    (tmp_path / "run" / "css-audit" / "s.json").write_text(json.dumps({"matched": [".a"], "unknown": [".u"]}))
    (tmp_path / "crawl.json").write_text(json.dumps({"/page/": {"matched": [".b"]}, "/err/": {"status": 500}}))
    assert dead_css.observed([tmp_path / "run", tmp_path / "crawl.json"]) == ({".a", ".b"}, {".u"})


def test_remove_drops_dead_rules_prunes_dead_selectors_and_empty_blocks():
    text = (".live { a: 1 }\n"
            ".gone { b: 2 }\n"
            ".live, .gone-too { c: 3 }\n"
            "@media (max-width: 600px) {\n  .gone { d: 4 }\n}\n"
            ".unknown-but-unparsed { e: 5 }\n"
            ".gone-but-seen { f: 6 }\n")
    new, removed = dead_css.remove(text, TOKENS, PREFIXES, matched={".gone-but-seen"},
                                   unknown={".unknown-but-unparsed"})
    assert removed == [".gone", ".gone", ".gone-too"]
    assert new == (".live { a: 1 }\n"
                   ".live { c: 3 }\n"
                   ".unknown-but-unparsed { e: 5 }\n"
                   ".gone-but-seen { f: 6 }\n")


def test_remove_keeps_one_blank_separator_and_the_selector_list_layout():
    text = ("/* head */\n"
            ".live,\n.gone { a: 1 }\n"
            "\n"
            ".gone { b: 2 }\n"
            "\n"
            ".live, .gone-too { c: 3 }\n")
    new, removed = dead_css.remove(text, TOKENS, PREFIXES, set(), set())
    assert removed == [".gone", ".gone", ".gone-too"]
    assert new == "/* head */\n.live { a: 1 }\n\n.live { c: 3 }\n"


def test_remove_keeps_text_on_a_shared_line():
    new, removed = dead_css.remove(".live{a:1} .gone{b:2} .card{c:3}", TOKENS, PREFIXES, set(), set())
    assert removed == [".gone"] and new == ".live{a:1}  .card{c:3}"


def test_deadcss_command_reports_then_applies(tmp_path, monkeypatch, capsys):
    (tmp_path / "static" / "scheduling").mkdir(parents=True)
    sheet = tmp_path / "static" / "scheduling" / "page.css"
    sheet.write_text(".live { a: 1 }\n.gone { b: 2 }\n")
    (tmp_path / "static" / "pontora").mkdir()
    (tmp_path / "static" / "pontora" / "components.css").write_text(".pt-gone { x: 1 }\n")
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "p.html").write_text('<p class="live">')
    coverage = tmp_path / "cov.json"
    coverage.write_text(json.dumps({"matched": [".live"]}))
    monkeypatch.setattr(audit, "root", lambda: tmp_path)
    with pytest.raises(CommandError, match="needs --coverage"):
        call_command("design_system", "deadcss")
    (tmp_path / "empty.json").write_text("{}")
    with pytest.raises(CommandError, match="no matched selectors"):
        call_command("design_system", "deadcss", "--coverage", str(tmp_path / "empty.json"))
    call_command("design_system", "deadcss", "--coverage", str(coverage))
    assert "static/scheduling/page.css: 1 dead selectors" in capsys.readouterr().out
    assert ".gone" in sheet.read_text()  # report only
    call_command("design_system", "deadcss", "--coverage", str(coverage), "--apply")
    assert sheet.read_text() == ".live { a: 1 }\n"
    assert ".pt-gone" in (tmp_path / "static" / "pontora" / "components.css").read_text()


def test_deadcss_refuses_a_rewrite_that_changes_live_selectors(tmp_path, monkeypatch):
    (tmp_path / "static").mkdir()
    sheet = tmp_path / "static" / "page.css"
    sheet.write_text(".live { a: 1 }\n.gone { b: 2 }\n")
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "p.html").write_text('<p class="live">')
    coverage = tmp_path / "cov.json"
    coverage.write_text(json.dumps({"matched": [".live"]}))
    monkeypatch.setattr(audit, "root", lambda: tmp_path)
    monkeypatch.setattr(dead_css, "remove", lambda text, *args: ("", [".gone"]))
    with pytest.raises(CommandError, match="nothing written"):
        call_command("design_system", "deadcss", "--coverage", str(coverage), "--apply")
    assert sheet.read_text() == ".live { a: 1 }\n.gone { b: 2 }\n"
