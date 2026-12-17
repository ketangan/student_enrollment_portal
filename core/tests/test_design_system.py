import json
import logging
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from django import forms
from django.conf import settings
from django.core.management import CommandError, call_command
from django.template import Context, Template, TemplateSyntaxError
from django.template.loader import render_to_string

from core.design_system import audit, baseline_guard, brand, tokens
from core.design_system.forms import PontoraFormRenderer
from core.templatetags import pontora

ROOT = Path(settings.BASE_DIR)
SCHOOL_CONFIGS = sorted((ROOT / "configs" / "schools").glob("*.yaml"))
PLUSHIE = SimpleNamespace(slug="plushumi-demo")


# ── Tokens ─────────────────────────────────────────────────────────────

def test_generated_tokens_css_matches_tokens_json():
    assert tokens.css_path().read_text() == tokens.render_css()


def test_every_colour_token_is_hex_or_a_known_alias():
    names = {t["name"] for t in tokens.load()["color"]["tokens"]}
    for token in tokens.load()["color"]["tokens"]:
        value = token["value"]
        alias = tokens.ALIAS.match(value)
        assert (alias and alias.group(1) in names) or re.fullmatch(r"#[0-9a-f]{6}([0-9a-f]{2})?", value), token


def test_aliases_become_css_variables():
    css = tokens.render_css()
    assert "--pt-brand: var(--pt-accent);" in css
    assert "--pt-font-text: var(--pt-font-ui);" in css
    assert tokens.color("brand") == tokens.color("accent") == "#2563eb"


# Pairs from the design system's accessibility rules; exceptions are recorded decisions.
CONTRAST = [("ink", "surface", 4.5), ("ink", "canvas", 4.5), ("ink-secondary", "surface", 4.5),
            ("ink-secondary", "canvas", 4.5), ("ink-muted", "surface", 4.5), ("on-accent", "accent", 4.5),
            ("link", "surface", 4.5), ("on-brand", "brand", 4.5), ("focus", "surface", 3),
            ("success", "success-soft", 4.5), ("warning", "warning-soft", 4.5), ("danger", "danger-soft", 4.5),
            ("on-danger", "danger", 4.5), ("info", "info-soft", 4.5), ("ink", "accent-soft", 4.5),
            ("event-session-ink", "event-session", 4.5), ("event-party-ink", "event-party", 4.5),
            ("event-camp-ink", "event-camp", 4.5), ("on-event-full", "event-full", 4.5)]
ACCEPTED = {("border-control", "surface"): "Decision 2026-12-08: keep control borders as designed",
            ("ink-muted", "canvas"): "Rule: text directly on canvas uses ink-secondary"}


@pytest.mark.parametrize("foreground,background,minimum", CONTRAST)
def test_base_theme_contrast(foreground, background, minimum):
    assert tokens.contrast(tokens.color(foreground), tokens.color(background)) >= minimum


def test_accepted_contrast_exceptions_are_still_real():
    for foreground, background in ACCEPTED:
        assert tokens.contrast(tokens.color(foreground), tokens.color(background)) < 4.5


# ── School brand values ────────────────────────────────────────────────

def test_plushie_brand_comes_from_its_configuration():
    css = brand.for_school(PLUSHIE).css()
    assert ":root{--pt-brand:#ff8a92;" in css and "--pt-focus:#b63858" in css
    assert "--pt-font-text:Jakarta, Arial, sans-serif" in css
    assert css.count("@font-face") == 2 and "/static/demo/plushumi/assets/bold.ttf" in css


def test_schools_without_brand_tokens_get_nothing():
    assert brand.for_school(SimpleNamespace(slug="south-bay-music")).css() == ""
    assert brand.for_school(SimpleNamespace(slug="no-such-school")).css() == ""
    assert brand.for_school(None).css() == ""
    assert brand.for_school(SimpleNamespace()).css() == ""


@pytest.mark.parametrize("tokens_value,error", [
    ({"brand": "red"}, "branding.tokens.brand must be a #rrggbb colour"),
    ({"brand": "#ff8a92;}body{display:none"}, "branding.tokens.brand must be a #rrggbb colour"),
    ({"brand": 123}, "branding.tokens.brand must be a #rrggbb colour"),
    ({"border": "#ffffff"}, "branding.tokens.border is not a brand token"),
    ({"font_family": "x}</style><script>"}, "branding.tokens.font_family is not a plain font stack"),
    ({"font_family": ["Lato"]}, "branding.tokens.font_family is not a plain font stack"),
])
def test_invalid_tokens_are_dropped(tokens_value, error):
    parsed = brand.parse({"tokens": tokens_value})
    assert parsed.variables == () and parsed.errors == (error,)


@pytest.mark.parametrize("font,error", [
    ({"family": "Bad;Name", "src": "x.ttf"}, "branding.fonts[0].family is invalid"),
    ({"family": "Lato", "src": "../secret.ttf"}, "branding.fonts[0].src must be a static font path"),
    ({"family": "Lato", "src": "/static/x.ttf"}, "branding.fonts[0].src must be a static font path"),
    ({"family": "Lato", "src": "fonts/x.svg"}, "branding.fonts[0].src must be a static font path"),
    ({"family": "Lato", "src": "fonts/x.ttf", "weight": 450}, "branding.fonts[0].weight must be 100-900 in steps of 100"),
    ("not a mapping", "branding.fonts[0].family is invalid"),
])
def test_invalid_fonts_are_dropped(font, error):
    assert brand.parse({"fonts": [font]}) == brand.Brand(errors=(error,))


def test_malformed_sections_are_reported():
    assert brand.parse({"tokens": ["brand"], "fonts": {"a": 1}}).errors == (
        "branding.tokens must be a mapping", "branding.fonts must be a list")
    assert brand.parse(None) == brand.Brand()


def test_uncollected_font_is_dropped_instead_of_breaking_the_page(monkeypatch):
    def missing(path):
        raise ValueError(path)
    monkeypatch.setattr(brand, "static", missing)
    parsed = brand.parse({"fonts": [{"family": "Lato", "src": "fonts/lato.woff2"}]})
    assert parsed.fonts == () and "is not a collected static file" in parsed.errors[0]


def test_invalid_school_values_are_logged(monkeypatch, caplog):
    monkeypatch.setattr(brand, "load_school_config", lambda slug: SimpleNamespace(
        raw={"branding": {"tokens": {"brand": "pink", "on_brand": "#FFFFFF"}}}))
    with caplog.at_level(logging.ERROR, logger="core.design_system.brand"):
        css = brand.for_school(SimpleNamespace(slug="studio")).css()
    assert css == ":root{--pt-on-brand:#ffffff}"
    assert "Ignoring invalid brand setting for studio: branding.tokens.brand" in caplog.text


@pytest.mark.parametrize("path", SCHOOL_CONFIGS, ids=lambda p: p.stem)
def test_every_school_brand_configuration_is_valid(path):
    raw = (yaml.safe_load(path.read_text()) or {}).get("branding")
    parsed = brand.parse(raw)
    assert parsed.errors == ()
    assert brand.missing_fonts(raw) == []
    values = dict(parsed.variables)
    if "--pt-brand" in values and "--pt-on-brand" in values:
        assert tokens.contrast(values["--pt-on-brand"], values["--pt-brand"]) >= 4.5, path.stem
    if "--pt-focus" in values:
        assert tokens.contrast(values["--pt-focus"], "#ffffff") >= 3, path.stem


def test_missing_fonts_lists_only_absent_files():
    raw = {"fonts": [{"src": "demo/plushumi/assets/regular.ttf"}, {"src": "nope/missing.ttf"}, "junk"]}
    assert brand.missing_fonts(raw) == ["nope/missing.ttf"]
    assert brand.missing_fonts(None) == []


def test_shared_customer_css_holds_no_school_colours():
    shared = [ROOT / "static/scheduling/experience.css", ROOT / "static/scheduling/integrations/options.css",
              ROOT / "static/scheduling/integrations/preview.css"]
    for path in SCHOOL_CONFIGS:
        values = ((yaml.safe_load(path.read_text()) or {}).get("branding") or {}).get("tokens") or {}
        for key, value in values.items():
            # on_* text colours are usually neutral black/white and legitimately shared.
            if isinstance(value, str) and value.startswith("#") and not key.startswith("on_"):
                for css in shared:
                    assert value.lower() not in css.read_text().lower(), (path.stem, value, css.name)


# ── Template tags ──────────────────────────────────────────────────────

def render(source, **context):
    return Template("{% load pontora %}" + source).render(Context(context))


def test_asset_tags_link_the_design_system():
    assert render("{% pontora_tokens %}") == '<link rel="stylesheet" href="/static/pontora/tokens.css">'
    assert render("{% pontora_components %}") == '<link rel="stylesheet" href="/static/pontora/components.css?v=20261217-segments">'


def test_brand_tag_emits_validated_style_only_when_configured():
    assert render("{% pontora_brand school %}", school=PLUSHIE).startswith("<style data-pontora>:root{--pt-brand:#ff8a92;")
    assert render("{% pontora_brand school %}", school=None) == ""


def test_experience_pages_carry_the_school_brand():
    page = render_to_string("scheduling/experience/base.html", {"business": PLUSHIE, "demo": {"name": "Studio"}})
    assert "/static/pontora/tokens.css" in page and "--pt-brand:#ff8a92" in page
    assert page.index("pontora/tokens.css") < page.index("--pt-brand") < page.index("scheduling/experience.css")


def test_icons_are_inline_hidden_svgs():
    html = render('{% pt_icon "trash-2" %}{% pt_icon "x" size="sm" %}')
    assert html.count('aria-hidden="true" focusable="false"') == 2
    assert '<svg class="pt-icon" ' in html and '<svg class="pt-icon pt-icon--sm" ' in html


@pytest.mark.parametrize("name", ["does-not-exist", "../tokens", "Trash"])
def test_unknown_icons_fail_loudly(name):
    with pytest.raises(TemplateSyntaxError, match="Unknown Pontora icon"):
        render("{% pt_icon name %}", name=name)


def test_dialog_tag_wires_accessible_names():
    html = render('{% pt_dialog "edit" title=title %}<p>Body</p>{% pt_dialog_footer %}<button>Save</button>{% endpt_dialog %}',
                  title="Edit <guest>")
    assert '<dialog class="pt-dialog" id="edit" aria-labelledby="edit-title">' in html
    assert 'id="edit-title">Edit &lt;guest&gt;</h2>' in html
    assert '<div class="pt-dialog__body" id="edit-body"><p>Body</p></div>' in html
    assert '<div class="pt-dialog__footer"><button>Save</button></div>' in html
    assert "data-pt-dialog-close" in html and 'role="alertdialog"' not in html


def test_danger_dialog_is_an_alertdialog_without_footer():
    html = render('{% pt_dialog "cancel" title="Cancel this booking?" danger=True %}<p>Body</p>{% endpt_dialog %}')
    assert 'class="pt-dialog pt-dialog--danger"' in html
    assert 'role="alertdialog" aria-describedby="cancel-body"' in html
    assert "pt-dialog__footer" not in html


@pytest.mark.parametrize("source", ['{% pt_dialog %}{% endpt_dialog %}',
                                    '{% pt_dialog "a" colour="red" %}{% endpt_dialog %}',
                                    '{% pt_dialog "a" "b" %}{% endpt_dialog %}'])
def test_dialog_tag_rejects_bad_arguments(source):
    with pytest.raises(TemplateSyntaxError):
        render(source)


def test_alert_roles_and_icons():
    danger = render_to_string("ui/alert.html", {"variant": "danger", "message": "Choose a location."})
    info = render_to_string("ui/alert.html", {"title": "Times are local", "message": "Pacific time."})
    assert 'class="pt-alert pt-alert--danger" role="alert"' in danger
    assert 'class="pt-alert" role="status"' in info and 'pt-alert__title">Times are local' in info


# ── Forms ──────────────────────────────────────────────────────────────

class SampleForm(forms.Form):
    default_renderer = PontoraFormRenderer
    email = forms.EmailField(help_text="We send receipts here.", widget=forms.EmailInput(attrs={"class": "wide"}))
    notes = forms.CharField(required=False, widget=forms.Textarea)
    kind = forms.ChoiceField(choices=[("a", "A"), ("b", "B")])
    contact = forms.ChoiceField(choices=[("e", "Email")], widget=forms.RadioSelect)
    agree = forms.BooleanField()
    reminders = forms.BooleanField(required=False, widget=forms.CheckboxInput(attrs={"role": "switch"}))
    token = forms.CharField(widget=forms.HiddenInput, required=False)

    def clean(self):
        raise forms.ValidationError("Something went wrong.")


def test_pontora_renderer_produces_form_field_markup():
    form = SampleForm({"email": "bad", "kind": "a", "contact": "e", "agree": "on"})
    form.is_valid()
    html = str(form)
    assert 'class="pt-alert pt-alert--danger" role="alert"' in html and "Something went wrong." in html
    assert '<label class="pt-label" for="id_email">Email<span class="pt-req" aria-hidden="true">*</span></label>' in html
    assert 'class="pt-input wide"' in html
    assert 'aria-invalid="true" aria-describedby="id_email_helptext id_email_error"' in html
    assert '<p class="pt-error" id="id_email_error">' in html and "pt-help" not in html.split("id_email_error")[1].split("pt-field")[0]
    assert 'class="pt-textarea"' in html and 'class="pt-select"' in html
    assert '<fieldset class="pt-fieldset"' in html and '<label class="pt-check" for="id_contact_0">' in html
    assert '<label class="pt-check"><input type="checkbox" name="agree"' in html
    assert '<label class="pt-switch"><input type="checkbox" name="reminders" role="switch"' in html
    assert '<input type="hidden" name="token" id="id_token">' in html
    assert not re.search(r'<(input|select|textarea)[^>]*class="[^"]*"[^>]*class=', html)


def test_help_text_shows_until_there_is_an_error():
    html = str(SampleForm())
    assert '<p class="pt-help" id="id_email_helptext">We send receipts here.</p>' in html


def test_hidden_only_form_renders_its_fields():
    class Hidden(forms.Form):
        default_renderer = PontoraFormRenderer
        token = forms.CharField(widget=forms.HiddenInput)
    assert str(Hidden()).strip() == '<input type="hidden" name="token" id="id_token">'


def test_other_forms_keep_django_rendering():
    class Plain(forms.Form):
        email = forms.EmailField()
    html = str(Plain())
    assert "pt-" not in html and '<input type="email" name="email"' in html


# ── Gallery ────────────────────────────────────────────────────────────

def test_gallery_is_ops_only(client, django_user_model):
    url = "/ops/design-system/"
    assert client.get(url).status_code == 302
    staff = django_user_model.objects.create_user("staff", password="pw")
    client.force_login(staff)
    assert client.get(url).status_code == 302
    admin = django_user_model.objects.create_superuser("root", password="pw")
    client.force_login(admin)
    page = client.get(url).content.decode()
    assert '<body class="pt-page">' in page and 'aria-invalid="true"' in page
    assert 'class="pt-segmented pt-segmented--strong"' in page
    assert 'class="pt-segmented" role="group"' in page
    assert page.count("<dialog") == 2 and "/static/pontora/dialog.js" in page
    assert 'href="/ops/ui-baselines/"' not in page  # hosted: local evidence stays hidden


def test_gallery_links_local_ui_baselines(client, django_user_model, settings):
    settings.DEBUG = True
    client.force_login(django_user_model.objects.create_superuser("root", password="pw"))
    page = client.get("/ops/design-system/", HTTP_HOST="127.0.0.1", REMOTE_ADDR="127.0.0.1").content.decode()
    assert 'href="/ops/ui-baselines/">UI Baselines</a>' in page


# ── Audit and ratchet ──────────────────────────────────────────────────

def test_design_debt_never_grows_and_paid_debt_is_recorded():
    violations, stale = audit.compare(audit.scan(), audit.load_baseline())
    assert violations == [], "New off-system styling. Use pt- components and tokens instead:\n" + "\n".join(violations)
    assert stale == [], "Debt was paid down: run `python manage.py design_system audit --tighten`:\n" + "\n".join(stale)


def test_new_design_system_files_carry_no_debt():
    report = audit.scan()
    new_files = ("static/pontora/", "templates/ui/", "templates/ops/design_system.html")
    for rule, files in report.counts.items():
        assert not [path for path in files if path.startswith(new_files)], rule


@pytest.mark.parametrize("text,count", [
    ('<p style="color:red">', 1), ("<p style='margin:0'>", 1), ('<p style="--pct: 40%">', 0),
    ('<p style="--a:1; --b:2">', 0), ('<p data-style="x">', 0),
])
def test_inline_style_counting(text, count):
    assert audit.inline_styles(text) == count


@pytest.mark.parametrize("text,count", [
    ("color:#fff", 1), ("border: 1px solid #A94058;", 1), ("background:rgba(0,0,0,.4)", 1),
    ('href="#add"', 0), ("&#123;", 0), ("var(--pt-accent)", 0), ("#content", 0), ("hsl(0 0% 0%)", 1),
])
def test_colour_literal_counting(text, count):
    assert len(audit.COLOR.findall(text)) == count


@pytest.mark.parametrize("text,count", [
    ("el.style.color = 'red'", 1), ("el.style.setProperty('--pct', v)", 0), ("el.style['color']", 1),
    ("el.style.cssText = ''", 1), ("el.setAttribute('style', s)", 1), ("html = '<b style=\"x\">'", 1),
    ("el.classList.add('pt-btn')", 0),
])
def test_javascript_style_counting(text, count):
    assert len(audit.JS_STYLE.findall(text)) == count


def test_compare_reports_growth_new_items_and_paid_debt():
    report = audit.Report(counts={"inline_style": {"a.html": 3, "new.html": 1}},
                          lists={"unadopted_class": ["pt-x", "pt-new"]})
    baseline = {"counts": {"inline_style": {"a.html": 2, "b.html": 4}},
                "lists": {"unadopted_class": ["pt-x", "pt-gone"]}}
    violations, stale = audit.compare(report, baseline)
    assert violations == ["inline_style: a.html has 3 (allowed 2)", "inline_style: new.html has 1 (allowed 0)",
                          "unadopted_class: pt-new"]
    assert stale == ["inline_style: b.html is down to 0 from 4", "unadopted_class: pt-gone is resolved"]


def test_legacy_classes_count_once_retired(monkeypatch):
    monkeypatch.setattr(audit, "LEGACY_CLASSES", {"booking-danger": "pt-btn--danger-secondary"})
    assert audit.legacy_uses('<a class="booking-danger x">') == 1
    assert audit.legacy_uses('<a class="booking-danger-solid">') == 0


def test_exemptions_cover_only_school_styled_pages_email_and_third_party():
    assert audit.exempt("templates/apply_form.html") and audit.exempt("static/schools/south-bay-music.css")
    assert audit.exempt("templates/scheduling/email/branded.html") and audit.exempt("static/vendor/x.js")
    assert not audit.exempt("templates/scheduling/email_settings.html")
    assert not audit.exempt("templates/ops/base.html") and not audit.exempt("static/scheduling/experience.css")


@pytest.mark.parametrize("text,selectors", [
    ("a, b { color: red }", ["a", "b"]),
    (".x:is(a, b) > c { }", [".x:is(a, b) > c"]),
    ("/* .gone { } */ .kept { }", [".kept"]),
    ("@media (max-width: 600px) { .a { } .b, .c { } }", [".a", ".b", ".c"]),
    ("@keyframes spin { from { x: 0 } 50% { x: 1 } } @font-face { font-family: X; }", []),
    ('[data-x="a,b"], .y\n  .z { }', ['[data-x="a,b"]', ".y .z"]),
])
def test_css_selector_counting(text, selectors):
    assert audit.css_selectors(text) == selectors


def test_page_stylesheets_are_counted_and_themed_or_pontora_ones_are_not():
    assert audit.counts_legacy_css("static/scheduling/admin-theme.css")
    assert audit.counts_legacy_css("static/admin/new-page.css")  # a new stylesheet starts at zero
    assert not audit.counts_legacy_css("static/pontora/components.css")
    assert not audit.counts_legacy_css("static/scheduling/experience.css")
    assert all((ROOT / path).is_file() for path in audit.SCHOOL_THEMED_CSS)


def test_pontora_stylesheets_only_style_pt_markup():
    """static/pontora/ is not counted as page CSS, so everything in it must style pt- markup: page CSS
    placed there would dodge the count. tokens.css holds variables; gallery.css is the Ops gallery."""
    sheets = sorted(set((ROOT / "static/pontora").rglob("*.css")) - {
        ROOT / "static/pontora/tokens.css", ROOT / "static/pontora/gallery.css"})
    assert ROOT / "static/pontora/components.css" in sheets
    for sheet in sheets:
        selectors = audit.css_selectors(sheet.read_text())
        assert [s for s in selectors if "pt-" not in s] == [], sheet.name


def test_baseline_guard_reports_raises_but_not_paid_debt_or_new_rules():
    old = {"counts": {"color_literal": {"a.css": 2, "b.css": 1}}, "lists": {"unadopted_class": ["pt-x"]}}
    new = {"counts": {"color_literal": {"a.css": 3, "c.css": 1}, "legacy_css_selector": {"a.css": 9}},
           "lists": {"unadopted_class": ["pt-x", "pt-y"]}}
    assert baseline_guard.raises(old, new) == [
        "color_literal: a.css 2 -> 3", "color_literal: c.css 0 -> 1", "unadopted_class: added pt-y"]
    paid = {"counts": {"color_literal": {"a.css": 1}}, "lists": {"unadopted_class": []}}
    assert baseline_guard.raises(old, paid) == []


@pytest.mark.parametrize("message,ok", [
    ("Fix\n\nDesign-debt-raise-approved-by-owner: owner, Dec 12: keep the print styles", True),
    ("Fix\n\nDesign-debt-raise-approved-by-owner:", False),
    ("Fix\n\nmentions Design-debt-raise-approved-by-owner: inline", False),
])
def test_baseline_guard_needs_a_written_approval_trailer(message, ok):
    assert baseline_guard.approved(message) is ok


def test_baseline_guard_fails_a_raise_without_approval(tmp_path, monkeypatch, capsys):
    old = {"counts": {"inline_style": {"a.html": 1}}, "lists": {}}
    new = {"counts": {"inline_style": {"a.html": 2}}, "lists": {}}
    (tmp_path / "core" / "design_system").mkdir(parents=True)
    (tmp_path / baseline_guard.PATH).write_text(json.dumps(new))
    monkeypatch.chdir(tmp_path)
    log = {"text": "Tweak layout"}

    def fake_git(*args):
        out = {"cat-file": "", "show": json.dumps(old), "log": log["text"]}[args[0]]
        return SimpleNamespace(returncode=0, stdout=out)

    monkeypatch.setattr(baseline_guard, "git", fake_git)
    assert baseline_guard.main(["guard", "abc123"]) == 1
    assert "RAISED  inline_style: a.html 1 -> 2" in capsys.readouterr().out
    log["text"] = "Tweak layout\n\nDesign-debt-raise-approved-by-owner: owner approved, Dec 12"
    assert baseline_guard.main(["guard", "abc123"]) == 0
    (tmp_path / baseline_guard.PATH).write_text(json.dumps(old))
    log["text"] = "Tweak layout"
    assert baseline_guard.main(["guard", "abc123"]) == 0


def test_baseline_guard_git_runs_git():
    assert baseline_guard.git("--version").stdout.startswith("git version")


@pytest.mark.parametrize("base,exists,parent,expected", [
    ("abc123", True, "", "abc123"),                       # the push or pull request base
    (baseline_guard.NO_COMMIT, False, "parent1", "parent1"),  # new branch: compare with HEAD's parent
    ("gone", False, "parent1", "parent1"),                # force push: the old head is not fetched
    ("", False, None, None),                              # first commit: nothing to compare with
])
def test_baseline_guard_resolves_its_base(monkeypatch, base, exists, parent, expected):
    def fake_git(*args):
        if args[0] == "cat-file":
            return SimpleNamespace(returncode=0 if exists else 1, stdout="")
        return SimpleNamespace(returncode=1 if parent is None else 0, stdout=f"{parent}\n")

    monkeypatch.setattr(baseline_guard, "git", fake_git)
    assert baseline_guard.resolve_base(base) == expected


def test_baseline_guard_passes_without_a_base_or_an_earlier_baseline(monkeypatch, capsys):
    monkeypatch.setattr(baseline_guard, "resolve_base", lambda base: None)
    assert baseline_guard.main(["guard"]) == 0
    monkeypatch.setattr(baseline_guard, "resolve_base", lambda base: "abc123")
    monkeypatch.setattr(baseline_guard, "git", lambda *args: SimpleNamespace(returncode=128, stdout=""))
    assert baseline_guard.main(["guard", "abc123"]) == 0
    out = capsys.readouterr().out
    assert "no earlier commit" in out and "did not exist at abc123" in out


# ── Management command ─────────────────────────────────────────────────

def test_build_and_check(tmp_path, monkeypatch):
    target = tmp_path / "static" / "tokens.css"
    monkeypatch.setattr(tokens, "css_path", lambda: target)
    call_command("design_system", "build")
    call_command("design_system", "check")
    target.write_text("stale")
    with pytest.raises(CommandError, match="out of date"):
        call_command("design_system", "check")


def test_audit_creates_then_enforces_then_tightens(tmp_path, monkeypatch):
    report = audit.Report(counts={"inline_style": {"a.html": 2}}, lists={"unadopted_class": []})
    monkeypatch.setattr(audit, "BASELINE", tmp_path / "baseline.json")
    monkeypatch.setattr(audit, "scan", lambda: report)
    call_command("design_system", "audit")
    assert json.loads(audit.BASELINE.read_text())["counts"] == {"inline_style": {"a.html": 2}}
    call_command("design_system", "audit")
    report.counts["inline_style"]["a.html"] = 3
    with pytest.raises(CommandError, match="1 design-system violations"):
        call_command("design_system", "audit", "--tighten")
    report.counts["inline_style"]["a.html"] = 1
    with pytest.raises(CommandError, match="--tighten"):
        call_command("design_system", "audit")
    call_command("design_system", "audit", "--tighten")
    assert json.loads(audit.BASELINE.read_text())["counts"] == {"inline_style": {"a.html": 1}}


def test_self_contained_partials_are_always_included_with_only():
    """ui/alert.html and ui/badge.html take every input as a parameter. Without `only`, a page's own
    variables leak in: Django's password-reset view's `title` became an alert's heading."""
    include = re.compile(r"""\{%\s*include\s+["']ui/(?:alert|badge)\.html["']((?:(?!%\}).)*)%\}""", re.S)
    missing = []
    for path in (Path(settings.BASE_DIR) / "templates").rglob("*.html"):
        for match in include.finditer(path.read_text()):
            if not match[1].rstrip().endswith(" only"):
                missing.append(f"{path.relative_to(settings.BASE_DIR)}: {match[0][:80]}")
    assert not missing, "\n".join(missing)

