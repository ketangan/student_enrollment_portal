"""Design-system ratchet and dead-code audit.

Counts off-system styling per file and finds unreferenced assets. The committed
baseline (baseline.json) records today's debt; counts may only go down. New files
start at zero. Stylesheets outside static/pontora/ are counted by selector, so page CSS
can only shrink; CI (baseline_guard.py) also refuses a raised baseline without the
owner's recorded approval. Run ``python manage.py design_system audit`` for the report and
``--tighten`` after removing debt.

Out of scope, on purpose (they mirror each school's own website or are email):
embedded enrollment/trial/family-status forms, email bodies, demo website mocks.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings

BASELINE = Path(__file__).with_name("baseline.json")

# Mirror the school's website or are email bodies: never migrated.
EXEMPT = (
    "templates/scheduling/email/", "templates/registration/password_reset_email.html",
    "templates/demo/", "static/demo/", "static/schools/", "static/forms.css",
    "templates/apply_expired.html", "templates/apply_form.html", "templates/apply_payment.html",
    "templates/apply_submitted_already.html", "templates/apply_success.html",
    "templates/family_status.html", "templates/lead_form.html", "templates/lead_success.html",
    "templates/school_status_login.html", "templates/trial_expired.html",
    # Third-party code and the one file allowed to hold colour values.
    "static/vendor/", "static/scheduling/vendor/", "static/pontora/tokens.css",
)
# Stylesheets outside static/pontora/ may only shrink (rule legacy_css_selector): new staff styling
# is a pt- component in static/pontora/components.css. These follow each school's own website, or
# style Django's admin, so they are not counted. Adding a file here needs the owner's approval.
SCHOOL_THEMED_CSS = (
    "static/scheduling/experience.css", "static/scheduling/catalog-picker.css",
    "static/scheduling/payment-choice.css", "static/scheduling/square_checkout.css",
    "static/scheduling/trial-booking.css", "static/scheduling/integrations/options.css",
    "static/scheduling/integrations/preview.css", "static/select-controls.css",
    "static/admin/admin_global.css", "static/admin/submission_yaml_form.css",
)
# Loaded implicitly by Django (admin overrides, auth views, error handlers).
IMPLICIT_TEMPLATES = ("templates/admin/", "templates/registration/", "templates/404.html",
                      "templates/500.html", "templates/429.html")
GALLERY = "templates/ops/design_system.html"
# Retired class -> replacement. Add an entry when a migration slice removes the last use.
LEGACY_CLASSES = {
    # Step 2: one AppHeader (templates/ui/app_header.html) for Ops, school admin, bookings and teachers.
    "dash-header": "pt-appbar", "dash-header-left": "pt-appbar__brand", "dash-header-right": "pt-appbar__end",
    "dash-logo": "pt-appbar__brand img", "dash-school-name": "pt-appbar__name", "dash-nav": "pt-appbar__nav",
    "dash-nav-link": "pt-appbar__link", "dash-nav-link--active": 'pt-appbar__link[aria-current="page"]',
    "dash-nav--mobile-open": "pt-appbar__nav[data-open] (pontora/disclosure.js)",
    "dash-mobile-menu-btn": "pt-appbar__menu", "dash-date": "(removed: staff header shows no date)",
    "dash-account": "partials/account_menu.html", "dash-account-avatar": "pt-avatar--account",
    "dash-account-panel": "pt-menu--popover", "dash-account-name": "pt-menu__header",
    "dash-account-section": "pt-menu__sep", "dash-menu-item": "pt-menu__item",
    "dash-menu-item--danger": "pt-menu__item--danger", "dash-trial-banner": "ui/alert.html ({% school_notices %})",
    "booking-demo-brand": "pt-appbar__backdrop", "has-location-filter": "pt-appbar--filter",
    "teacher-name": "AppHeader subtitle",
    # Step 2: CustomerHeader/CustomerFooter (templates/ui/customer_*.html) and AuthCard.
    "topbar": "pt-appbar or pt-brandbar", "journey-public-header": "pt-brandbar",
    "journey-brand": "pt-brandbar__logo", "brandbar": "pt-brandbar", "brand-logo": "pt-brandbar__logo",
    "powered-by": "ui/customer_footer.html",
    "login-card": "pt-card pt-auth__card", "login-btn": "pt-btn pt-btn--primary pt-btn--block",
    "login-input": "pt-input", "login-label": "pt-label", "login-error": "ui/alert.html",
    # Step 6b: settings, team and billing (shared staff pages).
    "settings-dialog": "pt-dialog", "slot-badge": "pt-badge (school_admin/settings.js)",
    "slot-reset-btn": "pt-btn pt-btn--tertiary pt-btn--sm",
    "scheduling-settings-groups": "st-link-groups", "scheduling-settings-group": "st-link-groups",
    "school-team": "pt-card settings-team (shared/team/compact_panel.html)",
    "booking-team": "pt-card settings-team", "team-locations-cell": "settings-team-table",
    "tag-settings-error": "pt-error", "tag-settings-notice": "pt-note",
    "billing-current-badge": "pt-badge pt-badge--info", "billing-plan-card--pro": "billing-plan-card",
    "save-badge": "pt-badge pt-badge--success", "feat-check": '{% pt_icon "check" %}',
    # Step 6b batch 3: dashboard and reports (generated from the retired markup; value = replacement).
    **dict.fromkeys('dash-glance-icon dash-glance-item dash-glance-items dash-glance-label dash-glance-lbl dash-glance-num dash-glance-sep dash-glance-strip dash-glance-sub dash-glance-text'.split(), 'pt-card home-glance (dl)'),
    **dict.fromkeys('dash-wq-badge dash-wq-badge--gray dash-wq-badge--orange dash-wq-panel dash-wq-tab dash-wq-tab--active dash-wq-tabs'.split(), 'pt-tabs role=tablist (pontora/tabs.js)'),
    **dict.fromkeys('dash-empty dash-empty-icon dash-empty-sub dash-empty-title rp-empty-state'.split(), 'pt-empty'),
    **dict.fromkeys('dash-copy-btn dash-copy-confirm'.split(), 'data-pt-copy (pontora/copy.js)'),
    **dict.fromkeys('dash-initials dash-initials--sm'.split(), 'pt-avatar'),
    **dict.fromkeys('dash-tip-box dash-tip-icon dash-tip-wrap'.split(), 'pt-disclosure (no hover-only tips)'),
    **dict.fromkeys('dash-tip-bar rp-card-note rp-funnel-note'.split(), 'pt-note'),
    **dict.fromkeys('dash-table-row--new'.split(), 'home-row--new'),
    **dict.fromkeys('rp-range-btns rp-range-btn'.split(), 'pt-segmented / pt-segment'),
    **dict.fromkeys('rp-export-btn'.split(), 'pt-btn pt-btn--secondary'),
    **dict.fromkeys('rp-header rp-title rp-subtitle'.split(), 'pt-page-header'),
    **dict.fromkeys('rp-badge rp-scope-chip rp-scope-chip--alltime rp-delta-badge rp-inline-delta'.split(), 'pt-badge'),
    **dict.fromkeys('rp-kpi-grid rp-kpi-card rp-kpi-label rp-kpi-value rp-kpi-value--empty rp-kpi-value--unavailable rp-kpi-meta rp-kpi-basis'.split(), 'pt-stats / pt-stat'),
    **dict.fromkeys('rp-card rp-card--chart rp-card-header rp-card-title rp-two-col__item'.split(), 'pt-card / pt-section-header'),
    **dict.fromkeys('rp-col-metric rp-tabnum rp-tabnum--prev rp-muted-dash'.split(), 'pt-table (.is-num, th scope=row)'),
    **dict.fromkeys('rp-bar-track rp-bar-track--funnel rp-bar-fill rp-bar-fill--lead rp-bar-pct rp-funnel-fill rp-funnel-fill--apps rp-funnel-fill--enrolled rp-funnel-fill--leads rp-funnel-stage-header'.split(), 'rp-track / rp-fill (--rp-w)'),
    **dict.fromkeys('rp-chart-legend rp-chart-wrap rp-legend-dot rp-legend-dot--apps rp-legend-dot--enrolled rp-legend-dot--leads rp-legend-item'.split(), 'rp-legend / rp-key'),
    # Step 6d: bookings dashboard (scheduling/workspace.html).
    **dict.fromkeys('dash-kpi-grid dash-kpi-card dash-kpi-header dash-kpi-icon dash-kpi-label dash-kpi-count dash-kpi-sub dash-kpi-link attention-list attention-count'.split(), 'pt-stats / pt-stat'),
    **dict.fromkeys('dash-greeting dash-greeting-title dash-greeting-sub booking-dashboard-tools'.split(), 'pt-page-header'),
    **dict.fromkeys('agenda-list agenda-time agenda-range agenda-reservations'.split(), 'booking-agenda (scheduling/booking-dashboard.css)'),
    **dict.fromkeys('setup-checklist workspace-role'.split(), 'booking-setup / pt-caption'),
    # Step 6d: bookings calendar (scheduling/calendar.html).
    'booking-dashboard-heading': 'pt-page-header',
}

STYLE_ATTR = re.compile(r"""(?<![\w-])style\s*=\s*(["'])(.*?)\1""", re.S)
ONLY_CUSTOM_PROPERTIES = re.compile(r"^\s*(--[\w-]+\s*:[^;]*;?\s*)+$", re.S)
STYLE_BLOCK = re.compile(r"<style\b", re.I)
CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)
KEYFRAMES = re.compile(r"@(-\w+-)?keyframes\b")
COLOR = re.compile(r"(?<![\w&\"'#/=-])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\w-])"
                   r"|\b(?:rgba?|hsla?)\(", re.I)
JS_STYLE = re.compile(r"\.style\.(?!setProperty\(\s*['\"]--)[A-Za-z]|\.style\[|\.cssText\b"
                      r"|setAttribute\(\s*['\"]style['\"]|(?<![\w-])style\s*=\s*\\?['\"]")
PT_CLASS = re.compile(r"\.(pt-[a-z0-9_-]+)")
REFERENCE_SOURCES = ("templates", "static", "core", "scheduling", "config", "configs", "testing")


@dataclass
class Report:
    counts: dict = field(default_factory=dict)   # rule -> {path: count}
    lists: dict = field(default_factory=dict)    # rule -> sorted [items]

    def as_baseline(self):
        return {"counts": {rule: dict(sorted(v.items())) for rule, v in sorted(self.counts.items())},
                "lists": {rule: sorted(v) for rule, v in sorted(self.lists.items())}}


def root():
    return Path(settings.BASE_DIR)


def _rel(path):
    return path.relative_to(root()).as_posix()


def exempt(rel):
    return rel.startswith(EXEMPT)


def _files(folder, *suffixes):
    base = root() / folder
    return sorted(p for p in base.rglob("*") if p.is_file() and p.suffix in suffixes)


def _read(path):
    return path.read_text(encoding="utf-8", errors="replace")


def inline_styles(text):
    return sum(1 for m in STYLE_ATTR.finditer(text) if not ONLY_CUSTOM_PROPERTIES.match(m.group(2)))


def legacy_uses(text):
    return sum(len(re.findall(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text)) for name in LEGACY_CLASSES)


def css_selectors(text):
    """Top-level selectors of every style rule; at-rule preludes and keyframe steps are not selectors."""
    selectors, stack, prelude = [], [], []
    for ch in CSS_COMMENT.sub("", text):
        if ch == "{":
            head = "".join(prelude).strip()
            if head.startswith("@"):
                stack.append("keyframes" if KEYFRAMES.match(head) else "at")
            elif stack and stack[-1] == "keyframes":
                stack.append("step")
            else:
                stack.append("style")
                depth, part = 0, []
                for c in head + ",":
                    depth += (c in "([") - (c in ")]")
                    if c == "," and depth == 0:
                        selectors.append(" ".join("".join(part).split()))
                        part = []
                    else:
                        part.append(c)
            prelude = []
        elif ch == "}":
            if stack:
                stack.pop()
            prelude = []
        elif ch == ";":
            prelude = []
        else:
            prelude.append(ch)
    return [s for s in selectors if s]


def counts_legacy_css(rel):
    return not rel.startswith("static/pontora/") and rel not in SCHOOL_THEMED_CSS


def scan():
    report = Report(counts={k: {} for k in ("inline_style", "style_block", "color_literal",
                                            "js_inline_style", "legacy_class", "legacy_css_selector")})

    def add(rule, rel, n):
        if n:
            report.counts[rule][rel] = n

    for path in _files("templates", ".html", ".txt"):
        rel = _rel(path)
        if exempt(rel):
            continue
        text = _read(path)
        add("inline_style", rel, inline_styles(text))
        add("style_block", rel, len(STYLE_BLOCK.findall(text)))
        add("color_literal", rel, len(COLOR.findall(text)))
        add("legacy_class", rel, legacy_uses(text))
    for path in _files("static", ".css"):
        rel = _rel(path)
        if not exempt(rel):
            text = _read(path)
            add("color_literal", rel, len(COLOR.findall(text)))
            add("legacy_class", rel, legacy_uses(text))
            if counts_legacy_css(rel):
                add("legacy_css_selector", rel, len(css_selectors(text)))
    for path in _files("static", ".js"):
        rel = _rel(path)
        if not exempt(rel):
            text = _read(path)
            add("js_inline_style", rel, len(JS_STYLE.findall(text)))
            add("color_literal", rel, len(COLOR.findall(text)))
            add("legacy_class", rel, legacy_uses(text))
    report.lists.update(dead_code())
    return report


SOURCE_SUFFIXES = {".py", ".html", ".txt", ".css", ".js", ".json", ".yaml", ".yml"}
THIRD_PARTY = ("static/vendor/", "static/scheduling/vendor/")
NOTICES = ("LICENSE", "OFL", "NOTICE")  # licence files ship beside the asset they cover
DYNAMIC_TEMPLATE = re.compile(r"""["']([\w./-]+/)\{""")  # f"scheduling/experience/{name}.html"
PT_TOKEN = re.compile(r"(?<![\w-])pt-[a-z0-9_-]+")


def _sources():
    """(relative path, text) of product source that can reference a file; tests and
    third-party bundles do not keep code alive."""
    for folder in REFERENCE_SOURCES:
        for path in sorted((root() / folder).rglob("*")):
            rel = _rel(path)
            if (path.is_file() and path.suffix in SOURCE_SUFFIXES and "/tests/" not in f"/{rel}"
                    and not rel.startswith(THIRD_PARTY) and path != BASELINE):
                yield rel, _read(path)


def dead_code():
    sources = dict(_sources())
    corpus = "\n".join(sources.values())
    static_files = [p for p in (root() / "static").rglob("*") if p.is_file()
                    and not _rel(p).startswith(THIRD_PARTY) and p.name != ".DS_Store"
                    and not p.name.startswith(NOTICES)]
    unreferenced_static = sorted(_rel(p) for p in static_files if p.name not in corpus)
    dynamic = tuple(set(DYNAMIC_TEMPLATE.findall(corpus)))
    unreferenced_templates = []
    for path in (root() / "templates").rglob("*.html"):
        name = path.relative_to(root() / "templates").as_posix()
        folder = name.rsplit("/", 1)[0]
        # template_dir = "demo/sbmc": a quoted nested folder; bare names like "dashboard" are too common
        named_folder = "/" in folder and (f'"{folder}"' in corpus or f"'{folder}'" in corpus)
        if (not _rel(path).startswith(IMPLICIT_TEMPLATES) and not name.startswith(dynamic)
                and not named_folder and name not in corpus):
            unreferenced_templates.append(_rel(path))
    used = set(PT_TOKEN.findall("\n".join(
        text for rel, text in sources.items() if rel not in {GALLERY, "static/pontora/components.css"})))
    defined = set(PT_CLASS.findall(_read(root() / "static" / "pontora" / "components.css")))
    return {"unreferenced_static": unreferenced_static,
            "unreferenced_template": sorted(unreferenced_templates),
            "unadopted_class": sorted(defined - used)}


def load_baseline():
    return json.loads(BASELINE.read_text(encoding="utf-8")) if BASELINE.exists() else None


def compare(report, baseline):
    """(violations, stale): new or increased debt, and debt already paid but still recorded."""
    violations, stale = [], []
    for rule, current in report.counts.items():
        recorded = baseline["counts"].get(rule, {})
        for rel, n in sorted(current.items()):
            if n > recorded.get(rel, 0):
                violations.append(f"{rule}: {rel} has {n} (allowed {recorded.get(rel, 0)})")
        for rel, n in sorted(recorded.items()):
            if current.get(rel, 0) < n:
                stale.append(f"{rule}: {rel} is down to {current.get(rel, 0)} from {n}")
    for rule, current in report.lists.items():
        recorded = set(baseline["lists"].get(rule, []))
        violations += [f"{rule}: {item}" for item in sorted(set(current) - recorded)]
        stale += [f"{rule}: {item} is resolved" for item in sorted(recorded - set(current))]
    return violations, stale


def write_baseline(report):
    BASELINE.write_text(json.dumps(report.as_baseline(), indent=1) + "\n", encoding="utf-8")
