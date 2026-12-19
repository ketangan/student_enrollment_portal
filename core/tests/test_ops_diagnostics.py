from unittest.mock import Mock, patch

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import AdminAuditLog, OpsIncident
from core.tests.factories import SchoolAdminMembershipFactory, SchoolFactory, UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def provider(settings):
    settings.ANTHROPIC_API_KEY = "synthetic"
    with patch("anthropic.Anthropic") as fake:
        fake.return_value.messages.create.return_value.content = [Mock(text="Synthetic result")]
        yield fake


@pytest.fixture
def operator(client):
    client.force_login(UserFactory(is_staff=True, is_superuser=True))


def post(client, **data):
    return client.post(reverse("ops_diagnostics"), {
        "input_text": "Operator input", "extra_instructions": "Extra guidance", **data,
    })


def test_selected_school_only_even_with_shared_staff(client, operator, provider):
    staff = UserFactory()
    first, second = SchoolFactory(), SchoolFactory()
    for school, marker in [(first, "First"), (second, "Second")]:
        SchoolAdminMembershipFactory(school=school, user=staff)
        OpsIncident.objects.create(affected_school=school, title=f"{marker} incident",
                                   occurred_at=timezone.now(), affected_user=staff)
        AdminAuditLog.objects.create(actor=staff, model_label="core.school", object_id=str(school.pk),
                                     action="change", extra={"name": f"{marker.lower()}_change"})
    # Filter before applying the recent-history limit. A shared actor is not a school.
    for _ in range(8):
        OpsIncident.objects.create(title="Unassigned", occurred_at=timezone.now(), affected_user=staff)
    AdminAuditLog.objects.create(actor=staff, model_label="core.submission", object_id=str(first.pk),
                                 action="change", extra={"name": "other_record"})
    create = provider.return_value.messages.create
    for school, own, other in [(first, "First", "Second"), (second, "Second", "First")]:
        response = post(client, affected_school=school.pk)
        assert response.context["result"] == "Synthetic result"
        prompt = create.call_args.kwargs["messages"][0]["content"]
        assert f"{own} incident" in prompt and f"{own} Change" in prompt
        assert "Operator input" in prompt and "Extra guidance" in prompt
        assert other not in prompt and "Unassigned" not in prompt and "Other Record" not in prompt
        assert [incident.title for incident in response.context["recent_incidents"]] == [f"{own} incident"]
    assert create.call_count == 2


@pytest.mark.parametrize("selection", [{}, {"affected_school": ""}])
def test_no_selection_sends_only_pasted_text(client, operator, provider, selection):
    OpsIncident.objects.create(title="Unassigned", occurred_at=timezone.now())
    response = post(client, **selection)
    assert response.status_code == 200
    create = provider.return_value.messages.create
    create.assert_called_once()
    assert create.call_args.kwargs["messages"] == [{"role": "user", "content": "Operator input"}]


def test_refused_or_ambiguous_selection_makes_no_request(client, operator, provider, settings):
    settings.PORTAL_DEPLOYMENT_ENV = "demo"
    first, second = SchoolFactory(is_demo=True), SchoolFactory(is_demo=True)
    outside = SchoolFactory(is_demo=False)
    for value in (outside.pk, "unknown", "9" * 80, [first.pk, second.pk], [first.pk, ""]):
        response = post(client, affected_school=value)
        assert response.status_code == 200 and response.context["error"]
        assert not response.context["recent_incidents"]
    provider.assert_not_called()


@pytest.mark.parametrize("deployment", ["demo", "shared"])
def test_audit_context_keeps_environment_boundary(client, operator, provider, settings, deployment):
    settings.PORTAL_DEPLOYMENT_ENV = deployment
    school = SchoolFactory(is_demo=True)
    # Normal save infers the environment, unlike historical unclassified rows.
    AdminAuditLog.objects.bulk_create([
        AdminAuditLog(model_label="core.school", object_id=str(school.pk), action="change",
                      environment=environment, extra={"name": environment})
        for environment in ("demo", "production", "unknown")
    ])
    post(client, affected_school=school.pk)
    prompt = provider.return_value.messages.create.call_args.kwargs["messages"][0]["content"]
    assert "Demo" in prompt and "Production" not in prompt and "Unknown" not in prompt


def test_non_operator_cannot_run_diagnostics(client, provider):
    member = SchoolAdminMembershipFactory()
    client.force_login(member.user)
    assert post(client, affected_school=member.school_id).status_code == 302
    provider.assert_not_called()


def test_missing_key_makes_no_request(client, operator, provider, settings):
    settings.ANTHROPIC_API_KEY = ""
    assert post(client, affected_school=SchoolFactory().pk).context["error"]
    provider.assert_not_called()


def test_provider_error_stays_private(client, operator, provider):
    provider.return_value.messages.create.side_effect = RuntimeError("synthetic-internal-detail")
    response = post(client)
    assert response.status_code == 200 and response.context["error"]
    assert b"synthetic-internal-detail" not in response.content
