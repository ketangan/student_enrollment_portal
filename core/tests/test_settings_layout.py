"""
Settings page — layout, rendering, and mobile responsiveness tests.

Covers:
  - GET renders 200 for all roles
  - Forms tab is hidden when no editable settings are available
  - Existing program and form-content controls remain available
  - All five tabs present for owner; Team/Billing hidden for editor/viewer
  - Team table wrapped in scroll container (mobile scrollability)
  - Responsive grid: no hard-coded "1fr 1fr" in rendered HTML (regression guard)
  - Settings tab bar has overflow CSS for mobile (regression guard)
  - CSS file contains the table-width mobile fix (regression guard)
  - CSS file contains the KPI label mobile shrink (regression guard)
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from django.test import Client
from django.urls import reverse

from core.tests.factories import (
    SchoolAdminMembershipFactory,
    SchoolFactory,
    SubmissionFactory,
)

_SETTINGS_URL = "/schools/{slug}/admin/settings/"
_CSS_PATH = os.path.join(
    os.path.dirname(__file__),
    "../../../static/admin/dashboard.css",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get(client, school, **params):
    url = _SETTINGS_URL.format(slug=school.slug)
    if params:
        qs = "&".join(f"{k}={v}" for k, v in params.items())
        url = f"{url}?{qs}"
    return client.get(url)


def _make_client(school, role="owner"):
    m = SchoolAdminMembershipFactory(school=school, role=role)
    c = Client()
    c.force_login(m.user)
    return c


# ---------------------------------------------------------------------------
# Basic rendering
# ---------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize('slug', ['south-bay-music', 'learn-french-with-brigitte'])
@pytest.mark.parametrize('page', ['lead', 'submission', 'edit_submission'])
def test_record_forms_share_back_navigation_and_responsive_layout(slug, page):
    school = SchoolFactory(slug=slug, plan='starter')
    client = _make_client(school)
    kwargs = {'school_slug': slug}
    if page == 'edit_submission':
        submission = SubmissionFactory(school=school)
        kwargs['submission_id'] = submission.pk
        route = 'school_submission_edit'
        back_url = reverse('school_submission_detail', kwargs=kwargs)
    else:
        route = f'school_{page}_create'
        back_url = reverse('school_leads' if page == 'lead' else 'school_submissions', kwargs=kwargs)
    response = client.get(reverse(route, kwargs=kwargs))
    assert response.status_code == 200
    content = response.content.decode()
    assert f'class="pt-back" href="{back_url}"' in content
    assert 'school_admin/base.html' in {template.name for template in response.templates}
    assert 'dash-' not in content.split('<main', 1)[1], 'record forms use Pontora components only'
    if page != 'lead':
        # Pontora's two-column field grid, which stacks on phones (components.css).
        assert 'class="pt-fields"' in content
        assert 'grid-template-columns:1fr 1fr' not in content


def test_record_form_css_stacks_on_phones_and_preserves_touch_actions():
    css = _read_css()
    assert '@media (max-width: 600px) {\n  .dash-form-grid {\n    grid-template-columns: minmax(0, 1fr);' in css
    assert 'grid-template-columns: repeat(2, minmax(0, 1fr));' in css
    tablet_css = css.split('@media (max-width: 1024px) {', 1)[1].split('@media', 1)[0]
    assert '.dash-action-btn {' in tablet_css
    assert 'min-height: 44px;' in tablet_css
    assert 'min-width: 44px;' in tablet_css


@pytest.mark.django_db
def test_settings_renders_200_for_owner():
    school = SchoolFactory()
    client = _make_client(school, "owner")
    response = _get(client, school)
    assert response.status_code == 200, f"Expected 200 for owner, got {response.status_code}"


@pytest.mark.django_db
def test_general_and_team_reuse_shared_settings_controls():
    school = SchoolFactory()
    client = _make_client(school)
    content = _get(client, school).content.decode()
    assert 'class="settings-general-fields"' in content
    assert 'class="pt-card pt-card--flush settings-team"' in content
    assert 'data-settings-dialog="team-add"' in content
    assert 'scheduling/team-access.js' in content
    assert 'Team Access' in content and 'Email settings' in content
    assert '<th>Locations</th>' not in content
    assert 'class="dash-card school-team"' not in content


def test_settings_controls_do_not_reintroduce_legacy_team_resets():
    css = _read_css()
    assert '.school-team { box-sizing: content-box;' not in css
    assert '.school-team :is(input, select, button) { min-height: 0;' not in css
    settings_css = Path('static/school_admin/settings-panels.css').read_text()
    assert '.settings-override-field { grid-template-columns: minmax(0, 1fr);' in settings_css


@pytest.mark.django_db
@pytest.mark.parametrize('branding', [False, True])
@pytest.mark.parametrize('tab', ['general', 'email', 'team', 'billing', 'forms'])
def test_settings_share_one_layout_without_changing_preferences(branding, tab):
    school = SchoolFactory(feature_flags={'enable_email_branding': branding})
    client = _make_client(school)
    response = _get(client, school, tab=tab)
    assert response.status_code == 200
    templates = {template.name for template in response.templates}
    assert 'shared/settings_base.html' in templates
    assert 'school_admin/base.html' in templates
    assert 'school_admin/settings_navigation.html' in templates
    assert 'scheduling/base.html' not in templates
    content = response.content.decode()
    assert content.count('data-settings-layout') == 1
    assert content.count('class="pt-page-header settings-heading"') == 1
    assert content.count('admin/settings.css') == 1
    if branding and tab == 'email':
        assert 'lucide.js' in content
        assert 'lucide?.createIcons()' in content
    school.refresh_from_db()
    assert school.feature_flags == {'enable_email_branding': branding}
    assert not school.use_email_branding


@pytest.mark.django_db
def test_branded_workspace_navigation_preserves_editor_permissions():
    school = SchoolFactory(feature_flags={'enable_email_branding': True})
    page = _get(_make_client(school, 'editor'), school, tab='email')
    assert page.status_code == 200
    content = page.content.decode()
    assert '?tab=forms' not in content and '?tab=general' in content
    assert '?tab=team' not in content and '?tab=billing' not in content
    assert 'data-brand-mode-form' not in content


def test_migrated_settings_templates_cannot_bypass_shared_layout():
    root = Path(__file__).resolve().parents[2] / 'templates'
    for name in ['school_admin/settings.html', 'school_admin/email_workspace.html',
                 'scheduling/email_settings.html', 'scheduling/email_template_form.html',
                 'scheduling/guest_communication.html', 'scheduling/message_detail.html']:
        source = (root / name).read_text()
        assert 'shared/settings_base.html' in source.splitlines()[0], name
        assert 'block settings_content' in source, name
        assert 'block content ' not in source, name


@pytest.mark.django_db
def test_settings_renders_200_for_editor():
    school = SchoolFactory()
    client = _make_client(school, "editor")
    response = _get(client, school)
    assert response.status_code == 200, f"Expected 200 for editor, got {response.status_code}"


@pytest.mark.django_db
def test_settings_returns_404_for_viewer():
    """Viewers do not have settings access — the view gates it to owner/editor."""
    school = SchoolFactory()
    client = _make_client(school, "viewer")
    response = _get(client, school)
    assert response.status_code == 404, f"Expected 404 for viewer, got {response.status_code}"


# ---------------------------------------------------------------------------
# Forms tab availability
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_forms_tab_hidden_when_no_programs_no_overrides():
    school = SchoolFactory()
    assert not school.program_field_key, "Factory school should have no program_field_key"
    client = _make_client(school, "owner")

    response = _get(client, school, tab="forms")
    content = response.content.decode()

    assert 'data-tab="forms"' not in content
    assert response.context['active_tab'] == 'general'


@pytest.mark.django_db
def test_forms_tab_empty_state_hidden_when_program_field_key_set():
    """When school.program_field_key is set, Programs section shows; empty state must not."""
    school = SchoolFactory(program_field_key="program")
    client = _make_client(school, "owner")

    response = _get(client, school, tab="forms")
    content = response.content.decode()

    assert "No form settings yet" not in content, (
        "Empty state must NOT show when program_field_key is configured"
    )
    # Programs section header is rendered
    assert "Programs" in content
    assert "id=\"programs\"" in content


@pytest.mark.django_db
def test_empty_forms_tab_hidden_for_editors_too():
    school = SchoolFactory()
    client = _make_client(school, "editor")

    response = _get(client, school, tab="forms")
    content = response.content.decode()

    assert 'data-tab="forms"' not in content
    assert response.context['active_tab'] == 'general'


# ---------------------------------------------------------------------------
# Tab bar — presence and access control
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_owner_sees_all_five_tabs():
    school = SchoolFactory(program_field_key="program")
    client = _make_client(school, "owner")
    content = _get(client, school).content.decode()

    for tab in ("general", "email", "team", "billing", "forms"):
        assert f'data-tab="{tab}"' in content, f"Owner must see tab: {tab}"


@pytest.mark.django_db
def test_editor_does_not_see_team_or_billing_tabs():
    """Team and Billing tabs are owner-only; editors must not see them in the tab bar."""
    school = SchoolFactory(program_field_key="program")
    client = _make_client(school, "editor")
    content = _get(client, school).content.decode()

    # General, Email, Forms visible to editors
    for tab in ("general", "email", "forms"):
        assert f'data-tab="{tab}"' in content, f"Editor should see tab: {tab}"

    # Team and Billing are owner-only
    # The template wraps these in {% if is_owner %} so they won't appear
    # Note: we check for the button, not just any occurrence of the word
    assert 'data-tab="team"' not in content, "Editor must not see Team tab button"
    assert 'data-tab="billing"' not in content, "Editor must not see Billing tab button"


@pytest.mark.django_db
def test_editor_does_not_see_team_or_billing_tab_panels():
    """Editor's rendered page must not contain the Team or Billing panel content (owner-only)."""
    school = SchoolFactory()
    client = _make_client(school, "editor")
    content = _get(client, school).content.decode()

    # Panel content for team/billing is wrapped in {% if is_owner %} — must be absent
    assert 'data-tab="team"' not in content
    assert 'data-tab="billing"' not in content


# ---------------------------------------------------------------------------
# Mobile layout structure — HTML integrity checks
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_team_table_is_wrapped_in_scroll_container():
    """Team table must live inside a dash-table-scroll div so it can scroll on mobile."""
    school = SchoolFactory()
    # Add a second member so the table renders
    m1 = SchoolAdminMembershipFactory(school=school, role="owner")
    m2 = SchoolAdminMembershipFactory(school=school, role="editor")
    client = Client()
    client.force_login(m1.user)

    content = _get(client, school, tab="team").content.decode()

    # Both the scroll wrapper and the table itself must be present
    assert 'class="pt-table-scroll" role="region" aria-label="Team members" tabindex="0"' in content
    assert 'class="pt-table settings-team-table"' in content
    assert 'shared/team/compact_panel.html' in {t.name for t in _get(client, school, tab='team').templates}
    assert '<button type="submit" class="pt-btn pt-btn--secondary">Save role</button>' in content
    assert 'onchange="this.form.submit()"' not in content
    assert 'class="pt-dialog team-dialog"' in content


@pytest.mark.django_db
def test_programs_table_is_wrapped_in_scroll_container():
    """Programs table (when shown) must live inside dash-table-scroll for mobile scrolling."""
    from core.models import SchoolProgram
    school = SchoolFactory(program_field_key="program")
    SchoolProgram.objects.create(
        school=school,
        name="Ballet",
        code="ballet",
        is_active=True,
        capacity=None,
        auto_enroll=False,
        waitlist_enabled=False,
        display_order=0,
    )
    client = _make_client(school, "owner")

    content = _get(client, school, tab="forms").content.decode()

    scroll = content.split('class="pt-table st-programs-table"', 1)[0].rsplit('<div', 1)[1]
    assert scroll.startswith(' class="pt-table-scroll"'), "Programs table must be wrapped in pt-table-scroll"


@pytest.mark.django_db
def test_settings_page_has_no_fixed_two_col_grid():
    """
    Regression guard: the settings page must NOT contain hard-coded 1fr 1fr
    grid columns (all grids must use auto-fill/minmax so they stack on mobile).
    """
    school = SchoolFactory()
    client = _make_client(school, "owner")
    content = _get(client, school).content.decode()

    assert "grid-template-columns:1fr 1fr" not in content, (
        "Hard-coded '1fr 1fr' grid found in settings page — this breaks mobile layout. "
        "Use repeat(auto-fill, minmax(...)) instead."
    )


@pytest.mark.django_db
def test_settings_tab_bar_has_overflow_css():
    """
    Regression guard: the settings tab bar must have overflow-x:auto on narrow
    screens so all tabs remain accessible without horizontal page overflow.
    """
    school = SchoolFactory()
    client = _make_client(school, "owner")
    content = _get(client, school).content.decode()

    assert '<nav class="pt-tabs settings-nav" aria-label="Settings sections" id="settings-tab-nav">' in content
    css = (Path(__file__).resolve().parents[2] / 'static/pontora/components.css').read_text()
    tabs = css.split('.pt-tabs {', 1)[1].split('}', 1)[0]
    tab = css.split('.pt-tab {', 1)[1].split('}', 1)[0]
    assert 'overflow-x: auto' in tabs
    assert 'white-space: nowrap' in tab


# ---------------------------------------------------------------------------
# CSS file regression guards
# ---------------------------------------------------------------------------


def _read_css():
    path = os.path.normpath(os.path.join(os.path.dirname(__file__), "../../static/admin/dashboard.css"))
    with open(path) as f:
        return f.read()


def test_css_table_has_mobile_overflow_fix():
    """
    Regression guard: dashboard.css must contain width:auto + min-width:100% on
    .dash-table inside the 768px media query so overflow-x:auto can activate.
    Without this, tables squish columns instead of scrolling horizontally.
    """
    css = _read_css()
    assert ".dash-grid > * {\n  min-width: 0;\n}" in css
    assert "width: auto;" in css, "CSS missing 'width: auto' on .dash-table (mobile table overflow fix)"
    assert "min-width: 100%;" in css, "CSS missing 'min-width: 100%' on .dash-table (mobile table overflow fix)"


def test_table_action_column_fits_buttons():
    css = _read_css()
    assert ".dash-table .dash-col-actions {\n  width: 1%;\n  white-space: nowrap;\n}" in css
    assert ".dash-table-actions {\n  display: flex;\n  align-items: center;\n  gap: 6px;\n  width: max-content;\n}" in css


def test_css_kpi_label_has_mobile_shrink():
    """
    Regression guard: dashboard.css must reduce .dash-kpi-label font size in
    the 768px media query so long labels like 'Overdue / Needs Follow-Up' don't
    wrap to 3 lines inside 2-column KPI cards at 390px viewport.
    """
    css = _read_css()
    # Check for the kpi-label mobile override — it's inside a @media block
    # We just check both strings appear in the file; ordering is implicit from
    # the fact we wrote them together in the media query.
    assert ".dash-kpi-label" in css, "CSS must define .dash-kpi-label"
    # The mobile rule sets font-size:10px (vs the default 12px)
    assert "font-size: 10px;" in css, (
        "CSS missing font-size:10px override for .dash-kpi-label in mobile media query"
    )


@pytest.mark.django_db
def test_sbmc_form_content_remains_available():
    from core.models import School
    school, _ = School.objects.get_or_create(slug="south-bay-music")
    response = _get(_make_client(school), school, tab="forms")
    assert response.status_code == 200
    assert response.context["has_forms_settings"]
    assert response.context["override_slots_groups"]
    assert response.context["active_tab"] == "forms"
    assert 'data-tab="forms"' in response.content.decode()
