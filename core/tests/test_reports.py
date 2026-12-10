import csv
import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from core.tests.factories import UserFactory, SchoolFactory, SubmissionFactory, SchoolAdminMembershipFactory
from core.services.config_loader import load_school_config
from core.models import SchoolProgram


@pytest.mark.django_db
@pytest.mark.parametrize('slug', ['south-bay-music', 'learn-french-with-brigitte'])
def test_report_tables_scroll_inside_shared_layout(client, slug):
    school = SchoolFactory(slug=slug, plan='starter', program_field_key='instrument')
    membership = SchoolAdminMembershipFactory(school=school)
    client.force_login(membership.user)
    program = SchoolProgram.objects.create(school=school, name='Piano', code='piano')
    SubmissionFactory(school=school, program=program, data={'instrument': 'Piano'})
    response = client.get(reverse('school_reports', kwargs={'school_slug': slug}))
    assert response.status_code == 200
    content = response.content.decode()
    for label in ('Period comparison', 'Program enrollment breakdown'):
        assert re.search(rf'class="pt-table-scroll[^"]*" role="region" aria-label="{label}" tabindex="0"', content)


@pytest.mark.django_db
def test_unauthenticated_is_blocked(client):
    url = reverse("school_reports", kwargs={"school_slug": "dancemaker-studio"})
    resp = client.get(url)
    assert resp.status_code in (302, 404)


@pytest.mark.django_db
def test_school_admin_access_and_cross_school_block(client):
    school_a = SchoolFactory(slug="dancemaker-studio", plan="starter")
    school_b = SchoolFactory(slug="kimberlas-classical-ballet", plan="starter")

    user = UserFactory()
    # make membership for school_a and staff
    SchoolAdminMembershipFactory(user=user, school=school_a)

    client.force_login(user)

    url_a = reverse("school_reports", kwargs={"school_slug": school_a.slug})
    resp_a = client.get(url_a)
    assert resp_a.status_code == 200

    url_b = reverse("school_reports", kwargs={"school_slug": school_b.slug})
    resp_b = client.get(url_b)
    assert resp_b.status_code == 404


@pytest.mark.django_db
def test_superuser_can_access_any_school(client):
    school = SchoolFactory(slug="dancemaker-studio", plan="starter")
    admin = UserFactory()
    admin.is_superuser = True
    admin.is_staff = True
    admin.save()

    client.force_login(admin)
    url = reverse("school_reports", kwargs={"school_slug": school.slug})
    resp = client.get(url)
    assert resp.status_code == 200


@pytest.mark.django_db
def test_range_filter_counts_and_export_csv(client):
    slug = "dancemaker-studio"
    school = SchoolFactory(slug=slug, plan="starter")
    admin_user = UserFactory()
    SchoolAdminMembershipFactory(user=admin_user, school=school)
    client.force_login(admin_user)

    now = timezone.now()

    # create submissions at various ages: 2 days ago, 10 days ago, 40 days ago
    s_recent = SubmissionFactory(school=school, data={"dance_style": "ballet", "skill_level": "beginner"})
    s_recent.created_at = now - timedelta(days=2)
    s_recent.status = "Contacted"
    s_recent.save()

    s_mid = SubmissionFactory(school=school, data={"dance_style": "jazz", "skill_level": "beginner"})
    s_mid.created_at = now - timedelta(days=10)
    s_mid.save()

    s_old = SubmissionFactory(school=school, data={"dance_style": "hip_hop", "skill_level": "advanced"})
    s_old.created_at = now - timedelta(days=40)
    s_old.save()

    # range=7 should include only s_recent in the current period
    url7 = reverse("school_reports", kwargs={"school_slug": slug}) + "?range=7"
    resp7 = client.get(url7)
    assert resp7.status_code == 200
    ctx7 = resp7.context
    assert ctx7 is not None
    assert ctx7["comparison_rows"][0]["this_val"] == 1

    # range=30 should include recent and mid
    url30 = reverse("school_reports", kwargs={"school_slug": slug}) + "?range=30"
    resp30 = client.get(url30)
    assert resp30.status_code == 200
    assert resp30.context["comparison_rows"][0]["this_val"] == 2

    # range=90 includes all three
    url90 = reverse("school_reports", kwargs={"school_slug": slug}) + "?range=90"
    resp90 = client.get(url90)
    assert resp90.status_code == 200
    assert resp90.context["comparison_rows"][0]["this_val"] == 3

    # program filter: filter to Ballet (Beginner)
    # The program display string for dance_style+skill_level should be like 'Ballet (Beginner)'
    config = load_school_config(slug)
    assert config is not None

    # export CSV with range=30 and program filter (should include only matching rows)
    program_label = "Ballet (Beginner)"
    csv_url = reverse("school_reports", kwargs={"school_slug": slug}) + f"?range=30&export=1&program={program_label}"
    resp_csv = client.get(csv_url)
    assert resp_csv.status_code == 200
    assert "text/csv" in resp_csv["Content-Type"]
    cd = resp_csv.get("Content-Disposition", "")
    assert slug in cd and "last30d" in cd

    body = resp_csv.content.decode("utf-8")
    reader = csv.reader(body.splitlines())
    rows = list(reader)
    # header + one matching row expected
    assert len(rows) >= 1
    assert rows[0][:5] == ["application_id", "created_at", "status", "student_name", "program"]

    # The single returned row should match the contacted status
    assert any(r[2] == "Contacted" for r in rows[1:])


# ---------------------------------------------------------------------------
# Feature-flag gate on reports view
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_reports_blocked_when_reports_disabled_for_trial_school(client):
    """Trial plan schools have reports_enabled=False by default → 403."""
    school = SchoolFactory(slug="trial-school-test", plan="trial", feature_flags={"reports_enabled": False})
    user = UserFactory()
    SchoolAdminMembershipFactory(user=user, school=school)
    client.force_login(user)

    url = reverse("school_reports", kwargs={"school_slug": school.slug})
    resp = client.get(url)
    assert resp.status_code == 403
    assert b"Reports" in resp.content
    assert b"disabled" in resp.content


@pytest.mark.django_db
def test_reports_allowed_when_reports_enabled_via_plan(client):
    """Starter plan schools have reports_enabled=True by default → 200."""
    school = SchoolFactory(slug="starter-school-test", plan="starter")
    user = UserFactory()
    SchoolAdminMembershipFactory(user=user, school=school)
    client.force_login(user)

    url = reverse("school_reports", kwargs={"school_slug": school.slug})
    resp = client.get(url)
    assert resp.status_code == 200


@pytest.mark.django_db
def test_reports_allowed_when_trial_school_overrides_flag(client):
    """Trial school with explicit override reports_enabled=True → 200."""
    school = SchoolFactory(slug="override-trial-test", plan="trial", feature_flags={"reports_enabled": True})
    user = UserFactory()
    SchoolAdminMembershipFactory(user=user, school=school)
    client.force_login(user)

    url = reverse("school_reports", kwargs={"school_slug": school.slug})
    resp = client.get(url)
    assert resp.status_code == 200


@pytest.mark.django_db
def test_reports_blocked_when_starter_school_overrides_flag_to_false(client):
    """Starter school with explicit override reports_enabled=False → 403."""
    school = SchoolFactory(slug="override-starter-test", plan="starter", feature_flags={"reports_enabled": False})
    user = UserFactory()
    SchoolAdminMembershipFactory(user=user, school=school)
    client.force_login(user)

    url = reverse("school_reports", kwargs={"school_slug": school.slug})
    resp = client.get(url)
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Feature-flag gate on CSV export from reports page
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_csv_export_blocked_when_flag_disabled(client):
    """csv_export_enabled=False should suppress the export for school admins."""
    school = SchoolFactory(slug="no-csv-school", plan="starter", feature_flags={"csv_export_enabled": False})
    user = UserFactory()
    SchoolAdminMembershipFactory(user=user, school=school)
    SubmissionFactory(school=school)
    client.force_login(user)

    url = reverse("school_reports", kwargs={"school_slug": school.slug}) + "?export=1"
    resp = client.get(url)
    # Should get the normal reports HTML page, NOT a CSV download
    assert resp.status_code == 200
    assert "text/csv" not in resp.get("Content-Type", "")


@pytest.mark.django_db
def test_csv_export_allowed_when_flag_enabled(client):
    """csv_export_enabled=True (default for starter) should return CSV."""
    school = SchoolFactory(slug="csv-school", plan="starter")
    user = UserFactory()
    SchoolAdminMembershipFactory(user=user, school=school)
    SubmissionFactory(school=school)
    client.force_login(user)

    url = reverse("school_reports", kwargs={"school_slug": school.slug}) + "?export=1"
    resp = client.get(url)
    assert resp.status_code == 200
    assert "text/csv" in resp["Content-Type"]


@pytest.mark.django_db
def test_csv_export_button_hidden_when_flag_disabled(client):
    """The 'Export CSV' link should not appear in the HTML when the flag is off."""
    school = SchoolFactory(slug="hidden-btn-school", plan="starter", feature_flags={"csv_export_enabled": False})
    user = UserFactory()
    SchoolAdminMembershipFactory(user=user, school=school)
    SubmissionFactory(school=school)
    client.force_login(user)

    url = reverse("school_reports", kwargs={"school_slug": school.slug})
    resp = client.get(url)
    assert resp.status_code == 200
    assert b"Export CSV" not in resp.content


@pytest.mark.django_db
def test_csv_export_button_shown_when_flag_enabled(client):
    """The 'Export CSV' link should appear when the flag is on."""
    school = SchoolFactory(slug="show-btn-school", plan="starter")
    user = UserFactory()
    SchoolAdminMembershipFactory(user=user, school=school)
    SubmissionFactory(school=school)
    client.force_login(user)

    url = reverse("school_reports", kwargs={"school_slug": school.slug})
    resp = client.get(url)
    assert resp.status_code == 200
    assert b"Export CSV" in resp.content


@pytest.mark.django_db
def test_superuser_can_export_csv_even_when_flag_disabled(client):
    """Superusers bypass csv_export_enabled — they always get the CSV."""
    school = SchoolFactory(slug="su-csv-school", plan="starter", feature_flags={"csv_export_enabled": False})
    su = UserFactory()
    su.is_superuser = True
    su.is_staff = True
    su.save()
    SubmissionFactory(school=school)
    client.force_login(su)

    url = reverse("school_reports", kwargs={"school_slug": school.slug}) + "?export=1"
    resp = client.get(url)
    assert resp.status_code == 200
    assert "text/csv" in resp["Content-Type"]


@pytest.mark.django_db
def test_superuser_sees_export_button_even_when_flag_disabled(client):
    """Superusers should see the Export CSV button regardless of the flag."""
    school = SchoolFactory(slug="su-btn-school", plan="starter", feature_flags={"csv_export_enabled": False})
    su = UserFactory()
    su.is_superuser = True
    su.is_staff = True
    su.save()
    SubmissionFactory(school=school)
    client.force_login(su)

    url = reverse("school_reports", kwargs={"school_slug": school.slug})
    resp = client.get(url)
    assert resp.status_code == 200
    assert b"Export CSV" in resp.content
@pytest.mark.django_db
def test_reports_feature_disabled_template_renders_correctly(client):
    """The feature_disabled.html template should include school info and message."""
    school = SchoolFactory(slug="tmpl-test", plan="trial", feature_flags={"reports_enabled": False})
    user = UserFactory()
    SchoolAdminMembershipFactory(user=user, school=school)
    client.force_login(user)

    url = reverse("school_reports", kwargs={"school_slug": school.slug})
    resp = client.get(url)
    assert resp.status_code == 403
    content = resp.content.decode("utf-8")
    assert "Reports" in content
    assert "disabled" in content.lower()
    assert "Back to Dashboard" in content


@pytest.mark.django_db
def test_superuser_bypasses_reports_disabled_flag(client):
    """Superusers should see reports even when the flag is off."""
    school = SchoolFactory(slug="su-flag-test", plan="trial", feature_flags={"reports_enabled": False})
    su = UserFactory()
    su.is_superuser = True
    su.is_staff = True
    su.save()
    client.force_login(su)

    url = reverse("school_reports", kwargs={"school_slug": school.slug})
    resp = client.get(url)
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Inactive school enforcement tests
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_school_reports_returns_404_for_inactive_school(client):
    """School admin should get 404 when their school is inactive."""
    school = SchoolFactory(slug="inactive-school", plan="starter", is_active=False)
    user = UserFactory()
    SchoolAdminMembershipFactory(user=user, school=school)

    client.force_login(user)
    url = reverse("school_reports", kwargs={"school_slug": school.slug})
    resp = client.get(url)
    assert resp.status_code == 404


@pytest.mark.django_db
def test_superuser_can_access_reports_for_inactive_school(client):
    """Superusers should bypass inactive school checks."""
    school = SchoolFactory(slug="inactive-school-su", plan="starter", is_active=False)
    su = UserFactory()
    su.is_superuser = True
    su.is_staff = True
    su.save()

    client.force_login(su)
    url = reverse("school_reports", kwargs={"school_slug": school.slug})
    resp = client.get(url)
    assert resp.status_code == 200


