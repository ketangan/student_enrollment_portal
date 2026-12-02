import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_payment_tracking_migration_preserves_existing_drafts():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    previous = [("core", "0078_alter_schoolemailtemplate_booking_event")]
    try:
        executor.migrate(previous)
        apps = executor.loader.project_state(previous).apps
        school = apps.get_model("core", "School").objects.create(slug="payment-migration")
        OldDraft = apps.get_model("core", "DraftSubmission")
        draft = OldDraft.objects.create(school=school, data={"student_first_name": "Ada"})
        another = OldDraft.objects.create(school=school, data={"student_first_name": "Other"})
        MigrationExecutor(connection).migrate(latest)
        from core.models import DraftSubmission
        saved = DraftSubmission.objects.get(pk=draft.pk)
        assert saved.token == draft.token and saved.data == draft.data
        assert saved.submitted_at is None and saved.payment_quote == {}
        assert saved.payment_intent_id is None
        assert DraftSubmission.objects.get(pk=another.pk).payment_intent_id is None
    finally:
        MigrationExecutor(connection).migrate(latest)
