import csv
import io
from urllib.parse import parse_qs, urlsplit

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.models import AdminAuditLog, StudentTag
from core.services.student_tags import bulk_update_submission_tags
from core.tests.factories import SchoolFactory, SubmissionFactory, UserFactory
from core.tests.test_submission_action_contracts import portal

pytestmark = pytest.mark.django_db


@pytest.fixture
def tag_portal(portal):
    school, client, member = portal
    school.feature_flags = {"student_tags_enabled": True}
    school.save(update_fields=["feature_flags"])
    tags = [StudentTag.objects.create(school=school, name=name) for name in ["Monday", "Studio", "Keep"]]
    submissions = [SubmissionFactory(school=school, status="New", data={"student_first_name": name})
                   for name in ["Alex", "Jordan", "Casey"]]
    submissions[0].tags.add(tags[0], tags[1])
    submissions[1].tags.add(tags[1], tags[2])
    return school, client, member, tags, submissions


def list_url(school):
    return reverse("school_submissions", args=[school.slug])


def bulk_url(school):
    return reverse("school_submission_bulk_tags", args=[school.slug])


def post(client, school, submissions, tags, operation="add"):
    return client.post(bulk_url(school), {"submission_ids": [s.pk for s in submissions],
                                        "tags": [t.pk for t in tags], "operation": operation})


def test_filter_matches_either_tag_once_and_preserves_other_filters(tag_portal):
    school, client, _, tags, submissions = tag_portal
    response = client.get(list_url(school), {"tags": [tags[0].pk, tags[1].pk]})
    assert response.status_code == 200
    assert response.context["total_count"] == 2
    assert len(response.context["selected_tags"]) == 2
    assert "tag-filter-picker" in response.content.decode()
    for params, expected in [({"q": "Alex"}, 1), ({"status": "Closed"}, 0)]:
        page = client.get(list_url(school), {"tags": [tags[0].pk, tags[1].pk], **params})
        assert page.context["total_count"] == expected
    unfiltered = client.get(list_url(school))
    assert unfiltered.context["total_count"] == 3


def test_filters_survive_sort_clear_search_and_exports(tag_portal):
    school, client, _, tags, _ = tag_portal
    selected = [str(tags[0].pk), str(tags[1].pk)]
    response = client.get(list_url(school), {"tags": selected, "q": "Alex", "status": "New"})
    ctx = response.context
    urls = [ctx["export_url"], ctx["export_profiles"][0]["url"], ctx["clear_status_url"],
            ctx["clear_program_url"], ctx["clear_filter_url"], *ctx["sub_sort_urls"].values(),
            *ctx["status_filter_urls"].values()]
    for url in urls:
        assert parse_qs(urlsplit(url).query)["tags"] == selected
    assert "tags" not in parse_qs(urlsplit(ctx["clear_tags_url"]).query)
    assert parse_qs(urlsplit(ctx["clear_tags_url"]).query)["q"] == ["Alex"]
    assert response.content.count(f'name="tags" value="{selected[0]}"'.encode()) >= 1


@pytest.mark.parametrize("profile", [False, True])
def test_filtered_export_matches_list_without_duplicate_rows(tag_portal, profile):
    school, client, _, tags, submissions = tag_portal
    name = "school_submission_profile_export" if profile else "school_submission_export"
    args = [school.slug, "roster"] if profile else [school.slug]
    response = client.get(reverse(name, args=args), {"tags": [tags[0].pk, tags[1].pk]})
    assert response.status_code == 200
    rows = list(csv.reader(io.StringIO(response.content.decode())))
    assert len(rows) == 3
    if profile:
        assert {row[0] for row in rows[1:]} == {"Alex", "Jordan"}
    else:
        assert {row[0] for row in rows[1:]} == {str(s.public_id) for s in submissions[:2]}


@pytest.mark.parametrize("route,args", [("school_submissions", []), ("school_submission_export", []),
                                        ("school_submission_profile_export", ["roster"])])
@pytest.mark.parametrize("kind", ["foreign", "missing", "malformed", "disabled"])
def test_invalid_filters_fail_closed(tag_portal, route, args, kind):
    school, client, _, tags, _ = tag_portal
    value = {"missing": "99999999", "malformed": "bad", "disabled": str(tags[0].pk)}.get(kind)
    if kind == "foreign":
        value = str(StudentTag.objects.create(school=SchoolFactory(), name="Private").pk)
    if kind == "disabled":
        school.feature_flags = {}
        school.save(update_fields=["feature_flags"])
    response = client.get(reverse(route, args=[school.slug, *args]), {"tags": [tags[0].pk, value]})
    assert response.status_code == 400
    assert b"Private" not in response.content
    if route == "school_submissions":
        assert response.context["total_count"] == 0
        assert b"Clear tag filter" in response.content


def test_bulk_add_remove_preserves_unrelated_assignments_and_is_idempotent(tag_portal):
    school, client, _, tags, submissions = tag_portal
    response = post(client, school, submissions[:2], [tags[0]])
    assert response.json() == {"saved": True, "updated": 1}
    assert set(submissions[1].tags.all()) == set(tags)
    assert not submissions[2].tags.exists()
    assert post(client, school, submissions[:2], [tags[0]]).json()["updated"] == 0
    assert AdminAuditLog.objects.filter(extra__name="student_tags_updated").count() == 1
    assert post(client, school, submissions[:2], [tags[1]], "remove").json()["updated"] == 2
    assert set(submissions[0].tags.all()) == {tags[0]}
    assert set(submissions[1].tags.all()) == {tags[0], tags[2]}
    assert post(client, school, submissions[:2], [tags[1]], "remove").json()["updated"] == 0
    assert school.student_tags.count() == 3


@pytest.mark.parametrize("kind", ["foreign_record", "missing_record", "malformed_record", "foreign_tag",
                                 "missing_tag", "no_tags", "no_records", "too_many", "bad_operation"])
def test_bulk_invalid_selection_is_atomic(tag_portal, kind):
    school, client, _, tags, submissions = tag_portal
    data = {"submission_ids": [submissions[2].pk], "tags": [tags[0].pk], "operation": "add"}
    if kind == "foreign_record": data["submission_ids"].append(SubmissionFactory().pk)
    if kind == "missing_record": data["submission_ids"].append(99999999)
    if kind == "malformed_record": data["submission_ids"].append("oops")
    if kind == "foreign_tag": data["tags"].append(StudentTag.objects.create(school=SchoolFactory(), name="Private").pk)
    if kind == "missing_tag": data["tags"].append(99999999)
    if kind == "no_tags": data["tags"] = []
    if kind == "no_records": data["submission_ids"] = []
    if kind == "too_many": data["submission_ids"] = [submissions[2].pk] * 201
    if kind == "bad_operation": data["operation"] = "replace"
    response = client.post(bulk_url(school), data)
    assert response.status_code == 400
    assert not submissions[2].tags.exists()
    assert not AdminAuditLog.objects.filter(extra__name="student_tags_updated").exists()


@pytest.mark.parametrize("kind", ["disabled", "viewer", "outsider", "inactive", "anonymous"])
def test_bulk_permissions(tag_portal, kind):
    school, client, member, tags, submissions = tag_portal
    if kind == "disabled":
        school.feature_flags = {}
        school.save(update_fields=["feature_flags"])
        page = client.get(list_url(school))
        assert b'tag-filter-picker' not in page.content and b'bulk-tags-dialog' not in page.content
    elif kind == "viewer":
        member.role = "viewer"
        member.save()
        page = client.get(list_url(school), {"tags": tags[0].pk})
        assert page.status_code == 200 and page.context["total_count"] == 1
        assert b'bulk-tags-dialog' not in page.content
    elif kind == "inactive":
        member.is_active = False
        member.save()
    elif kind == "outsider": client.force_login(UserFactory())
    else: client.logout()
    response = post(client, school, [submissions[2]], [tags[0]])
    assert response.status_code in ({302} if kind == "anonymous" else {403, 404})
    assert not submissions[2].tags.exists()


def test_bulk_post_and_csrf_required(tag_portal):
    school, client, member, tags, submissions = tag_portal
    assert client.get(bulk_url(school)).status_code == 405
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(member.user)
    assert post(strict, school, [submissions[2]], [tags[0]]).status_code == 403


def test_bulk_rolls_back_when_audit_fails(tag_portal, monkeypatch):
    school, client, _, tags, submissions = tag_portal
    def fail(**kwargs):
        raise RuntimeError("audit unavailable")
    monkeypatch.setattr("core.services.student_tags.log_admin_audit", fail)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        post(client, school, [submissions[2]], [tags[0]])
    assert not submissions[2].tags.exists()


def test_bulk_reads_are_bounded_and_duplicate_ids_are_harmless(tag_portal):
    school, _, _, tags, _ = tag_portal
    submissions = SubmissionFactory.create_batch(20, school=school)
    with CaptureQueriesContext(connection) as queries:
        changed = bulk_update_submission_tags(request=None, school=school,
            submission_ids=[s.pk for s in submissions] * 2, selected=[tags[0]], operation="add")
    assert changed == 20
    selects = [q["sql"] for q in queries if q["sql"].lstrip().upper().startswith("SELECT")]
    assert len(selects) <= 5, selects
    assert any("FOR UPDATE" in query for query in selects)
    assert AdminAuditLog.objects.filter(extra__name="student_tags_updated").count() == 20


def test_bulk_preserves_tags_added_after_list_was_opened(tag_portal):
    school, client, _, tags, submissions = tag_portal
    client.get(list_url(school))
    submissions[2].tags.add(tags[2])
    assert post(client, school, [submissions[2]], [tags[0]]).status_code == 200
    assert set(submissions[2].tags.all()) == {tags[0], tags[2]}


@pytest.mark.parametrize("is_demo", [True, False])
def test_bulk_audit_retains_school_environment_actor_and_before_after(tag_portal, is_demo):
    school, client, member, tags, submissions = tag_portal
    school.is_demo = is_demo
    school.save(update_fields=["is_demo"])
    assert post(client, school, [submissions[2]], [tags[0]]).status_code == 200
    audit = AdminAuditLog.objects.get(extra__name="student_tags_updated")
    assert audit.environment == ("demo" if is_demo else "production")
    assert audit.actor_id == member.user_id
    assert audit.path == bulk_url(school)
    assert audit.object_id == str(submissions[2].pk)
    assert audit.changes["tags"] == {"from": [], "to": [tags[0].name]}
