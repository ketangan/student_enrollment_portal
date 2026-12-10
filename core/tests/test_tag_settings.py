from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.forms_tags import StudentTagSelectionForm, tag_management_version
from core.models import AdminAuditLog, StudentTag
from core.services.student_tags import bulk_update_submission_tags, manage_tag, update_submission_tags
from core.tests.factories import SchoolFactory, SubmissionFactory, UserFactory
from core.tests.test_student_tags import tagged_school, payload, url as detail_url


def settings_url(school):
    return reverse("school_settings", args=[school.slug])


def change(client, school, operation, tag=None, **kwargs):
    data = {"action": "manage_tag", "operation": operation}
    if tag is not None:
        data["version"] = tag_management_version(tag)
    data.update(kwargs)
    return client.post(settings_url(school), data)


def test_create_rename_archive_restore_keeps_assignments_and_audits(client, tagged_school):
    school, submission, user = tagged_school
    assert change(client, school, "create", name="  Monday  ").status_code == 302
    tag = school.student_tags.get()
    submission.tags.add(tag)
    original_data = submission.data.copy()
    for operation, fields in [("rename", {"name": "Weekday students"}), ("archive", {}), ("restore", {})]:
        response = change(client, school, operation, tag, **fields)
        assert response.url == settings_url(school) + "?tab=general#tags"
        tag.refresh_from_db()
        assert tag.is_archived == (operation == "archive")
        assert tag.name == "Weekday students"
        assert list(submission.tags.all()) == [tag]
    submission.refresh_from_db()
    assert submission.data == original_data
    audits = AdminAuditLog.objects.filter(model_label="core.studenttag", object_id=str(tag.pk))
    assert audits.count() == 4
    assert set(audits.values_list("actor_id", flat=True)) == {user.pk}
    assert all(entry.extra["school_id"] == school.pk for entry in audits)


@pytest.mark.parametrize("name", ["", "x" * 65, "\u200b", "\x00bad"])
def test_invalid_name_does_not_create_or_rename(client, tagged_school, name):
    school, _, _ = tagged_school
    tag = StudentTag.objects.create(school=school, name="Monday")
    for operation in ("create", "rename"):
        change(client, school, operation, tag, name=name)
    tag.refresh_from_db()
    assert tag.name == "Monday"
    assert school.student_tags.count() == 1


@pytest.mark.parametrize("archived", [False, True])
def test_duplicate_normalized_names_rejected_including_archives(client, tagged_school, archived):
    school, _, _ = tagged_school
    other = StudentTag.objects.create(school=school, name="Monday", is_archived=archived)
    tag = StudentTag.objects.create(school=school, name="Tuesday")
    change(client, school, "create", name=" MONDAY ")
    change(client, school, "rename", tag, name="ｍｏｎｄａｙ")
    tag.refresh_from_db()
    assert tag.name == "Tuesday"
    assert school.student_tags.count() == 2
    other.refresh_from_db()
    assert other.is_archived == archived


@pytest.mark.parametrize("kind", ["viewer", "outsider", "inactive", "disabled", "anonymous", "foreign_tag"])
def test_management_access_is_scoped(client, tagged_school, kind):
    school, _, user = tagged_school
    tag = StudentTag.objects.create(school=school, name="Monday")
    if kind == "foreign_tag":
        tag = StudentTag.objects.create(school=SchoolFactory(), name="Private tag")
    elif kind == "disabled":
        school.feature_flags = {}
        school.save(update_fields=["feature_flags"])
    elif kind == "outsider":
        client.force_login(UserFactory())
    elif kind == "anonymous":
        client.logout()
    else:
        member = user.school_memberships.get(school=school)
        if kind == "viewer":
            member.role = "viewer"
        else:
            member.is_active = False
        member.save()
    response = change(client, school, "archive", tag)
    assert response.status_code in ({302} if kind == "anonymous" else {400} if kind == "foreign_tag" else {403, 404})
    tag.refresh_from_db()
    assert not tag.is_archived
    assert not AdminAuditLog.objects.filter(model_label="core.studenttag").exists()


def test_duplicate_error_keeps_entered_name_and_returns_to_tags(client, tagged_school):
    school, _, _ = tagged_school
    StudentTag.objects.create(school=school, name="Monday")
    response = change(client, school, "create", name="MONDAY")
    assert response.status_code == 400
    assert b'value="MONDAY"' in response.content
    assert b'role="status">Already in your tags.' in response.content
    assert response.context["tag_query"] == "MONDAY"
    assert b'aria-label="Rename Monday"' in response.content
    assert response.context["active_tab"] == "general"


def test_stale_and_invalid_actions_never_overwrite(client, tagged_school):
    school, _, _ = tagged_school
    tag = StudentTag.objects.create(school=school, name="Monday")
    old = tag_management_version(tag)
    change(client, school, "rename", tag, name="Tuesday")
    for operation, version in [("archive", old), ("rename", "bad"), ("delete", old)]:
        change(client, school, operation, version=version, name="Unwanted")
    tag.refresh_from_db()
    assert tag.name == "Tuesday" and not tag.is_archived


def test_management_csrf_and_transaction_rollback(client, tagged_school):
    school, _, user = tagged_school
    tag = StudentTag.objects.create(school=school, name="Monday")
    protected = Client(enforce_csrf_checks=True)
    protected.force_login(user)
    assert change(protected, school, "archive", tag).status_code == 403
    with patch("core.services.student_tags.log_admin_audit", side_effect=RuntimeError("Audit failed")):
        with pytest.raises(RuntimeError):
            change(client, school, "archive", tag)
    tag.refresh_from_db()
    assert not tag.is_archived


def test_archive_is_hidden_from_new_choices_but_existing_assignment_can_be_kept_or_removed(client, tagged_school):
    school, submission, _ = tagged_school
    tag = StudentTag.objects.create(school=school, name="Monday", is_archived=True)
    active = StudentTag.objects.create(school=school, name="Studio")
    submission.tags.add(tag)
    choices = StudentTagSelectionForm(school=school).fields["tags"].queryset
    assert list(choices) == [active]
    assert not StudentTagSelectionForm({"tags": [tag.pk]}, school=school).is_valid()
    response = client.get(detail_url(school, submission, "detail"))
    assert b"Monday (archived)" in response.content
    assert client.post(detail_url(school, submission), payload(submission, [tag, active])).status_code == 302
    assert set(submission.tags.all()) == {tag, active}
    other = SubmissionFactory(school=school)
    assert client.post(detail_url(school, other), payload(other, [tag]), HTTP_ACCEPT="application/json").status_code == 400
    assert client.post(detail_url(school, other), payload(other, new_name="Monday"), HTTP_ACCEPT="application/json").status_code == 400
    client.post(detail_url(school, submission), {"action": "remove", "tag_id": tag.pk})
    assert list(submission.tags.all()) == [active]
    assert StudentTag.objects.filter(pk=tag.pk, is_archived=True).exists()


def test_archive_rechecked_after_form_validation_and_does_not_remove_other_tags(tagged_school):
    school, submission, _ = tagged_school
    tag = StudentTag.objects.create(school=school, name="Monday")
    stale = list(StudentTagSelectionForm({"tags": [tag.pk]}, school=school).fields["tags"].queryset)
    StudentTag.objects.filter(pk=tag.pk).update(is_archived=True)
    with pytest.raises(ValidationError):
        update_submission_tags(request=None, submission=submission, selected=stale, expected=[])
    with pytest.raises(ValidationError):
        bulk_update_submission_tags(request=None, school=school, submission_ids=[submission.pk], selected=stale, operation="add")
    assert not submission.tags.exists()


def test_settings_counts_escaping_and_queries_do_not_grow_per_tag(client, tagged_school):
    school, submission, _ = tagged_school
    tag = StudentTag.objects.create(school=school, name="<b>Monday</b>")
    submission.tags.add(tag)
    foreign = StudentTag.objects.create(school=SchoolFactory(), name="Other school secret")
    submission.tags.add(foreign)
    def capture():
        with CaptureQueriesContext(connection) as queries:
            response = client.get(settings_url(school))
        return response, sum("studenttag" in q["sql"] for q in queries)
    page, count = capture()
    assert page.status_code == 200
    assert page.context["active_tags"][0].assignment_count == 1
    assert b"&lt;b&gt;Monday&lt;/b&gt;" in page.content
    assert b"Other school secret" not in page.content
    for i in range(20):
        StudentTag.objects.create(school=school, name=f"Group {i}")
    assert capture()[1] == count == 2
    school.feature_flags = {}
    school.save(update_fields=["feature_flags"])
    page, count = capture()
    assert count == 0
    assert b'id="tags"' not in page.content
    assert b"tag-settings.css" not in page.content


def test_archived_tag_filters_fail_closed(client, tagged_school):
    school, submission, _ = tagged_school
    tag = StudentTag.objects.create(school=school, name="Monday", is_archived=True)
    submission.tags.add(tag)
    response = client.get(reverse("school_submissions", args=[school.slug]), {"tags": tag.pk})
    assert response.status_code == 400


def test_large_tag_list_search_pagination_and_archive_scope(client, tagged_school):
    school, submission, _ = tagged_school
    tags = [StudentTag.objects.create(school=school, name=f"Group {i:03d}", is_archived=i >= 95) for i in range(100)]
    submission.tags.add(*tags[:8])
    page = client.get(settings_url(school))
    assert page.context["tag_page"].paginator.count == 100
    assert len(page.context["tag_page"]) == 25
    assert page.context["tag_page"].paginator.num_pages == 4
    last = client.get(settings_url(school), {"tag_page": "4"})
    assert list(last.context["tag_page"])[-1] == tags[-1]
    for term in ("Group 099", "ＧＲＯＵＰ 099"):
        page = client.get(settings_url(school), {"tag_q": term})
        assert list(page.context["tag_page"]) == [tags[-1]]
        assert b'aria-label="Restore Group 099"' in page.content
    assert not StudentTagSelectionForm(school=school).fields["tags"].queryset.filter(pk=tags[-1].pk).exists()
    page = client.get(settings_url(school), {"tag_q": "unknown", "tag_page": "999"})
    assert b"No matching tags." in page.content
    page = client.get(reverse("school_submissions", args=[school.slug]))
    assert b'+6 more</button>' in page.content
    assert f'id="row-tags-{submission.pk}"'.encode() in page.content


def test_archived_duplicate_shows_restore_without_reactivating(client, tagged_school):
    school, _, _ = tagged_school
    tag = StudentTag.objects.create(school=school, name="Monday", is_archived=True)
    page = change(client, school, "create", name="MONDAY")
    assert page.status_code == 400
    assert b'role="status">Archived tag. Restore it below.' in page.content
    assert b'aria-label="Restore Monday"' in page.content
    assert b'<details class="pt-disclosure tag-settings-archived" open>' in page.content
    tag.refresh_from_db()
    assert tag.is_archived


@pytest.mark.parametrize("live", [False, True])
@pytest.mark.parametrize("query", ["", "Group", "Group archived", "missing"])
def test_archived_settings_disclosure_and_search(client, tagged_school, live, query):
    school, _, _ = tagged_school
    StudentTag.objects.create(school=school, name="Group active")
    StudentTag.objects.create(school=school, name="Group archived", is_archived=True)
    params = {"tag_q": query}
    if live:
        params["tags_only"] = "1"
    response = client.get(settings_url(school), params)
    html = response.json()["html"] if live else response.content.decode()
    if query == "missing":
        assert "No matching tags." in html
        assert 'tag-settings-archived' not in html
        return
    disclosure = '<details class="pt-disclosure tag-settings-archived"' + (' open>' if query else '>')
    assert disclosure in html
    before, archived = html.split(disclosure, 1)
    assert 'aria-label="Restore Group archived"' not in before
    assert 'aria-label="Restore Group archived"' in archived
    assert '<summary><svg' in archived and 'Archived tags</summary>' in archived
    if query != "Group archived":
        assert 'aria-label="Archive Group active"' in before
    if not live:
        assert 'class="pt-card tag-settings"' in html


@pytest.mark.parametrize("query,can_create,has_matches", [
    ("", False, True), ("mon", True, True), ("MONDAY", False, True),
    ("ｍｏｎｄａｙ", False, True), ("Wednesday", True, False), ("\u200b", False, False),
])
def test_combined_search_is_read_only_and_reuses_matching_rules(client, tagged_school, query, can_create, has_matches):
    school, _, _ = tagged_school
    StudentTag.objects.create(school=school, name="Monday", is_archived=True)
    foreign = StudentTag.objects.create(school=SchoolFactory(), name="Wednesday")
    response = client.get(settings_url(school), {"tags_only": "1", "tag_q": query})
    assert response.status_code == 200
    assert response.json()["can_create"] is can_create
    assert response.json()["has_matches"] is has_matches
    if has_matches:
        assert 'aria-label="Restore Monday"' in response.json()["html"]
    assert school.student_tags.count() == 1
    assert foreign.school_id != school.pk


def test_combined_search_checks_all_pages_and_keeps_create_csrf_protection(client, tagged_school):
    school, _, _ = tagged_school
    for i in range(30):
        StudentTag.objects.create(school=school, name=f"Studio {i:02d}")
    StudentTag.objects.create(school=school, name="Studio", is_archived=True)
    response = client.get(settings_url(school), {"tags_only": "1", "tag_q": "Studio"})
    assert not response.json()["can_create"]
    assert "Next" in response.json()["html"]
    assert "csrfmiddlewaretoken" in response.json()["html"]
    page = client.get(settings_url(school))
    assert page.content.count(b'aria-label="Search or add tag"') == 1
    assert b'aria-label="New tag name"' not in page.content
    response = change(client, school, "create", name="New label")
    assert "tag_q=New+label" in response.url


@pytest.mark.parametrize("kind", ["viewer", "outsider", "disabled", "anonymous"])
def test_combined_search_obeys_existing_permissions(client, tagged_school, kind):
    school, _, user = tagged_school
    if kind == "disabled":
        school.feature_flags = {}
        school.save(update_fields=["feature_flags"])
    elif kind == "viewer":
        user.school_memberships.filter(school=school).update(role="viewer")
    elif kind == "outsider":
        client.force_login(UserFactory())
    else:
        client.logout()
    response = client.get(settings_url(school), {"tags_only": "1"})
    assert response.status_code in ({302} if kind == "anonymous" else {403, 404})
