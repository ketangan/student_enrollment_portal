import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_tags_migration_preserves_existing_records_and_flags():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    previous = [("core", "0079_draft_application_payment")]
    try:
        executor.migrate(previous)
        apps = executor.loader.project_state(previous).apps
        school = apps.get_model("core", "School").objects.create(
            slug="tags-migration", feature_flags={"broadcast_enabled": True},
        )
        old = apps.get_model("core", "Submission").objects.create(
            school=school, data={"student_name": "Alex"}, status="Enrolled",
        )
        MigrationExecutor(connection).migrate(latest)
        from core.models import School, StudentTag, Submission
        saved = Submission.objects.get(pk=old.pk)
        assert saved.data == old.data and saved.status == old.status
        assert saved.public_id == old.public_id
        assert not saved.tags.exists() and not StudentTag.objects.exists()
        configured = School.objects.get(pk=school.pk)
        assert configured.feature_flags == {"broadcast_enabled": True}
        assert not configured.features.student_tags_enabled
    finally:
        MigrationExecutor(connection).migrate(latest)


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_archive_migration_preserves_tags_assignments_and_flags():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    previous = [("core", "0080_student_tags")]
    try:
        executor.migrate(previous)
        apps = executor.loader.project_state(previous).apps
        school = apps.get_model("core", "School").objects.create(slug="tag-archive-migration", feature_flags={})
        tag = apps.get_model("core", "StudentTag").objects.create(school=school, name="Monday", normalized_name="monday")
        submission = apps.get_model("core", "Submission").objects.create(school=school)
        submission.tags.add(tag)
        MigrationExecutor(connection).migrate(latest)
        from core.models import School, StudentTag, Submission
        saved = StudentTag.objects.get(pk=tag.pk)
        assert saved.name == "Monday" and not saved.is_archived
        assert list(Submission.objects.get(pk=submission.pk).tags.all()) == [saved]
        assert School.objects.get(pk=school.pk).feature_flags == {}
    finally:
        MigrationExecutor(connection).migrate(latest)


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_send_protection_preserves_old_history_and_school_flags():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    previous = [("core", "0081_student_tag_archive")]
    try:
        executor.migrate(previous)
        apps = executor.loader.project_state(previous).apps
        school = apps.get_model("core", "School").objects.create(slug="send-migration", feature_flags={"broadcast_enabled": True})
        bm = apps.get_model("core", "BroadcastMessage").objects.create(school=school, subject="Existing", body="Hello", recipient_count=1, sent_count=1)
        row = apps.get_model("core", "BroadcastRecipient").objects.create(broadcast=bm, email="family@example.invalid", source="submission", status="sent")
        MigrationExecutor(connection).migrate(latest)
        from core.models import BroadcastMessage, BroadcastRecipient, School
        saved = BroadcastMessage.objects.get(pk=bm.pk)
        assert saved.subject == "Existing" and saved.sent_count == 1
        assert saved.send_key is None and saved.delivery_state == "complete"
        assert BroadcastRecipient.objects.get(pk=row.pk).status == "sent"
        assert School.objects.get(pk=school.pk).feature_flags == {"broadcast_enabled": True}
    finally:
        MigrationExecutor(connection).migrate(latest)
