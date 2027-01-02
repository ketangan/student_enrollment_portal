import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


@pytest.mark.migration
@pytest.mark.django_db(transaction=True)
def test_payment_request_schema_round_trip_preserves_existing_orders():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    previous = [("payments", "0020_rollback_writer_defaults")]
    try:
        executor.migrate(previous)
        apps = executor.loader.project_state(latest).apps
        school = apps.get_model("core", "School").objects.create(slug="existing-demo", is_demo=True)
        accounts = apps.get_model("payments", "PaymentAccount").objects
        booking = accounts.create(school=school, reference="acct_booking", scope="platform_demo", enabled=True)
        order = apps.get_model("payments", "PaymentOrder").objects.create(
            school=school, account=booking, purpose="booking", source_key="reference", merchant_reference=booking.reference,
            total_cents=5000, deposit_cents=0, description="Workshop",
        )
        for target in (latest, previous):
            MigrationExecutor(connection).migrate(target)
            existing = apps.get_model("payments", "PaymentOrder").objects.get(pk=order.pk)
            assert existing.total_cents == 5000 and existing.account_id == booking.pk
            assert existing.account.enabled and existing.account.reference == "acct_booking"
            assert accounts.count() == 1
            assert ("payments_paymentrequest" in connection.introspection.table_names()) == (target == latest)
            for model in ("agreement", "authorization", "customer", "invoice", "review"):
                assert ("payments_recurring" + model in connection.introspection.table_names()) == (target == latest)
    finally:
        MigrationExecutor(connection).migrate(latest)
