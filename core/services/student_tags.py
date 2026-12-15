from django.core.exceptions import ValidationError
from django.db import transaction

from core.admin.audit import log_admin_audit
from core.models import School, StudentTag, Submission
from core.services.portal_environment import school_environment


def _get_or_create_tag(school_id, name):
    candidate = StudentTag(school_id=school_id, name=name)
    candidate.clean()
    tag, created = StudentTag.objects.get_or_create(
        school_id=school_id, normalized_name=candidate.normalized_name,
        defaults={"name": candidate.name},
    )
    if tag.is_archived:
        raise ValidationError("This tag is archived. Restore it in Settings to use it again.", code="archived_tag")
    return tag, created


@transaction.atomic
def manage_tag(*, request, school, operation, name="", expected=None):
    school = School.objects.select_for_update().get(pk=school.pk)
    if not school.features.student_tags_enabled:
        raise ValidationError("Tags are not enabled for this school.")
    if operation == "create":
        tag, created = _get_or_create_tag(school.pk, name)
        if not created:
            raise ValidationError("Already in your tags.", code="duplicate_tag")
        changes = {"name": {"from": None, "to": tag.name}}
    else:
        if operation not in {"rename", "archive", "restore"}:
            raise ValidationError("Choose a valid tag action.")
        if not expected or expected.get("school") != school.pk:
            raise ValidationError("Choose a tag from this school.")
        tag = school.student_tags.filter(pk=expected.get("id")).first()
        if not tag or tag.name != expected.get("name") or tag.is_archived != expected.get("is_archived"):
            raise ValidationError("This tag changed. Reload before trying again.")
        before = {"name": tag.name, "is_archived": tag.is_archived}
        if operation == "rename":
            tag.name = name
            tag.clean()
            if school.student_tags.filter(normalized_name=tag.normalized_name).exclude(pk=tag.pk).exists():
                raise ValidationError("That name belongs to another tag. Choose a different name.")
        else:
            tag.is_archived = operation == "archive"
        changes = {key: {"from": value, "to": getattr(tag, key)}
                   for key, value in before.items() if value != getattr(tag, key)}
        if not changes:
            return tag
        tag.save(update_fields=["name", "is_archived"])
    log_admin_audit(request=request, action="action", actor_type="script" if request is None else "unknown", obj=tag, changes=changes,
                    extra={"name": "student_tag_" + operation, "school_id": school.pk},
                    environment=school_environment(school))
    return tag


def _audit_tags(request, submission, before, after, *, environment="unknown"):
    log_admin_audit(
        request=request, action="action", actor_type="script" if request is None else "unknown", obj=submission,
        changes={"tags": {"from": [tag.name for tag in before], "to": [tag.name for tag in after]}},
        extra={"name": "student_tags_updated"},
        environment=environment,
    )


@transaction.atomic
def update_submission_tags(*, request, submission, selected=(), expected=None, new_name="", remove_id=None):
    # Serialize edits and tag creation in one school, without touching student data.
    school = School.objects.select_for_update().get(pk=submission.school_id)
    if not school.features.student_tags_enabled:
        raise ValidationError("Tags are not enabled for this school.")
    submission = Submission.objects.select_for_update().get(pk=submission.pk, school_id=submission.school_id)
    before = list(submission.tags.all())
    before_ids = {tag.pk for tag in before}
    if remove_id is not None:
        after = [tag for tag in before if tag.pk != remove_id]
    else:
        if sorted(before_ids) != expected:
            raise ValidationError("Tags changed since you opened this page. Reload before applying your changes.")
        after = list(selected)
        if any(tag.school_id != submission.school_id for tag in after):
            raise ValidationError("Choose tags from this school only.")
        selected_ids = {tag.pk for tag in after}
        after = list(school.student_tags.filter(pk__in=selected_ids))
        if len(after) != len(selected_ids) or any(tag.is_archived and tag.pk not in before_ids for tag in after):
            raise ValidationError("Tags changed. Reload before applying your changes.")
        if new_name:
            tag, _ = _get_or_create_tag(submission.school_id, new_name)
            if tag.pk not in {item.pk for item in after}:
                after.append(tag)
    if before_ids == {tag.pk for tag in after}:
        return
    submission.tags.set(after)
    _audit_tags(request, submission, before, after)


@transaction.atomic
def bulk_update_submission_tags(*, request, school, submission_ids, selected, operation):
    if operation not in {"add", "remove"}:
        raise ValidationError("Choose Add tags or Remove tags.")
    if not 1 <= len(submission_ids) <= 200 or any(
        not str(pk).isascii() or not str(pk).isdigit() or len(str(pk)) > 18
        for pk in submission_ids
    ):
        raise ValidationError("Select between 1 and 200 valid submissions.")
    ids = {int(pk) for pk in submission_ids}
    selected = list(selected)
    if not selected or any(tag.school_id != school.pk for tag in selected):
        raise ValidationError("Choose at least one tag from this school.")

    # Use the same lock as individual edits; read current assignments after locking.
    locked_school = School.objects.select_for_update().get(pk=school.pk)
    if not locked_school.features.student_tags_enabled:
        raise ValidationError("Tags are not enabled for this school.")
    tag_ids = {tag.pk for tag in selected}
    selected = list(school.student_tags.filter(pk__in=tag_ids, is_archived=False))
    if len(selected) != len(tag_ids):
        raise ValidationError("Tags changed. Reload and try again.")
    submissions = list(Submission.objects.select_for_update().filter(
        school=school, pk__in=ids,
    ).prefetch_related("tags"))
    if len(submissions) != len(ids):
        raise ValidationError("Some submissions are unavailable. Reload and try again.")

    through = Submission.tags.through
    additions, changed = [], []
    for submission in submissions:
        submission.school = locked_school
        before = list(submission.tags.all())
        before_ids = {tag.pk for tag in before}
        if operation == "add":
            missing = [tag for tag in selected if tag.pk not in before_ids]
            after = before + missing
            additions.extend(through(submission_id=submission.pk, studenttag_id=tag.pk) for tag in missing)
        else:
            after = [tag for tag in before if tag.pk not in tag_ids]
        if before_ids != {tag.pk for tag in after}:
            changed.append((submission, before, after))

    if additions:
        through.objects.bulk_create(additions)
    if operation == "remove" and changed:
        through.objects.filter(submission_id__in=ids, studenttag_id__in=tag_ids).delete()
    for submission, before, after in changed:
        _audit_tags(request, submission, before, after, environment=school_environment(locked_school))
    return len(changed)
