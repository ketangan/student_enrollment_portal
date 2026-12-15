import pytest
from django.core import signing
from django.db import IntegrityError, transaction
from django.urls import reverse

from core.models import AdminAuditLog, StudentTag
from core.services.feature_flags import ALL_PLANS, merge_flags
from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory, SubmissionFactory, UserFactory


@pytest.fixture
def tagged_school(client, db):
    school = SchoolFactory(feature_flags={"student_tags_enabled": True})
    user = UserFactory()
    SchoolAdminMembershipFactory(school=school, user=user, role="editor")
    submission = SubmissionFactory(school=school)
    client.force_login(user)
    return school, submission, user


def url(school, submission, action="tags"):
    return reverse(f"school_submission_{action}", kwargs={"school_slug": school.slug, "submission_id": submission.pk})


def payload(submission, tags=(), new_name=""):
    return {
        "tags": [tag.pk for tag in tags], "new_name": new_name,
        "version": signing.dumps({"submission": submission.pk, "tags": sorted(submission.tags.values_list("pk", flat=True))}, salt="student-tags"),
    }


@pytest.mark.parametrize("plan", ALL_PLANS)
def test_tags_default_off_for_every_plan(plan):
    assert not merge_flags(plan=plan, overrides={})["student_tags_enabled"]
    assert not merge_flags(plan=plan, overrides={"student_tags_enabled": "true"})["student_tags_enabled"]


def test_create_assign_reload_and_audit(client, tagged_school):
    school, submission, _ = tagged_school
    response = client.post(url(school, submission), payload(submission, new_name="  Monday   students  "))
    assert response.status_code == 302
    tag = submission.tags.get()
    assert tag.name == "Monday students"
    assert tag.school == school
    page = client.get(url(school, submission, "detail"))
    assert page.status_code == 200
    assert b"Monday students" in page.content
    assert b"student-tags__picker" in page.content
    entry = AdminAuditLog.objects.get(extra__name="student_tags_updated")
    assert entry.actor_type == "staff" and entry.actor_label == tagged_school[2].username
    assert entry.changes["tags"] == {"from": [], "to": ["Monday students"]}


def test_same_normalized_name_reuses_tag(client, tagged_school):
    school, submission, _ = tagged_school
    tag = StudentTag.objects.create(school=school, name="Monday")
    response = client.post(url(school, submission), payload(submission, new_name="  MONDAY  "))
    assert response.status_code == 302
    assert list(submission.tags.all()) == [tag]
    assert school.student_tags.count() == 1


def test_assign_remove_clear_and_noop(client, tagged_school):
    school, submission, _ = tagged_school
    tags = [StudentTag.objects.create(school=school, name=name) for name in ["Monday", "Emily's studio"]]
    client.post(url(school, submission), payload(submission, tags))
    assert submission.tags.count() == 2
    before = AdminAuditLog.objects.filter(extra__name="student_tags_updated").count()
    client.post(url(school, submission), payload(submission, tags))
    assert AdminAuditLog.objects.filter(extra__name="student_tags_updated").count() == before
    client.post(url(school, submission), {"action": "remove", "tag_id": tags[0].pk})
    assert list(submission.tags.all()) == [tags[1]]
    client.post(url(school, submission), payload(submission))
    assert not submission.tags.exists()
    assert school.student_tags.count() == 2


def test_foreign_tag_rejected_without_partial_creation(client, tagged_school):
    school, submission, _ = tagged_school
    foreign = StudentTag.objects.create(school=SchoolFactory(), name="Private other-school label")
    response = client.post(url(school, submission), payload(submission, [foreign], "Local"), HTTP_ACCEPT="application/json")
    assert response.status_code == 400
    assert not submission.tags.exists()
    assert not school.student_tags.exists()
    assert foreign.name.encode() not in client.get(url(school, submission, "detail")).content
    assert client.post(url(school, submission), {"action": "remove", "tag_id": foreign.pk}).status_code == 404


@pytest.mark.parametrize("kind", ["disabled", "viewer", "outsider", "inactive", "anonymous", "foreign_submission"])
def test_access_guards(client, tagged_school, kind):
    school, submission, user = tagged_school
    if kind == "disabled":
        school.feature_flags = {}
        school.save(update_fields=["feature_flags"])
        assert b"student-tags__picker" not in client.get(url(school, submission, "detail")).content
    elif kind in {"viewer", "inactive"}:
        member = user.school_memberships.get(school=school)
        if kind == "viewer":
            member.role = "viewer"
        else:
            member.is_active = False
        member.save()
    elif kind == "outsider":
        client.force_login(UserFactory())
    elif kind == "anonymous":
        client.logout()
    else:
        submission = SubmissionFactory()
    response = client.post(url(school, submission), payload(submission, new_name="Should not exist"))
    assert response.status_code in ({302} if kind == "anonymous" else {403, 404})
    assert not StudentTag.objects.exists()


def test_viewer_can_read_but_not_edit(client, tagged_school):
    school, submission, user = tagged_school
    member = user.school_memberships.get(school=school)
    member.role = "viewer"
    member.save()
    submission.tags.add(StudentTag.objects.create(school=school, name="Monday"))
    response = client.get(url(school, submission, "detail"))
    assert response.status_code == 200
    assert b"Monday" in response.content
    assert b"student-tags__picker" not in response.content
    assert b"Remove tag Monday" not in response.content


@pytest.mark.parametrize("name", ["x" * 65, "\u200b", "\x00bad"])
def test_invalid_new_names_do_not_write(client, tagged_school, name):
    school, submission, _ = tagged_school
    response = client.post(url(school, submission), payload(submission, new_name=name), HTTP_ACCEPT="application/json")
    assert response.status_code == 400
    assert not school.student_tags.exists()


def test_stale_update_does_not_overwrite_or_create_tag(client, tagged_school):
    school, submission, _ = tagged_school
    old = payload(submission, new_name="Must not be created")
    tag = StudentTag.objects.create(school=school, name="Monday")
    submission.tags.add(tag)
    response = client.post(url(school, submission), old, HTTP_ACCEPT="application/json")
    assert response.status_code == 400
    assert "Reload" in response.json()["error"]
    assert list(submission.tags.all()) == [tag]
    assert school.student_tags.count() == 1


def test_bad_or_wrong_record_version_rejected(client, tagged_school):
    school, submission, _ = tagged_school
    for version in ["bad", payload(SubmissionFactory(school=school))["version"]]:
        response = client.post(url(school, submission), {"version": version, "new_name": "Monday"}, HTTP_ACCEPT="application/json")
        assert response.status_code == 400
    assert not school.student_tags.exists()


def test_tag_names_escaped_and_not_in_application_data(client, tagged_school):
    school, submission, _ = tagged_school
    before = submission.data.copy()
    client.post(url(school, submission), payload(submission, new_name="<script>alert(1)</script>"))
    page = client.get(url(school, submission, "detail")).content.decode()
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page
    submission.refresh_from_db()
    assert submission.data == before
    assert not SubmissionFactory(school=school, data=before).tags.exists()


def test_db_uniqueness_and_cross_school_same_label(tagged_school):
    school, _, _ = tagged_school
    StudentTag.objects.create(school=school, name="Monday")
    with pytest.raises(IntegrityError), transaction.atomic():
        StudentTag.objects.create(school=school, name="MONDAY")
    StudentTag.objects.create(school=SchoolFactory(), name="Monday")


def test_endpoint_post_only_and_csrf(client, tagged_school):
    from django.test import Client
    school, submission, user = tagged_school
    assert client.get(url(school, submission)).status_code == 405
    protected = Client(enforce_csrf_checks=True)
    protected.force_login(user)
    assert protected.post(url(school, submission), payload(submission, new_name="Monday")).status_code == 403


def test_tag_edit_rolls_back_when_audit_fails(client, tagged_school, monkeypatch):
    school, submission, _ = tagged_school
    def fail(**kwargs):
        raise RuntimeError("Audit unavailable")
    monkeypatch.setattr("core.services.student_tags.log_admin_audit", fail)
    with pytest.raises(RuntimeError):
        client.post(url(school, submission), payload(submission, new_name="Monday"))
    assert not school.student_tags.exists()
    assert not submission.tags.exists()


def test_detail_tag_query_count_does_not_grow_per_label(client, tagged_school):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    school, submission, _ = tagged_school
    def tag_queries():
        with CaptureQueriesContext(connection) as captured:
            response = client.get(url(school, submission, "detail"))
        assert response.status_code == 200
        return sum('studenttag' in item['sql'] or 'submission_tags' in item['sql'] for item in captured)
    StudentTag.objects.create(school=school, name="Monday")
    before = tag_queries()
    for index in range(30):
        submission.tags.add(StudentTag.objects.create(school=school, name=f"Group {index}"))
    assert tag_queries() == before


def test_disabled_feature_never_queries_tags(client, tagged_school):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    school, submission, _ = tagged_school
    school.feature_flags = {}
    school.save(update_fields=["feature_flags"])
    with CaptureQueriesContext(connection) as queries:
        response = client.get(url(school, submission, "detail"))
    assert response.status_code == 200
    assert not any('studenttag' in query['sql'] or 'submission_tags' in query['sql'] for query in queries)


def test_empty_picker_has_no_default_tags_or_staff_label(client, tagged_school):
    school, submission, _ = tagged_school
    page = client.get(url(school, submission, "detail"))
    assert not school.student_tags.exists()
    assert not submission.tags.exists()
    assert b"Staff only" not in page.content
    assert b"Create tag" not in page.content
    assert b"Search or add tag" in page.content


def test_optional_list_column_is_scoped_escaped_and_hidden_by_default(client, tagged_school):
    school, submission, _ = tagged_school
    tag = StudentTag.objects.create(school=school, name="<b>Monday</b>")
    submission.tags.add(tag)
    foreign = StudentTag.objects.create(school=SchoolFactory(), name="Other school secret")
    # Even an invalid cross-school assignment must not leak through the list.
    submission.tags.add(foreign)
    response = client.get(reverse("school_submissions", kwargs={"school_slug":school.slug}))
    assert response.status_code == 200
    assert b'data-col-cb="tags"' in response.content
    assert b'data-col="tags" class="col-hidden"' in response.content
    assert b'tags: false' in response.content
    assert b'&lt;b&gt;Monday&lt;/b&gt;' in response.content
    assert b'Other school secret' not in response.content


def test_list_tag_queries_are_bounded_and_disabled_schools_unchanged(client, tagged_school):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    school, submission, _ = tagged_school
    path = reverse("school_submissions", kwargs={"school_slug":school.slug})
    tag = StudentTag.objects.create(school=school, name="Monday")
    submission.tags.add(tag)

    def capture():
        with CaptureQueriesContext(connection) as queries:
            response = client.get(path)
        assert response.status_code == 200
        return response, sum('studenttag' in q['sql'] or 'submission_tags' in q['sql'] for q in queries)

    _, count = capture()
    assert count == 2  # Assignments prefetch plus shared filter/bulk choices.
    for _ in range(12):
        SubmissionFactory(school=school).tags.add(tag)
    assert capture()[1] == count
    school.feature_flags = {}
    school.save(update_fields=["feature_flags"])
    page, count = capture()
    assert count == 0
    assert b'data-col="tags"' not in page.content
    assert b'data-col-cb="tags"' not in page.content
