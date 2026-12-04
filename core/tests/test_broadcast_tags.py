from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.core import signing
from django.urls import reverse

from core.models import BroadcastMessage, School, StudentTag, Submission
from core.views_broadcast import _build_audience, _preview_fingerprint


@pytest.fixture
def audience(db, client):
    school = School.objects.create(slug="tag-audience", feature_flags={"broadcast_enabled": True, "student_tags_enabled": True})
    client.force_login(User.objects.create_superuser("tag-sender", "sender@example.invalid", "password"))
    monday = StudentTag.objects.create(school=school, name="Monday")
    studio = StudentTag.objects.create(school=school, name="Studio")
    students = []
    for name in ("Avery", "Blake", "Cameron"):
        students.append(Submission.objects.create(school=school, data={"student_name": name, "parent_name": name, "contact_email": name.lower() + "@example.invalid"}))
    students[0].tags.add(monday, studio)
    students[1].tags.add(monday)
    students[2].tags.add(studio)
    return school, monday, studio, students


def compose(client, school, tags, **overrides):
    data = {"subject": "Studio update", "body": "Hello {{first_name}}: {{student_names}}", "include_submissions": "on", "sub_tags": [tag.pk for tag in tags]}
    data.update(overrides)
    return client.post(reverse("school_broadcast", args=[school.slug]), data)


@pytest.mark.parametrize("tagged", [False, True])
@pytest.mark.parametrize("shared_email", [False, True])
def test_contact_and_student_identity_are_distinct_without_changing_delivery(audience, client, tagged, shared_email):
    school, monday, _, students = audience
    for student in students[:2]:
        student.data["parent_name"] = "Jordan Learning"
        if shared_email:
            student.data["contact_email"] = "family@example.invalid"
        student.save(update_fields=["data"])
    students[2].delete()
    filters = {"tags": [monday.pk]} if tagged else {}
    recipients, skipped = _build_audience(school, False, True, {}, filters)
    assert skipped == 0
    assert len(recipients) == (1 if shared_email else 2)
    assert {r["name"] for r in recipients} == {"Jordan Learning"}
    assert {frozenset(r["student_names"].split(", ")) for r in recipients} == (
        {frozenset({"Avery", "Blake"})} if shared_email
        else {frozenset({"Avery"}), frozenset({"Blake"})}
    )
    assert all(r["merge_data"]["first_name"] == "Jordan" for r in recipients)
    if not tagged:
        assert all("student_names" not in r["merge_data"] for r in recipients)
    data = {"include_submissions": "1"}
    if tagged:
        data["sub_tags"] = [monday.pk]
    response = client.post(reverse("school_broadcast_audience", args=[school.slug]), data)
    assert response.status_code == 200
    assert response.json()["recipients"] == [
        {key: r[key] for key in ("name", "email", "source", "student_names")} for r in recipients
    ]


def test_preview_distinguishes_contact_email_and_student_and_escapes_names(audience, client):
    school, monday, _, students = audience
    students[0].data["parent_name"] = "Jordan <Learning>"
    students[0].save(update_fields=["data"])
    assert compose(client, school, [monday]).status_code == 302
    response = client.get(reverse("school_broadcast_preview", args=[school.slug]))
    content = response.content.decode()
    assert "Contact: Jordan &lt;Learning&gt;" in content
    assert "Students: Avery" in content
    assert "avery@example.invalid" in content
    assert "Contact: Jordan <Learning>" not in content


def test_broadcast_merge_labels_describe_contact_not_student(audience, client):
    school, *_ = audience
    response = client.get(reverse("school_broadcast", args=[school.slug]))
    labels = {field["token_key"]: field["label"] for field in response.context["merge_pill_fields"]}
    assert labels["first_name"] == "Contact first name"
    assert labels["full_name"] == "Contact full name"
    assert labels["email"] == "Recipient email"


@pytest.mark.parametrize("legacy_mode", [None, "all", "anything"])
def test_selected_tags_always_include_each_matching_student(audience, legacy_mode, django_assert_num_queries):
    school, monday, studio, _ = audience
    with django_assert_num_queries(4):
        recipients, skipped = _build_audience(school, False, True, {}, {"tags": [monday.pk, studio.pk], "tag_match": legacy_mode})
    assert len(recipients) == 3
    assert {r["email"] for r in recipients} == {"avery@example.invalid", "blake@example.invalid", "cameron@example.invalid"}
    assert skipped == 0


def test_program_filter_intersects_tags(audience):
    school, monday, _, _ = audience
    recipients, _ = _build_audience(school, False, True, {}, {"tags": [monday.pk], "programs": ["Nonmatching program"]})
    assert recipients == []


@pytest.mark.parametrize("invalid", ["foreign", "deleted", "malformed", "disabled", "leads", "no_source"])
def test_invalid_filters_fail_closed(audience, client, invalid):
    school, monday, _, _ = audience
    ids = [monday.pk]
    data = {"include_submissions": "1"}
    if invalid == "foreign":
        other = School.objects.create(slug="other-tags")
        ids = [StudentTag.objects.create(school=other, name="Other").pk]
    elif invalid == "deleted":
        monday.delete()
    elif invalid == "malformed":
        ids = ["not-an-id"]
    elif invalid == "disabled":
        school.feature_flags["student_tags_enabled"] = False
        school.save(update_fields=["feature_flags"])
    elif invalid == "leads":
        data["include_leads"] = "1"
    elif invalid == "no_source":
        data.pop("include_submissions")
    data["sub_tags"] = ids
    response = client.post(reverse("school_broadcast_audience", args=[school.slug]), data)
    assert response.status_code == 400
    assert "error" in response.json()


def test_dedup_preserves_matching_students_without_arbitrary_personalization(audience):
    school, monday, _, students = audience
    students[1].data["contact_email"] = students[0].data["contact_email"].upper()
    students[1].save(update_fields=["data"])
    recipients, _ = _build_audience(school, False, True, {}, {"tags": [monday.pk]})
    assert len(recipients) == 1
    merge = recipients[0]["merge_data"]
    assert merge["student_names"] == "Avery, Blake"
    assert merge["first_name"] == "there"
    assert merge["full_name"] == ""
    assert len(merge["_matched_students"]) == 2
    assert merge["email"] == students[0].data["contact_email"]


def test_preview_send_and_immutable_snapshots(audience, client):
    school, monday, _, _ = audience
    assert compose(client, school, [monday]).status_code == 302
    url = reverse("school_broadcast_preview", args=[school.slug])
    preview = client.get(url)
    assert preview.context["recipient_count"] == 2
    token = preview.context["preview_token"]
    with patch("core.views_broadcast.send_admin_message", return_value=True) as send:
        response = client.post(url, {"preview_token": token})
    assert response.status_code == 302
    assert send.call_count == 2
    assert send.call_args_list[0].kwargs["message"] == preview.context["preview_body"]
    message = BroadcastMessage.objects.get()
    assert message.submissions_filter["tag_labels"] == ["Monday"]
    monday.name = "Renamed"
    monday.save()
    message.refresh_from_db()
    assert message.submissions_filter["tag_labels"] == ["Monday"]
    assert message.recipients.first().merge_data["student_names"]
    assert "Monday" in message.audience_label()
    with patch("core.views_broadcast.send_admin_message") as send:
        client.post(url, {"preview_token": token})
    send.assert_not_called()


@pytest.mark.parametrize("change", ["membership", "rename", "delete", "archive", "content", "missing_token", "capability"])
def test_changed_preview_does_not_send(audience, client, change):
    school, monday, _, students = audience
    compose(client, school, [monday])
    url = reverse("school_broadcast_preview", args=[school.slug])
    token = client.get(url).context["preview_token"]
    if change == "membership":
        students[2].tags.add(monday)
    elif change == "rename":
        monday.name = "Tuesday"
        monday.save()
    elif change == "delete":
        monday.delete()
    elif change == "archive":
        monday.is_archived = True
        monday.save()
    elif change == "content":
        session = client.session
        session["broadcast_draft"]["body"] = "Different message"
        session.save()
    elif change == "missing_token":
        token = ""
    elif change == "capability":
        school.feature_flags["student_tags_enabled"] = False
        school.save(update_fields=["feature_flags"])
    with patch("core.views_broadcast.send_admin_message") as send:
        assert client.post(url, {"preview_token": token}).status_code == 302
    send.assert_not_called()
    assert not BroadcastMessage.objects.exists()


def test_drafts_cannot_cross_schools(audience, client):
    school, monday, _, _ = audience
    compose(client, school, [monday])
    other = School.objects.create(slug="other-broadcast", feature_flags={"broadcast_enabled": True})
    response = client.get(reverse("school_broadcast", args=[other.slug]))
    assert response.context["form"]["subject"] == ""
    with patch("core.views_broadcast.send_admin_message") as send:
        response = client.post(reverse("school_broadcast_preview", args=[other.slug]))
    assert response.status_code == 302
    send.assert_not_called()


def test_tag_picker_and_preview_are_escaped(audience, client):
    school, monday, _, _ = audience
    monday.name = '<script>alert("tag")</script>'
    monday.save()
    compose(client, school, [monday], body='<script>alert("body")</script> {{student_names}}')
    response = client.get(reverse("school_broadcast", args=[school.slug]))
    assert '<script>alert("tag")</script>' not in response.content.decode()
    response = client.get(reverse("school_broadcast_preview", args=[school.slug]))
    html = response.content.decode()
    assert '<script>alert("body")</script>' not in html
    assert 'id="bc-preview-recipients" type="application/json"' in html


def test_invalid_compose_preserves_selection(audience, client):
    school, monday, _, _ = audience
    response = compose(client, school, [monday], subject="")
    assert response.status_code == 200
    assert response.context["form"]["sub_tags"] == [str(monday.pk)]


def test_tagged_delivery_uses_existing_mail_service(audience, client, mailoutbox):
    school, monday, _, _ = audience
    compose(client, school, [monday])
    url = reverse("school_broadcast_preview", args=[school.slug])
    preview = client.get(url)
    client.post(url, {"preview_token": preview.context["preview_token"]})
    assert len(mailoutbox) == 2
    assert {message.to[0] for message in mailoutbox} == {"avery@example.invalid", "blake@example.invalid"}
    assert preview.context["preview_body"] in mailoutbox[0].body
    assert "Monday" not in mailoutbox[0].body


def test_disabled_tag_controls_and_unchanged_untagged_audience(audience, client):
    school, _, _, _ = audience
    school.feature_flags["student_tags_enabled"] = False
    school.save(update_fields=["feature_flags"])
    response = client.get(reverse("school_broadcast", args=[school.slug]))
    assert 'id="sec-sub-tags"' not in response.content.decode()
    recipients, skipped = _build_audience(school, False, True, {}, {})
    assert len(recipients) == 3
    assert skipped == 0


def test_invalid_tagged_email_is_skipped(audience):
    school, monday, _, students = audience
    students[0].data["contact_email"] = "not an email"
    students[0].save(update_fields=["data"])
    recipients, skipped = _build_audience(school, False, True, {}, {"tags": [monday.pk]})
    assert len(recipients) == 1
    assert skipped == 1


def test_overlapping_tags_and_shared_email_send_one_copy_per_address(audience, client, mailoutbox):
    school, monday, studio, students = audience
    students[1].data["contact_email"] = "  AVERY@EXAMPLE.INVALID  "
    students[1].save(update_fields=["data"])
    api = client.post(reverse("school_broadcast_audience", args=[school.slug]), {
        "include_submissions": "1", "sub_tags": [monday.pk, studio.pk], "tag_match": "all",
    })
    assert api.json()["count"] == 2
    compose(client, school, [monday, studio], tag_match="all")
    url = reverse("school_broadcast_preview", args=[school.slug])
    preview = client.get(url)
    assert preview.context["recipient_count"] == 2
    assert preview.context["recipients"][0]["merge_data"]["student_names"] == "Avery, Blake"
    assert preview.context["draft"]["submissions_filter"]["tag_match"] == "any"
    client.post(url, {"preview_token": preview.context["preview_token"]})
    assert len(mailoutbox) == 2
    assert {message.to[0] for message in mailoutbox} == {"avery@example.invalid", "cameron@example.invalid"}
    assert "Avery, Blake" in mailoutbox[0].body
    assert BroadcastMessage.objects.get().recipients.count() == 2


def test_matching_control_removed_and_recipient_preview_retained(audience, client):
    school, monday, studio, _ = audience
    compose(client, school, [monday, studio])
    response = client.get(reverse("school_broadcast", args=[school.slug]))
    html = response.content.decode()
    assert 'name="sub_tags"' in html
    assert 'name="tag_match"' not in html
    assert "Match any" not in html and "Match all" not in html
    preview = client.get(reverse("school_broadcast_preview", args=[school.slug]))
    assert preview.context["recipient_count"] == 3
    assert 'id="preview-recipient-select"' in preview.content.decode()
    assert "Tags (any)" not in preview.content.decode()


def test_old_intersection_preview_requires_review_before_wider_send(audience, client):
    school, monday, studio, _ = audience
    compose(client, school, [monday, studio])
    session = client.session
    draft = session["broadcast_draft"]
    draft["submissions_filter"]["tag_match"] = "all"
    session.save()
    recipients, _ = _build_audience(school, False, True, {}, draft["submissions_filter"])
    old_token = signing.dumps(_preview_fingerprint(draft, recipients[:1]), salt="broadcast-tags-preview")
    url = reverse("school_broadcast_preview", args=[school.slug])
    with patch("core.views_broadcast.send_admin_message") as send:
        response = client.post(url, {"preview_token": old_token})
    assert response.status_code == 302
    send.assert_not_called()
    assert client.get(url).context["recipient_count"] == 3
