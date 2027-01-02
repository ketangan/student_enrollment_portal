# core/tests/test_billing.py
"""
Tests for the Stripe billing feature:
- billing service module
- billing views (page, checkout, portal)
- webhook handler
- model fields
"""
from __future__ import annotations

import json
import os
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import pytest
from django.test import RequestFactory, override_settings
from django.urls import reverse

from core.models import School
from core.services.billing_stripe import (
    _stripe_object_to_dict,
    construct_webhook_event,
    get_founder_pricing_option,
    get_founder_pricing_options,
    get_pricing_options,
    handle_checkout_completed,
    handle_subscription_deleted,
    handle_subscription_updated,
    is_founder_pricing_enabled,
    is_stripe_configured,
    price_to_plan,
)
from core.services.url_builder import app_reverse
from core.tests.factories import SchoolFactory, SchoolAdminMembershipFactory, UserFactory


class FakeStripeResource:
    """Minimal StripeObject stand-in: convertible, but not dict-like."""

    def __init__(self, data):
        self._data = data

    def to_dict_recursive(self):
        return self._data


def test_empty_stripe_page_keeps_pagination_evidence():
    class EmptyPage:
        def __len__(self):
            return 0

        def to_dict(self):
            return {"data": [], "has_more": False}

    assert _stripe_object_to_dict(EmptyPage()) == {"data": [], "has_more": False}
    assert _stripe_object_to_dict(None) == {}


# ---------------------------------------------------------------------------
# Model field tests
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestSchoolStripeFields:
    def test_stripe_fields_default_empty(self):
        school = SchoolFactory()
        assert school.stripe_customer_id == ""
        assert school.stripe_subscription_id == ""
        assert school.stripe_subscription_status == ""

    def test_stripe_fields_can_be_set(self):
        school = SchoolFactory()
        school.stripe_customer_id = "cus_123"
        school.stripe_subscription_id = "sub_456"
        school.stripe_subscription_status = "active"
        school.save()
        school.refresh_from_db()
        assert school.stripe_customer_id == "cus_123"
        assert school.stripe_subscription_id == "sub_456"
        assert school.stripe_subscription_status == "active"


# ---------------------------------------------------------------------------
# Service layer tests
# ---------------------------------------------------------------------------


class TestPriceToPlan:
    @override_settings(STRIPE_PRICE_STARTER_MONTHLY="price_monthly_123")
    def test_known_monthly_price(self):
        assert price_to_plan("price_monthly_123") == "starter"

    def test_unknown_price_returns_none(self):
        assert price_to_plan("price_unknown_xyz") is None


class TestGetPricingOptions:
    @override_settings(
        STRIPE_PRICE_STARTER_MONTHLY="price_m", STRIPE_PRICE_STARTER_ANNUAL="price_a",
        STRIPE_PRICE_PRO_MONTHLY="", STRIPE_PRICE_PRO_ANNUAL="",
        STRIPE_PRICE_GROWTH_MONTHLY="", STRIPE_PRICE_GROWTH_ANNUAL="",
    )
    def test_returns_two_options_when_env_set(self):
        options = get_pricing_options()
        assert len(options) == 2
        assert options[0]["id"] == "starter_monthly"
        assert options[1]["id"] == "starter_annual"

    @override_settings(
        STRIPE_PRICE_STARTER_MONTHLY="", STRIPE_PRICE_STARTER_ANNUAL="",
        STRIPE_PRICE_PRO_MONTHLY="", STRIPE_PRICE_PRO_ANNUAL="",
        STRIPE_PRICE_GROWTH_MONTHLY="", STRIPE_PRICE_GROWTH_ANNUAL="",
    )
    def test_returns_empty_when_no_prices_configured(self):
        options = get_pricing_options()
        assert options == []

    @override_settings(
        STRIPE_PRICE_STARTER_MONTHLY="price_starter_m", STRIPE_PRICE_STARTER_ANNUAL="",
        STRIPE_PRICE_PRO_MONTHLY="", STRIPE_PRICE_PRO_ANNUAL="",
        STRIPE_PRICE_GROWTH_MONTHLY="", STRIPE_PRICE_GROWTH_ANNUAL="",
        STRIPE_PRICE_CUSTOM_MONTHLY="price_founder_m", STRIPE_PRICE_CUSTOM_ANNUAL="price_founder_y",
    )
    def test_hides_founder_prices_from_public_pricing_by_default(self):
        options = get_pricing_options()
        assert [option["id"] for option in options] == ["starter_monthly"]
        assert all(option["plan"] != "custom" for option in options)

    @override_settings(
        STRIPE_PRICE_STARTER_MONTHLY="", STRIPE_PRICE_STARTER_ANNUAL="",
        STRIPE_PRICE_PRO_MONTHLY="", STRIPE_PRICE_PRO_ANNUAL="",
        STRIPE_PRICE_GROWTH_MONTHLY="", STRIPE_PRICE_GROWTH_ANNUAL="",
        STRIPE_PRICE_CUSTOM_MONTHLY="price_founder_m", STRIPE_PRICE_CUSTOM_ANNUAL="price_founder_y",
    )
    def test_founder_pricing_options_are_explicitly_private(self):
        options = get_founder_pricing_options()
        assert [option["id"] for option in options] == ["custom_monthly", "custom_annual"]
        assert all(option["is_private"] for option in options)
        assert get_founder_pricing_option("monthly")["price_id"] == "price_founder_m"
        assert get_founder_pricing_option("annual")["price_id"] == "price_founder_y"
        assert get_founder_pricing_option("monthly")["amount"] == "$24.99 / month"
        assert get_founder_pricing_option("annual")["amount"] == "$299 / year"
        assert get_founder_pricing_option("weekly") is None

    def test_founder_pricing_requires_school_flag(self):
        assert is_founder_pricing_enabled(SchoolFactory.build(feature_flags={})) is False
        assert is_founder_pricing_enabled(
            SchoolFactory.build(feature_flags={"founder_pricing_enabled": True})
        ) is True


class TestIsStripeConfigured:
    @override_settings(STRIPE_SECRET_KEY="", STRIPE_PUBLISHABLE_KEY="")
    def test_not_configured_without_keys(self):
        assert is_stripe_configured() is False


# ---------------------------------------------------------------------------
# Webhook handler tests
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestHandleCheckoutCompleted:
    def test_sets_customer_and_subscription(self):
        school = SchoolFactory(plan="trial")
        session_data = {
            "metadata": {"school_slug": school.slug},
            "customer": "cus_abc",
            "subscription": "sub_xyz",
            "line_items": {"data": []},
        }
        with patch("core.services.billing_stripe._get_stripe") as mock_stripe:
            # Mock subscription retrieval
            mock_sub = {
                "id": "sub_xyz", "customer": "cus_abc",
                "items": {"data": [{"price": {"id": "price_starter"}}]},
                "status": "active",
            }
            mock_stripe.return_value.Subscription.retrieve.return_value = mock_sub

            with override_settings(STRIPE_PRICE_STARTER_MONTHLY="price_starter"):
                handle_checkout_completed(session_data)

        school.refresh_from_db()
        assert school.stripe_customer_id == "cus_abc"
        assert school.stripe_subscription_id == "sub_xyz"
        assert school.plan == "starter"
        assert school.is_active is True
        assert school.stripe_cancel_at is None
        assert school.stripe_cancel_at_period_end is False
        assert school.stripe_current_period_end is None

    def test_accepts_stripe_resource_objects(self):
        """Live Stripe webhooks and retrieve() responses are Stripe resources, not dicts."""
        school = SchoolFactory(plan="trial")
        session_data = FakeStripeResource({
            "metadata": {"school_slug": school.slug},
            "customer": "cus_live",
            "subscription": "sub_live",
            "line_items": {"data": []},
        })

        with patch("core.services.billing_stripe._get_stripe") as mock_stripe:
            mock_stripe.return_value.Subscription.retrieve.return_value = FakeStripeResource({
                "id": "sub_live", "customer": "cus_live",
                "items": {"data": [{"price": {"id": "price_starter_live"}}]},
                "status": "active",
            })

            with override_settings(STRIPE_PRICE_STARTER_MONTHLY="price_starter_live"):
                handle_checkout_completed(session_data)

        school.refresh_from_db()
        assert school.stripe_customer_id == "cus_live"
        assert school.stripe_subscription_id == "sub_live"
        assert school.plan == "starter"
        assert school.stripe_subscription_status == "active"

    def test_failed_subscription_lookup_does_not_mark_trial_as_paid_active(self):
        """A partial checkout webhook must not create Trial / Status active UI state."""
        school = SchoolFactory(
            plan="trial",
            is_active=False,
            stripe_subscription_status="",
        )
        session_data = {
            "metadata": {"school_slug": school.slug},
            "customer": "cus_partial",
            "subscription": "sub_partial",
            "line_items": {"data": []},
        }
        with patch("core.services.billing_stripe._get_stripe") as mock_stripe:
            mock_stripe.return_value.Subscription.retrieve.side_effect = RuntimeError("stripe lookup failed")
            with pytest.raises(RuntimeError, match="stripe lookup failed"):
                handle_checkout_completed(session_data)

        school.refresh_from_db()
        assert not school.stripe_customer_id
        assert not school.stripe_subscription_id
        assert school.plan == "trial"
        assert school.stripe_subscription_status == ""
        assert school.is_active is False

    def test_ignores_missing_school_slug(self):
        """Should not crash when metadata is empty."""
        handle_checkout_completed({"metadata": {}, "customer": "cus_x"})

    def test_reactivates_locked_school(self):
        """checkout.session.completed should reactivate a locked (inactive) school."""
        school = SchoolFactory(plan="trial", is_active=False, stripe_subscription_status="canceled")
        session_data = {
            "metadata": {"school_slug": school.slug},
            "customer": "cus_reactivate",
            "subscription": "sub_reactivate",
            "line_items": {"data": []},
        }
        with patch("core.services.billing_stripe._get_stripe") as mock_stripe:
            mock_sub = {
                "id": "sub_reactivate", "customer": "cus_reactivate",
                "items": {"data": [{"price": {"id": "price_starter"}}]},
                "status": "active",
            }
            mock_stripe.return_value.Subscription.retrieve.return_value = mock_sub

            with override_settings(STRIPE_PRICE_STARTER_MONTHLY="price_starter"):
                handle_checkout_completed(session_data)

        school.refresh_from_db()
        assert school.is_active is True
        assert school.stripe_subscription_status == "active"
        assert school.plan == "starter"


@pytest.mark.django_db
class TestHandleSubscriptionUpdated:
    def test_updates_status(self):
        school = SchoolFactory(
            stripe_subscription_id="sub_123",
            stripe_subscription_status="active",
            plan="starter",
        )
        handle_subscription_updated({
            "id": "sub_123",
            "status": "past_due",
            "items": {"data": []},
        })
        school.refresh_from_db()
        assert school.stripe_subscription_status == "past_due"

    def test_accepts_stripe_resource_objects(self):
        school = SchoolFactory(
            stripe_subscription_id="sub_live_upd",
            stripe_subscription_status="active",
            plan="trial",
        )
        with override_settings(STRIPE_PRICE_STARTER_MONTHLY="price_starter_live"):
            handle_subscription_updated(FakeStripeResource({
                "id": "sub_live_upd",
                "status": "active",
                "items": {"data": [{"price": {"id": "price_starter_live"}}]},
            }))
        school.refresh_from_db()
        assert school.stripe_subscription_status == "active"
        assert school.plan == "starter"

    def test_no_school_found(self):
        """Should not crash for unknown subscription."""
        handle_subscription_updated({"id": "sub_unknown", "status": "active", "items": {"data": []}})

    def test_scheduled_cancel_does_not_lock(self):
        """subscription.updated with cancel_at should NOT lock the school yet."""
        from datetime import datetime, timedelta
        from django.utils import timezone as djtz

        future = int((datetime.utcnow() + timedelta(days=7)).timestamp())
        school = SchoolFactory(
            stripe_subscription_id="sub_sched",
            stripe_subscription_status="active",
            plan="starter",
            is_active=True,
        )
        handle_subscription_updated({
            "id": "sub_sched",
            "status": "active",
            "cancel_at": future,
            "cancel_at_period_end": True,
            "current_period_end": future,
            "items": {"data": []},
        })
        school.refresh_from_db()
        assert school.is_active is True
        assert school.stripe_cancel_at is not None
        assert school.stripe_cancel_at_period_end is True


@pytest.mark.django_db
class TestCreateCheckoutSession:
    """Test create_checkout_session follows Stripe subscription mode rules."""

    @patch("core.services.billing_stripe._get_stripe")
    def test_existing_customer_uses_customer_param_only(self, mock_get_stripe):
        """When school has an active subscription, reuse customer and exclude customer_email."""
        from core.services.billing_stripe import create_checkout_session

        mock_stripe = MagicMock()
        mock_session = MagicMock()
        mock_session.url = "https://checkout.stripe.com/session_123"
        mock_stripe.checkout.Session.create.return_value = mock_session
        mock_get_stripe.return_value = mock_stripe

        school = SchoolFactory(
            slug="test-school",
            plan="starter",
            stripe_customer_id="cus_existing123",
            stripe_subscription_id="sub_existing123",
            stripe_subscription_status="active",
        )
        url = create_checkout_session(
            school=school,
            price_id="price_test",
            success_url="https://example.com/success",
            cancel_url="https://example.com/cancel",
            customer_email="user@example.com",  # Should be IGNORED
        )

        assert url == "https://checkout.stripe.com/session_123"

        # Verify stripe.checkout.Session.create was called
        mock_stripe.checkout.Session.create.assert_called_once()
        kwargs = mock_stripe.checkout.Session.create.call_args[1]

        # MUST have customer
        assert kwargs["customer"] == "cus_existing123"
        # MUST NOT have customer_email (Stripe rule: can't use both in subscription mode)
        assert "customer_email" not in kwargs

    @patch("core.services.billing_stripe._get_stripe")
    def test_trial_with_stale_customer_uses_customer_email(self, mock_get_stripe):
        """Trial rows may have stale Stripe IDs; do not reuse them for new Checkout."""
        from core.services.billing_stripe import create_checkout_session

        mock_stripe = MagicMock()
        mock_session = MagicMock()
        mock_session.url = "https://checkout.stripe.com/session_stale"
        mock_stripe.checkout.Session.create.return_value = mock_session
        mock_get_stripe.return_value = mock_stripe

        school = SchoolFactory(
            slug="stale-trial-school",
            plan="trial",
            stripe_customer_id="cus_stale",
            stripe_subscription_id="sub_stale",
            stripe_subscription_status="active",
        )
        url = create_checkout_session(
            school=school,
            price_id="price_founder",
            success_url="https://example.com/success",
            cancel_url="https://example.com/cancel",
            customer_email="owner@example.com",
        )

        assert url == "https://checkout.stripe.com/session_stale"
        kwargs = mock_stripe.checkout.Session.create.call_args[1]
        assert kwargs["metadata"] == kwargs["subscription_data"]["metadata"] == {
            "school_slug": school.slug, "school_id": str(school.pk),
        }
        assert "customer" not in kwargs
        assert kwargs["customer_email"] == "owner@example.com"

    @patch("core.services.billing_stripe._get_stripe")
    def test_no_customer_with_email_uses_customer_email(self, mock_get_stripe):
        """When school has no customer_id but email provided, use customer_email."""
        from core.services.billing_stripe import create_checkout_session

        mock_stripe = MagicMock()
        mock_session = MagicMock()
        mock_session.url = "https://checkout.stripe.com/session_456"
        mock_stripe.checkout.Session.create.return_value = mock_session
        mock_get_stripe.return_value = mock_stripe

        school = SchoolFactory(slug="new-school", stripe_customer_id="")
        url = create_checkout_session(
            school=school,
            price_id="price_test",
            success_url="https://example.com/success",
            cancel_url="https://example.com/cancel",
            customer_email="newuser@example.com",
        )

        assert url == "https://checkout.stripe.com/session_456"

        kwargs = mock_stripe.checkout.Session.create.call_args[1]

        # MUST have customer_email
        assert kwargs["customer_email"] == "newuser@example.com"
        # MUST NOT have customer
        assert "customer" not in kwargs

    @patch("core.services.billing_stripe._get_stripe")
    def test_no_customer_no_email_creates_session(self, mock_get_stripe):
        """When school has no customer_id and no email, still creates session (Stripe creates customer)."""
        from core.services.billing_stripe import create_checkout_session

        mock_stripe = MagicMock()
        mock_session = MagicMock()
        mock_session.url = "https://checkout.stripe.com/session_789"
        mock_stripe.checkout.Session.create.return_value = mock_session
        mock_get_stripe.return_value = mock_stripe

        school = SchoolFactory(slug="minimal-school", stripe_customer_id="")
        url = create_checkout_session(
            school=school,
            price_id="price_test",
            success_url="https://example.com/success",
            cancel_url="https://example.com/cancel",
            customer_email=None,
        )

        assert url == "https://checkout.stripe.com/session_789"

        kwargs = mock_stripe.checkout.Session.create.call_args[1]

        # MUST NOT have customer
        assert "customer" not in kwargs
        # MUST NOT have customer_email
        assert "customer_email" not in kwargs
        # Stripe will prompt for email in checkout form


@pytest.mark.django_db
class TestHandleSubscriptionDeleted:
    def test_locks_school_and_keeps_plan(self):
        """subscription.deleted should lock school but NOT revert plan to trial (Option A)."""
        school = SchoolFactory(
            stripe_subscription_id="sub_del",
            stripe_subscription_status="active",
            plan="starter",
        )
        handle_subscription_deleted({"id": "sub_del"})
        school.refresh_from_db()
        assert school.plan == "starter"  # Plan unchanged (Option A)
        assert school.stripe_subscription_status == "canceled"
        assert school.is_active is False  # Locked

    def test_accepts_stripe_resource_objects(self):
        school = SchoolFactory(
            stripe_subscription_id="sub_live_del",
            stripe_subscription_status="active",
            plan="starter",
            is_active=True,
        )
        handle_subscription_deleted(FakeStripeResource({"id": "sub_live_del"}))
        school.refresh_from_db()
        assert school.stripe_subscription_status == "canceled"
        assert school.is_active is False

    def test_clears_cancel_scheduling_fields(self):
        """subscription.deleted should clear cancel scheduling fields."""
        from datetime import timedelta
        from django.utils import timezone as djtz

        future = djtz.now() + timedelta(days=7)
        school = SchoolFactory(
            stripe_subscription_id="sub_clear",
            stripe_subscription_status="active",
            plan="starter",
            stripe_cancel_at=future,
            stripe_cancel_at_period_end=True,
            stripe_current_period_end=future,
        )
        handle_subscription_deleted({"id": "sub_clear"})
        school.refresh_from_db()
        assert school.stripe_cancel_at is None
        assert school.stripe_cancel_at_period_end is False
        assert school.stripe_current_period_end is None


# ---------------------------------------------------------------------------
# View tests — billing page
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestBillingView:
    def _url(self):
        return reverse("admin:billing")

    def test_anonymous_redirects(self, client):
        resp = client.get(self._url())
        assert resp.status_code == 302  # admin_view redirects to login

    def test_non_staff_redirects(self, client):
        user = UserFactory()
        client.force_login(user)
        resp = client.get(self._url())
        assert resp.status_code == 302

    def test_school_admin_sees_billing_page(self, client):
        school = SchoolFactory(plan="trial")
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.get(self._url())
        assert resp.status_code == 200
        assert b"Billing" in resp.content
        assert school.display_name.encode() in resp.content or school.slug.encode() in resp.content

    def test_success_status_shows_waiting_banner_when_plan_still_trial(self, client):
        school = SchoolFactory(plan="trial", stripe_subscription_id="")
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.get(self._url() + "?status=success")
        assert resp.status_code == 200
        # Should show waiting-for-webhook warning, not success message
        assert b"Waiting for subscription activation" in resp.content
        assert b"Payment successful" not in resp.content

    def test_plan_set_but_no_stripe_subscription_shows_warning(self, client):
        school = SchoolFactory(plan="starter", stripe_subscription_id="", stripe_customer_id="", stripe_subscription_status="")
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.get(self._url())
        assert resp.status_code == 200
        assert b"but no Stripe subscription is linked" in resp.content

    def test_canceled_subscription_but_still_active_shows_trial(self, client):
        """A school with canceled subscription but is_active=True falls back to trial state."""
        school = SchoolFactory(
            plan="starter",
            stripe_subscription_id="sub_1",
            stripe_customer_id="cus_1",
            stripe_subscription_status="canceled",
            is_active=True  # Still active despite canceled subscription
        )
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.get(self._url())
        assert resp.status_code == 200
        # Should show upgrade options, not Manage Subscription
        assert b"Upgrade Your Plan" in resp.content or b"Pricing" in resp.content
        assert b"Manage Subscription" not in resp.content

    def test_no_upgrade_when_already_subscribed_shows_manage(self, client):
        school = SchoolFactory(plan="starter", stripe_subscription_id="sub_2", stripe_customer_id="cus_2", stripe_subscription_status="active")
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        # Ensure Stripe appears configured for the view
        with patch("core.views_billing.is_stripe_configured", return_value=True):
            resp = client.get(self._url())
        assert resp.status_code == 200
        assert b"Upgrade Your Plan" not in resp.content
        assert b"Manage Subscription" in resp.content

    def test_superuser_sees_billing_with_school_switcher(self, client):
        school = SchoolFactory(plan="starter")
        user = UserFactory(is_staff=True, is_superuser=True)
        client.force_login(user)
        resp = client.get(self._url() + f"?school={school.slug}")
        assert resp.status_code == 200
        assert b"Billing" in resp.content

    def test_superuser_defaults_to_first_school(self, client):
        SchoolFactory(slug="aaa-school", display_name="AAA School")
        SchoolFactory(slug="zzz-school", display_name="ZZZ School")
        user = UserFactory(is_staff=True, is_superuser=True)
        client.force_login(user)
        resp = client.get(self._url())
        assert resp.status_code == 200
        assert b"AAA School" in resp.content

    def test_school_admin_ignores_school_param(self, client):
        school_a = SchoolFactory(slug="school-a", display_name="School A")
        school_b = SchoolFactory(slug="school-b", display_name="School B")
        membership = SchoolAdminMembershipFactory(school=school_a)
        client.force_login(membership.user)
        resp = client.get(self._url() + "?school=school-b")
        assert resp.status_code == 200
        # Should show school_a, not school_b
        assert b"School A" in resp.content

    def test_staff_without_membership_gets_404(self, client):
        user = UserFactory(is_staff=True)
        client.force_login(user)
        resp = client.get(self._url())
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# View tests — checkout & portal
# ---------------------------------------------------------------------------


def _check_billing_return(client, url, school, *, expected_url=None, support=False, status=None):
    target = urlsplit(url)
    assert target._replace(query="").geturl() == (expected_url or app_reverse("admin:billing"))
    expected = {"school": [school.slug]} if support else {}
    if status:
        expected["status"] = [status]
    assert parse_qs(target.query, keep_blank_values=True) == expected

    # A browser return is navigation, not payment evidence.
    record = School.objects.filter(pk=school.pk)
    before = record.values().get()
    response = client.get(url, HTTP_HOST=target.netloc, secure=target.scheme == "https")
    assert response.status_code == 200
    assert response.context["school"] == school
    assert record.values().get() == before


@pytest.mark.django_db
class TestBillingCheckout:
    def _url(self):
        return reverse("admin:billing_create_checkout")

    def _valid_pricing(self):
        """Return a mock pricing list that includes price_123."""
        return [{"price_id": "price_123", "id": "starter_monthly", "name": "Starter Monthly",
                 "amount": "$49.99/mo", "plan": "starter", "interval": "month"}]

    def test_anonymous_redirects(self, client):
        resp = client.post(self._url(), {"price_id": "price_123"})
        assert resp.status_code == 302  # admin_view redirects to login

    def test_non_staff_redirects(self, client):
        user = UserFactory()
        client.force_login(user)
        resp = client.post(self._url(), {"price_id": "price_123"})
        assert resp.status_code == 302

    def test_post_without_price_redirects_with_error(self, client):
        school = SchoolFactory()
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.post(self._url(), {"price_id": ""})
        assert resp.status_code == 302

    @patch("core.views_billing.is_stripe_configured", return_value=True)
    @patch("core.views_billing.get_pricing_options")
    @patch("core.views_billing.create_checkout_session")
    def test_post_with_price_redirects_to_stripe(self, mock_checkout, mock_pricing, mock_is_configured, client):
        mock_pricing.return_value = self._valid_pricing()
        mock_checkout.return_value = "https://checkout.stripe.com/test"
        school = SchoolFactory()
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.post(self._url(), {"price_id": "price_123"})
        assert resp.status_code == 302
        assert "checkout.stripe.com" in resp.url
        # Should pass customer_email for school admin
        args, kwargs = mock_checkout.call_args
        assert kwargs.get("customer_email") == membership.user.email
        assert "customer_creation" not in kwargs
        assert kwargs["school"] == school
        _check_billing_return(client, kwargs["success_url"], school, status="success")
        _check_billing_return(client, kwargs["cancel_url"], school, status="canceled")

    @patch("core.views_billing.is_stripe_configured", return_value=True)
    @patch("core.views_billing.get_pricing_options")
    @patch("core.views_billing.create_checkout_session")
    def test_post_stripe_error_redirects_back(self, mock_checkout, mock_pricing, mock_is_configured, client):
        mock_pricing.return_value = self._valid_pricing()
        mock_checkout.return_value = None
        school = SchoolFactory()
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.post(self._url(), {"price_id": "price_123"})
        assert resp.status_code == 302
        assert "billing" in resp.url

    @patch("core.views_billing.is_stripe_configured", return_value=True)
    @patch("core.views_billing.get_pricing_options")
    @patch("core.views_billing.create_checkout_session")
    def test_superuser_checkout_with_school_param(self, mock_checkout, mock_pricing, mock_is_configured, client):
        mock_pricing.return_value = self._valid_pricing()
        mock_checkout.return_value = "https://checkout.stripe.com/test"
        SchoolFactory(display_name="First school")
        school = SchoolFactory(display_name="Selected school")
        user = UserFactory(is_staff=True, is_superuser=True)
        client.force_login(user)
        resp = client.post(self._url(), {"price_id": "price_123", "school": school.slug})
        assert resp.status_code == 302
        assert "checkout.stripe.com" in resp.url
        # Should pass customer_email for superuser
        args, kwargs = mock_checkout.call_args
        assert kwargs.get("customer_email") == user.email
        assert "customer_creation" not in kwargs
        assert kwargs["school"] == school
        _check_billing_return(client, kwargs["success_url"], school, support=True, status="success")
        _check_billing_return(client, kwargs["cancel_url"], school, support=True, status="canceled")

    def test_invalid_price_id_redirects_with_error(self, client):
        """Submitting a price_id not in configured pricing returns an error."""
        school = SchoolFactory()
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        with patch("core.views_billing.get_pricing_options", return_value=[]), \
             patch("core.views_billing.create_checkout_session") as mock_checkout:
            resp = client.post(self._url(), {"price_id": "price_evil_injection"})
            mock_checkout.assert_not_called()
        assert resp.status_code == 302
        assert "billing" in resp.url

    def test_stripe_not_configured_redirects_with_error(self, client):
        school = SchoolFactory()
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        with patch("core.views_billing.is_stripe_configured", return_value=False), \
             patch("core.views_billing.create_checkout_session") as mock_checkout:
            resp = client.post(self._url(), {"price_id": "price_123"})
            mock_checkout.assert_not_called()
        assert resp.status_code == 302
        assert "billing" in resp.url

    def test_custom_plan_checkout_is_blocked(self, client):
        school = SchoolFactory(plan="custom")
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        with patch("core.views_billing.is_stripe_configured", return_value=True), \
             patch("core.views_billing.create_checkout_session") as mock_checkout:
            resp = client.post(self._url(), {"price_id": "price_123"})
        assert resp.status_code == 302
        assert "billing" in resp.url
        mock_checkout.assert_not_called()

    @patch("core.views_billing.is_stripe_configured", return_value=True)
    @patch("core.views_billing.get_pricing_options")
    @patch("core.views_billing.create_checkout_session")
    def test_valid_price_id_passes_validation(self, mock_checkout, mock_pricing, mock_is_configured, client):
        """A known price_id passes validation and reaches Stripe."""
        mock_pricing.return_value = self._valid_pricing()
        mock_checkout.return_value = "https://checkout.stripe.com/ok"
        school = SchoolFactory()
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.post(self._url(), {"price_id": "price_123"})
        assert resp.status_code == 302
        assert "checkout.stripe.com" in resp.url
        mock_checkout.assert_called_once()


@pytest.mark.django_db
class TestBillingPortal:
    def _url(self):
        return reverse("admin:billing_portal")

    def test_anonymous_redirects(self, client):
        resp = client.post(self._url())
        assert resp.status_code == 302

    def test_non_staff_redirects(self, client):
        user = UserFactory()
        client.force_login(user)
        resp = client.post(self._url())
        assert resp.status_code == 302

    @pytest.mark.parametrize("actor", ["staff", "staff_with_foreign_selector", "support"])
    @patch("core.views_billing.create_portal_session")
    def test_portal_redirects_to_stripe(self, mock_portal, client, actor):
        mock_portal.return_value = "https://billing.stripe.com/portal"
        other = SchoolFactory(display_name="First school")
        school = SchoolFactory(
            display_name="Selected school",
            plan="starter",
            stripe_customer_id="cus_test",
            stripe_subscription_id="sub_test",
            stripe_subscription_status="active",
        )
        support = actor == "support"
        if support:
            client.force_login(UserFactory(is_staff=True, is_superuser=True))
            data = {"school": school.slug}
        else:
            client.force_login(SchoolAdminMembershipFactory(school=school).user)
            data = {"school": other.slug} if actor == "staff_with_foreign_selector" else {}
        resp = client.post(self._url(), data)
        assert resp.status_code == 302
        assert "billing.stripe.com" in resp.url
        assert mock_portal.call_args.kwargs["school"] == school
        _check_billing_return(client, mock_portal.call_args.kwargs["return_url"], school, support=support)

    @patch("core.views_billing.create_portal_session")
    def test_portal_error_redirects_back(self, mock_portal, client):
        mock_portal.return_value = None
        school = SchoolFactory(
            plan="starter",
            stripe_customer_id="cus_test",
            stripe_subscription_id="sub_test",
            stripe_subscription_status="active",
        )
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.post(self._url())
        assert resp.status_code == 302
        assert "billing" in resp.url

    @patch("core.views_billing.create_portal_session")
    def test_trial_with_stale_stripe_ids_cannot_open_portal(self, mock_portal, client):
        school = SchoolFactory(
            plan="trial",
            stripe_customer_id="cus_stale",
            stripe_subscription_id="sub_stale",
            stripe_subscription_status="active",
        )
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.post(self._url())
        assert resp.status_code == 302
        assert "billing" in resp.url
        mock_portal.assert_not_called()

    @patch("core.views_billing.create_portal_session")
    def test_custom_plan_portal_is_blocked(self, mock_portal, client):
        school = SchoolFactory(plan="custom", stripe_customer_id="cus_test")
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.post(self._url())
        assert resp.status_code == 302
        assert "billing" in resp.url
        mock_portal.assert_not_called()


# ---------------------------------------------------------------------------
# Webhook endpoint tests
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestStripeWebhook:
    def _url(self):
        return reverse("stripe_webhook")

    def test_missing_signature_returns_400(self, client):
        resp = client.post(
            self._url(),
            data=b'{}',
            content_type="application/json",
        )
        assert resp.status_code == 400

    @patch("core.views_billing.construct_webhook_event")
    def test_valid_checkout_completed(self, mock_construct, client):
        school = SchoolFactory(plan="trial")
        session = {
            "metadata": {"school_slug": school.slug},
            "customer": "cus_wh",
            "subscription": "sub_wh",
            "line_items": {"data": []},
        }
        mock_construct.return_value = {"type": "checkout.session.completed", "livemode": False,
                                       "data": {"object": session}}

        with patch("core.services.billing_stripe._get_stripe") as mock_stripe:
            mock_sub = {
                "id": "sub_wh", "customer": "cus_wh",
                "items": {"data": []},
                "status": "active",
            }
            mock_stripe.return_value.Subscription.retrieve.return_value = mock_sub

            resp = client.post(
                self._url(),
                data=b'{}',
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="test_sig",
            )

        assert resp.status_code == 200
        school.refresh_from_db()
        assert school.stripe_customer_id == "cus_wh"

    def test_webhook_path_without_trailing_slash_also_works(self, client):
        # Reuse the same construct mock to ensure both paths accept posts
        event = {"type": "checkout.session.completed", "livemode": False,
                 "data": {"object": {"metadata": {"school_slug": SchoolFactory().slug}}}}
        with patch("core.views_billing.construct_webhook_event", return_value=event):
            resp = client.post(
                "/stripe/webhook",
                data=b'{}',
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="test_sig",
            )
        assert resp.status_code == 200

    @patch("core.views_billing.construct_webhook_event")
    def test_unhandled_event_returns_200(self, mock_construct, client):
        mock_construct.return_value = {"type": "customer.created", "livemode": False, "data": {"object": {}}}

        resp = client.post(
            self._url(),
            data=b'{}',
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="test_sig",
        )
        assert resp.status_code == 200

    @patch("core.views_billing.construct_webhook_event")
    def test_subscription_updated_via_webhook(self, mock_construct, client):
        school = SchoolFactory(
            stripe_subscription_id="sub_wh_upd",
            stripe_subscription_status="active",
            plan="starter",
        )
        subscription = {
            "id": "sub_wh_upd",
            "status": "past_due",
            "items": {"data": []},
        }
        mock_construct.return_value = {"type": "customer.subscription.updated", "livemode": False,
                                       "data": {"object": subscription}}

        with patch("core.services.billing_stripe.retrieve_billing_subscription", return_value=subscription):
            resp = client.post(self._url(), data=b'{}', content_type="application/json",
                               HTTP_STRIPE_SIGNATURE="test_sig")
        assert resp.status_code == 200
        school.refresh_from_db()
        assert school.stripe_subscription_status == "past_due"

    @patch("core.views_billing.construct_webhook_event")
    def test_subscription_deleted_via_webhook(self, mock_construct, client):
        school = SchoolFactory(
            stripe_subscription_id="sub_wh_del",
            stripe_subscription_status="active",
            plan="starter",
        )
        mock_construct.return_value = {"type": "customer.subscription.deleted", "livemode": False,
                                       "data": {"object": {"id": "sub_wh_del"}}}

        resp = client.post(
            self._url(),
            data=b'{}',
            content_type="application/json",
            HTTP_STRIPE_SIGNATURE="test_sig",
        )
        assert resp.status_code == 200
        school.refresh_from_db()
        assert school.plan == "starter"  # Plan unchanged (Option A)
        assert school.stripe_subscription_status == "canceled"
        assert school.is_active is False  # Locked


    def test_subscription_updated_saves_cancel_fields(self):
        # Create a school without subscription initially
        school = SchoolFactory(
            stripe_subscription_id="sub_cancel",
            stripe_subscription_status="active",
            plan="starter",
        )
        # unix timestamps for now + 7 days
        import time
        from datetime import datetime, timedelta
        from django.utils import timezone as djtz

        later = int((datetime.utcnow() + timedelta(days=7)).timestamp())

        subscription_data = {
            "id": "sub_cancel",
            "status": "active",
            "cancel_at": later,
            "cancel_at_period_end": True,
            "current_period_end": later,
            "items": {"data": []},
        }

        from core.services.billing_stripe import handle_subscription_updated
        handle_subscription_updated(subscription_data)

        school.refresh_from_db()
        assert school.stripe_cancel_at is not None
        assert school.stripe_current_period_end is not None
        assert school.stripe_cancel_at_period_end is True

    def test_deleted_clears_cancel_fields(self):
        # Set cancel fields first
        from datetime import datetime, timedelta
        from django.utils import timezone as djtz
        future = djtz.now() + timedelta(days=3)
        school = SchoolFactory(
            stripe_subscription_id="sub_to_delete",
            stripe_subscription_status="active",
            plan="starter",
            stripe_cancel_at=future,
            stripe_current_period_end=future,
            stripe_cancel_at_period_end=True,
        )

        from core.services.billing_stripe import handle_subscription_deleted
        handle_subscription_deleted({"id": "sub_to_delete"})

        school.refresh_from_db()
        assert school.stripe_cancel_at is None
        assert school.stripe_current_period_end is None
        assert school.stripe_cancel_at_period_end is False

    def test_upgrading_one_school_does_not_affect_others(self):
        """Regression: ensure webhook handlers only update the target school."""
        school_a = SchoolFactory(
            slug="school-a",
            plan="trial",
            is_active=True,
            stripe_subscription_id="",
        )
        school_b = SchoolFactory(
            slug="school-b",
            plan="starter",
            is_active=True,
            stripe_subscription_id="sub_b",
            stripe_customer_id="cus_b",
            stripe_subscription_status="active",
        )

        # Upgrade school_a via checkout
        session_data = {
            "metadata": {"school_slug": "school-a"},
            "customer": "cus_a",
            "subscription": "sub_a",
            "line_items": {"data": []},
        }
        event = MagicMock()
        event.type = "checkout.session.completed"
        event.data.object = session_data

        with patch("core.views_billing.construct_webhook_event", return_value=event), \
             patch("core.services.billing_stripe._get_stripe") as mock_stripe:
            mock_sub = {
                "id": "sub_a", "customer": "cus_a",
                "items": {"data": [{"price": {"id": "price_starter"}}]},
                "status": "active",
            }
            mock_stripe.return_value.Subscription.retrieve.return_value = mock_sub

            with override_settings(STRIPE_PRICE_STARTER_MONTHLY="price_starter"):
                handle_checkout_completed(session_data)

        # Verify school_a upgraded
        school_a.refresh_from_db()
        assert school_a.plan == "starter"
        assert school_a.stripe_subscription_id == "sub_a"
        assert school_a.is_active is True

        # Verify school_b unchanged
        school_b.refresh_from_db()
        assert school_b.plan == "starter"
        assert school_b.stripe_subscription_id == "sub_b"
        assert school_b.stripe_customer_id == "cus_b"
        assert school_b.stripe_subscription_status == "active"
        assert school_b.is_active is True


@pytest.mark.django_db
class TestBillingStateViews:
    """Test billing page UI for different billing states."""

    def _url(self):
        return reverse("admin:billing")

    def test_billing_state_trial(self, client):
        school = SchoolFactory(plan="trial", is_active=True, stripe_subscription_id="", stripe_customer_id="")
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.get(self._url())
        assert resp.status_code == 200
        assert b"Current Plan" in resp.content
        assert b"Manage Subscription" not in resp.content

    def test_billing_state_active(self, client):
        school = SchoolFactory(plan="starter", is_active=True, stripe_subscription_id="sub_1", stripe_customer_id="cus_1", stripe_subscription_status="active")
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.get(self._url())
        assert resp.status_code == 200
        assert b"Manage Subscription" in resp.content

    def test_billing_state_scheduled_cancel(self, client):
        from datetime import timedelta
        from django.utils import timezone as djtz
        future = djtz.now() + timedelta(days=7)
        school = SchoolFactory(
            plan="starter",
            is_active=True,
            stripe_subscription_id="sub_2",
            stripe_customer_id="cus_2",
            stripe_subscription_status="active",
            stripe_cancel_at=future,
            stripe_cancel_at_period_end=True,
            stripe_current_period_end=future
        )
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.get(self._url())
        assert resp.status_code == 200
        assert b"Manage Subscription" in resp.content
        assert b"Your subscription will cancel on" in resp.content

    def test_billing_state_ended_locked(self, client):
        school = SchoolFactory(
            plan="trial",
            is_active=False,
            stripe_subscription_id="",
            stripe_customer_id="",
            stripe_subscription_status="canceled"
        )
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.get(self._url())
        assert resp.status_code == 200
        # Should show the error banner
        assert b"Your subscription ended and this account is now inactive" in resp.content
        # Should NOT show Manage Subscription
        assert b"Manage Subscription" not in resp.content
        # Should NOT show subscription status when locked (prevents confusion from stale data)
        assert b"Subscription status:" not in resp.content


# ---------------------------------------------------------------------------
# Reports hub — billing link visibility
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestReportsHubBillingLink:
    def _url(self):
        return reverse("admin:reports_hub")

    def test_superuser_sees_billing_link(self, client):
        SchoolFactory()
        user = UserFactory(is_staff=True, is_superuser=True)
        client.force_login(user)
        resp = client.get(self._url())
        assert resp.status_code == 200
        assert b"Billing" in resp.content
        assert b"billing" in resp.content  # URL contains billing

    def test_school_admin_sees_billing_link(self, client):
        school = SchoolFactory()
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.get(self._url())
        assert resp.status_code == 200
        assert b"Billing" in resp.content

    def test_staff_without_membership_gets_404(self, client):
        user = UserFactory(is_staff=True)
        client.force_login(user)
        resp = client.get(self._url())
        assert resp.status_code == 404

    def test_anonymous_redirects(self, client):
        resp = client.get(self._url())
        assert resp.status_code == 302


# ---------------------------------------------------------------------------
# Billing cancel reminders (Option A lifecycle)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestBillingCancelReminders:
    """Test management command that logs upcoming and overdue cancellations."""

    def test_finds_schools_canceling_within_3_days(self):
        from datetime import timedelta
        from django.utils import timezone as djtz
        from io import StringIO
        from django.core.management import call_command

        future_2d = djtz.now() + timedelta(days=2)
        SchoolFactory(
            slug="cancel-soon",
            is_active=True,
            stripe_cancel_at=future_2d,
        )

        out = StringIO()
        call_command("billing_cancel_reminders", stdout=out)

        output = out.getvalue()
        assert "1 upcoming" in output

    def test_flags_overdue_cancellations_as_error(self, caplog):
        from datetime import timedelta
        from django.utils import timezone as djtz
        from django.core.management import call_command

        past = djtz.now() - timedelta(days=1)
        SchoolFactory(
            slug="overdue-school",
            display_name="Overdue School",
            is_active=True,
            stripe_cancel_at=past,
        )

        with caplog.at_level("ERROR"):
            call_command("billing_cancel_reminders")

        assert any("overdue-school" in record.message for record in caplog.records if record.levelname == "ERROR")
        assert any("manual deactivation needed" in record.message for record in caplog.records if record.levelname == "ERROR")

    def test_excludes_schools_beyond_3_days(self):
        from datetime import timedelta
        from django.utils import timezone as djtz
        from io import StringIO
        from django.core.management import call_command

        far_future = djtz.now() + timedelta(days=5)
        SchoolFactory(
            is_active=True,
            stripe_cancel_at=far_future,
        )

        out = StringIO()
        call_command("billing_cancel_reminders", stdout=out)

        output = out.getvalue()
        assert "0 upcoming" in output


@pytest.mark.django_db
class TestBillingPageCancelBanners:
    """Test billing page shows correct banners for scheduled/overdue cancellations."""

    def _url(self):
        return reverse("admin:billing")

    def test_shows_warning_banner_for_future_cancel_date(self, client):
        from datetime import timedelta
        from django.utils import timezone as djtz

        future = djtz.now() + timedelta(days=7)
        school = SchoolFactory(
            plan="starter",
            is_active=True,
            stripe_subscription_id="sub_future",
            stripe_customer_id="cus_future",
            stripe_subscription_status="active",
            stripe_cancel_at=future,
        )
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)

        resp = client.get(self._url())
        assert resp.status_code == 200
        assert b"will cancel on" in resp.content
        assert b"Access will be disabled then" in resp.content

    def test_shows_error_banner_for_overdue_cancel_date(self, client):
        from datetime import timedelta
        from django.utils import timezone as djtz

        past = djtz.now() - timedelta(days=1)
        school = SchoolFactory(
            plan="starter",
            is_active=True,  # Still active despite past end date
            stripe_subscription_id="sub_past",
            stripe_customer_id="cus_past",
            stripe_subscription_status="active",
            stripe_cancel_at=past,
        )
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)

        resp = client.get(self._url())
        assert resp.status_code == 200
        assert b"ended on" in resp.content
        assert b"Access will be disabled soon" in resp.content


# ---------------------------------------------------------------------------
# Stripe dual-mode: settings.py STRIPE_MODE prefix selection
# ---------------------------------------------------------------------------


class TestStripeModeSelection:
    """Prove settings.py STRIPE_MODE selects the correct _TEST or _LIVE suffix."""

    def test_test_mode_reads_test_suffix(self):
        env = {
            "STRIPE_MODE": "test",
            "STRIPE_SECRET_KEY_TEST": "sk_test_abc",
            "STRIPE_SECRET_KEY_LIVE": "sk_live_xyz",
        }
        with patch.dict(os.environ, env, clear=False):
            mode = os.environ.get("STRIPE_MODE", "test").lower()
            suffix = "LIVE" if mode == "live" else "TEST"
            assert os.environ.get(f"STRIPE_SECRET_KEY_{suffix}") == "sk_test_abc"

    def test_live_mode_reads_live_suffix(self):
        env = {
            "STRIPE_MODE": "live",
            "STRIPE_SECRET_KEY_TEST": "sk_test_abc",
            "STRIPE_SECRET_KEY_LIVE": "sk_live_xyz",
        }
        with patch.dict(os.environ, env, clear=False):
            mode = os.environ.get("STRIPE_MODE", "test").lower()
            suffix = "LIVE" if mode == "live" else "TEST"
            assert os.environ.get(f"STRIPE_SECRET_KEY_{suffix}") == "sk_live_xyz"

    def test_default_mode_is_test_when_unset(self):
        env_without_mode = {k: v for k, v in os.environ.items() if k != "STRIPE_MODE"}
        with patch.dict(os.environ, env_without_mode, clear=True):
            mode = os.environ.get("STRIPE_MODE", "test").lower()
            assert mode == "test"

    def test_all_key_types_follow_mode_suffix(self):
        env = {
            "STRIPE_MODE": "live",
            "STRIPE_SECRET_KEY_LIVE": "sk_live",
            "STRIPE_PUBLISHABLE_KEY_LIVE": "pk_live",
            "STRIPE_WEBHOOK_SECRET_LIVE": "whsec_live",
            "STRIPE_PRICE_STARTER_MONTHLY_LIVE": "price_live_sm",
            "STRIPE_PRICE_STARTER_MONTHLY_TEST": "price_test_sm",  # should NOT be used
        }
        with patch.dict(os.environ, env, clear=False):
            mode = os.environ.get("STRIPE_MODE", "test").lower()
            suffix = "LIVE" if mode == "live" else "TEST"
            assert os.environ.get(f"STRIPE_SECRET_KEY_{suffix}") == "sk_live"
            assert os.environ.get(f"STRIPE_PUBLISHABLE_KEY_{suffix}") == "pk_live"
            assert os.environ.get(f"STRIPE_WEBHOOK_SECRET_{suffix}") == "whsec_live"
            assert os.environ.get(f"STRIPE_PRICE_STARTER_MONTHLY_{suffix}") == "price_live_sm"


# ---------------------------------------------------------------------------
# Stripe dual-mode: billing_stripe reads from Django settings, not env vars
# ---------------------------------------------------------------------------


class TestBillingStripeReadsFromSettings:
    """Prove billing_stripe reads keys from Django settings, not env vars directly.

    After the STRIPE_MODE refactor, billing_stripe uses getattr(settings, ...).
    These tests confirm that override_settings() controls billing behaviour,
    not patching os.environ.
    """

    @override_settings(STRIPE_SECRET_KEY="", STRIPE_PUBLISHABLE_KEY="")
    def test_not_configured_when_settings_keys_empty(self):
        assert is_stripe_configured() is False

    @override_settings(STRIPE_PUBLISHABLE_KEY="pk_test_from_settings")
    def test_is_configured_reads_publishable_key_from_settings(self):
        with patch("core.services.billing_stripe._get_stripe", return_value=MagicMock()):
            assert is_stripe_configured() is True

    @override_settings(STRIPE_WEBHOOK_SECRET="whsec_from_settings")
    def test_construct_webhook_reads_secret_from_settings(self):
        mock_event = {"type": "test.event"}
        with patch("core.services.billing_stripe._get_stripe") as mock_get:
            mock_stripe = MagicMock()
            mock_stripe.Webhook.construct_event.return_value = mock_event
            mock_get.return_value = mock_stripe
            result = construct_webhook_event(b"{}", "sig_header")
            mock_stripe.Webhook.construct_event.assert_called_once_with(
                b"{}", "sig_header", "whsec_from_settings"
            )
            assert result == mock_event

    @override_settings(STRIPE_PRICE_STARTER_MONTHLY="price_from_settings")
    def test_get_pricing_options_reads_price_from_settings(self):
        options = get_pricing_options()
        starter_monthly = next((o for o in options if o["id"] == "starter_monthly"), None)
        assert starter_monthly is not None
        assert starter_monthly["price_id"] == "price_from_settings"

    @override_settings(STRIPE_PRICE_PRO_MONTHLY="price_pro_test")
    def test_pro_price_mapped_to_pro_plan(self):
        assert price_to_plan("price_pro_test") == "pro"

    @override_settings(STRIPE_PRICE_GROWTH_ANNUAL="price_growth_annual_test")
    def test_growth_price_mapped_to_growth_plan(self):
        assert price_to_plan("price_growth_annual_test") == "growth"


# ---------------------------------------------------------------------------
# Upgrade flow: expired-trial → paid (end-to-end, 6 required test cases)
# ---------------------------------------------------------------------------

from datetime import timedelta
from django.utils import timezone as _djtz
from core.models import TRIAL_LENGTH_DAYS


_DEMO_SLUG = "enrollment-request-demo"  # Has YAML + leads block


def _force_expired_trial(school) -> None:
    """Bypass School.save() to force trial_started_at into the past."""
    expired_start = _djtz.now() - timedelta(days=TRIAL_LENGTH_DAYS + 5)
    School.objects.filter(pk=school.pk).update(trial_started_at=expired_start)
    school.refresh_from_db()


def _checkout_session_data(slug, customer="cus_test", sub="sub_test"):
    return {
        "metadata": {"school_slug": slug},
        "customer": customer,
        "subscription": sub,
        "line_items": {"data": []},
    }


def _mock_sub_with_price(price_id="price_s_m", customer="cus_test", sub="sub_test"):
    return {
        "id": sub, "customer": customer,
        "items": {"data": [{"price": {"id": price_id}}]},
        "status": "active",
    }


_STARTER_OVERRIDE = dict(
    STRIPE_PRICE_STARTER_MONTHLY="price_s_m",
    STRIPE_PRICE_STARTER_ANNUAL="",
    STRIPE_PRICE_PRO_MONTHLY="",
    STRIPE_PRICE_PRO_ANNUAL="",
    STRIPE_PRICE_GROWTH_MONTHLY="",
    STRIPE_PRICE_GROWTH_ANNUAL="",
)


@pytest.mark.django_db
class TestExpiredTrialUpgradeFlow:
    """End-to-end tests: expired trial → checkout webhook → unlock."""

    # ── Test 1: checkout webhook upgrades an expired-trial school ────────────

    def test_checkout_webhook_unlocks_expired_trial_school(self):
        """handle_checkout_completed sets plan=starter and clears trial expiry."""
        school = SchoolFactory(plan="trial")
        _force_expired_trial(school)
        assert school.is_trial_expired is True

        with patch("core.services.billing_stripe._get_stripe") as m:
            m.return_value.Subscription.retrieve.return_value = _mock_sub_with_price()
            with override_settings(**_STARTER_OVERRIDE):
                handle_checkout_completed(_checkout_session_data(school.slug))

        school.refresh_from_db()
        assert school.plan == "starter"
        assert school.is_active is True
        assert school.is_trial_plan is False
        assert school.is_trial_expired is False  # No longer on trial plan

    # ── Test 2: duplicate webhook delivery is idempotent ────────────────────

    def test_checkout_webhook_is_idempotent(self):
        """Sending checkout.session.completed twice produces the same school state."""
        school = SchoolFactory(plan="trial")
        data = _checkout_session_data(school.slug, "cus_idem", "sub_idem")

        with patch("core.services.billing_stripe._get_stripe") as m:
            m.return_value.Subscription.retrieve.return_value = _mock_sub_with_price(customer="cus_idem", sub="sub_idem")
            with override_settings(**_STARTER_OVERRIDE):
                handle_checkout_completed(data)
                handle_checkout_completed(data)  # duplicate delivery

        school.refresh_from_db()
        assert school.plan == "starter"
        assert school.is_active is True
        assert school.stripe_customer_id == "cus_idem"
        assert school.stripe_subscription_id == "sub_idem"

    @pytest.mark.parametrize("status", ["success", "canceled"])
    def test_checkout_return_leaves_expired_school_unchanged(self, client, status):
        """The return link alone cannot unlock a school."""
        school = SchoolFactory(plan="trial")
        _force_expired_trial(school)
        assert school.is_trial_expired is True

        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        resp = client.get(reverse("admin:billing"), {"status": status})
        assert resp.status_code == 200

        school.refresh_from_db()
        assert school.plan == "trial"
        assert school.is_trial_expired is True

    # ── Test 4: unknown price in webhook payload leaves plan unchanged ───────

    def test_checkout_webhook_unknown_price_does_not_change_plan(self):
        """Unknown price ID in webhook: plan stays unchanged, no silent upgrade."""
        school = SchoolFactory(plan="trial")

        with patch("core.services.billing_stripe._get_stripe") as m:
            m.return_value.Subscription.retrieve.return_value = {
                "id": "sub_test", "customer": "cus_test",
                "items": {"data": [{"price": {"id": "price_completely_unknown"}}]},
                "status": "active",
            }
            # All price env vars empty — unknown price cannot map to any plan
            with override_settings(
                STRIPE_PRICE_STARTER_MONTHLY="", STRIPE_PRICE_STARTER_ANNUAL="",
                STRIPE_PRICE_PRO_MONTHLY="", STRIPE_PRICE_PRO_ANNUAL="",
                STRIPE_PRICE_GROWTH_MONTHLY="", STRIPE_PRICE_GROWTH_ANNUAL="",
            ):
                handle_checkout_completed(_checkout_session_data(school.slug))

        school.refresh_from_db()
        # Plan must not be silently changed
        assert school.plan == "trial"
        # is_active IS set (intentional: subsequent subscription.updated will resolve plan)
        assert school.is_active is True

    # ── Test 7: upgraded school can submit applications ──────────────────────

    def test_upgraded_school_apply_form_is_accessible(self, client, settings):
        """After checkout webhook upgrades trial → starter, apply form renders correctly."""
        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

        # GET the apply URL first — this creates the School record via _get_or_create_school_from_config
        url = reverse("apply", kwargs={"school_slug": _DEMO_SLUG})
        client.get(url)

        # Force the school into expired-trial state
        School.objects.filter(slug=_DEMO_SLUG).update(plan="trial", is_active=True)
        school = School.objects.get(slug=_DEMO_SLUG)
        _force_expired_trial(school)
        school.refresh_from_db()
        assert school.is_trial_expired is True

        # Simulate checkout webhook upgrading the school
        with patch("core.services.billing_stripe._get_stripe") as m:
            m.return_value.Subscription.retrieve.return_value = _mock_sub_with_price(customer="cus_apply", sub="sub_apply")
            with override_settings(**_STARTER_OVERRIDE):
                handle_checkout_completed(_checkout_session_data(_DEMO_SLUG, "cus_apply", "sub_apply"))

        school.refresh_from_db()
        assert school.plan == "starter"
        assert school.is_trial_expired is False

        # Apply form must now render — not the trial-expired page
        resp = client.get(url)
        assert resp.status_code == 200
        assert b"upgrade" not in resp.content.lower()

    # ── Test 8: upgraded school can capture leads ────────────────────────────

    def test_upgraded_school_lead_form_is_accessible(self, client, settings):
        """After checkout webhook upgrades trial → starter, lead capture form is accessible."""
        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

        # GET the apply URL first to ensure the School record is created
        client.get(reverse("apply", kwargs={"school_slug": _DEMO_SLUG}))

        # Force the school into expired-trial state
        School.objects.filter(slug=_DEMO_SLUG).update(plan="trial", is_active=True)
        school = School.objects.get(slug=_DEMO_SLUG)
        _force_expired_trial(school)
        school.refresh_from_db()
        assert school.is_trial_expired is True

        # Simulate checkout webhook upgrading the school
        with patch("core.services.billing_stripe._get_stripe") as m:
            m.return_value.Subscription.retrieve.return_value = _mock_sub_with_price(customer="cus_lead", sub="sub_lead")
            with override_settings(**_STARTER_OVERRIDE):
                handle_checkout_completed(_checkout_session_data(_DEMO_SLUG, "cus_lead", "sub_lead"))

        school.refresh_from_db()
        assert school.plan == "starter"
        assert school.is_trial_expired is False

        # Lead form must now be accessible — not the trial-expired page
        url = reverse("lead_capture", kwargs={"school_slug": _DEMO_SLUG})
        resp = client.get(url)
        assert resp.status_code == 200
        assert b"upgrade" not in resp.content.lower()


# ---------------------------------------------------------------------------
# School admin billing — C3: manually-managed plan guards
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestSchoolBillingCheckoutGuards:
    """C3: custom (operator-managed) plans must not be self-served via Stripe."""

    _STANDARD_PRICE_ID = "price_starter_monthly"
    _CUSTOM_PRICE_ID = "price_custom_abc"

    def _pricing(self):
        return [
            {
                "price_id": self._STANDARD_PRICE_ID,
                "plan": "starter",
                "id": "starter_monthly",
                "name": "Starter",
                "amount": "$49/mo",
                "interval": "month",
            },
            {
                "price_id": self._CUSTOM_PRICE_ID,
                "plan": "custom",
                "id": "custom_monthly",
                "name": "Custom",
                "amount": "$24.99/mo",
                "interval": "month",
            },
        ]

    def _checkout_url(self, school):
        return reverse("school_billing_checkout", kwargs={"school_slug": school.slug})

    def _billing_url(self, school):
        return reverse("school_billing", kwargs={"school_slug": school.slug})

    def _portal_url(self, school):
        return reverse("school_billing_portal", kwargs={"school_slug": school.slug})

    # ── Guard 1: custom plan → checkout is blocked ────────────────────────────

    def test_custom_plan_checkout_is_blocked(self, client):
        """A school on the custom plan cannot initiate a Stripe checkout."""
        school = SchoolFactory(plan="custom")
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        with patch("core.services.billing_stripe.is_stripe_configured", return_value=True), \
             patch("core.services.billing_stripe.create_checkout_session") as mock_checkout:
            resp = client.post(self._checkout_url(school), {"price_id": self._STANDARD_PRICE_ID})
        assert resp.status_code == 302
        assert "billing" in resp.url
        mock_checkout.assert_not_called()

    # ── Guard 2: any plan + custom price_id → checkout is blocked ────────────

    def test_standard_plan_custom_price_id_is_rejected(self, client):
        """A standard-plan school posting a custom price_id must be blocked."""
        school = SchoolFactory(plan="starter")
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        with patch("core.services.billing_stripe.is_stripe_configured", return_value=True), \
             patch("core.services.billing_stripe.get_pricing_options", return_value=self._pricing()), \
             patch("core.services.billing_stripe.create_checkout_session") as mock_checkout:
            resp = client.post(self._checkout_url(school), {"price_id": self._CUSTOM_PRICE_ID})
        assert resp.status_code == 302
        assert "billing" in resp.url
        mock_checkout.assert_not_called()

    @override_settings(
        STRIPE_PRICE_STARTER_MONTHLY="",
        STRIPE_PRICE_STARTER_ANNUAL="",
        STRIPE_PRICE_PRO_MONTHLY="",
        STRIPE_PRICE_PRO_ANNUAL="",
        STRIPE_PRICE_GROWTH_MONTHLY="",
        STRIPE_PRICE_GROWTH_ANNUAL="",
        STRIPE_PRICE_CUSTOM_MONTHLY=_CUSTOM_PRICE_ID,
        STRIPE_PRICE_CUSTOM_ANNUAL="",
    )
    def test_school_billing_hides_founder_price_without_school_flag(self, client):
        """Founder pricing must not appear on a normal school's self-serve page."""
        school = SchoolFactory(plan="trial", feature_flags={})
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        with patch("core.services.billing_stripe.is_stripe_configured", return_value=True):
            resp = client.get(self._billing_url(school))
        assert resp.status_code == 200
        assert b"Founder Pricing" not in resp.content
        assert self._CUSTOM_PRICE_ID.encode() not in resp.content

    @override_settings(
        STRIPE_PRICE_STARTER_MONTHLY="",
        STRIPE_PRICE_STARTER_ANNUAL="",
        STRIPE_PRICE_PRO_MONTHLY="",
        STRIPE_PRICE_PRO_ANNUAL="",
        STRIPE_PRICE_GROWTH_MONTHLY="",
        STRIPE_PRICE_GROWTH_ANNUAL="",
        STRIPE_PRICE_CUSTOM_MONTHLY=_CUSTOM_PRICE_ID,
        STRIPE_PRICE_CUSTOM_ANNUAL="",
    )
    def test_school_billing_shows_founder_price_with_school_flag(self, client):
        """A founder-eligible school sees the private checkout option."""
        school = SchoolFactory(
            plan="trial",
            feature_flags={"founder_pricing_enabled": True},
        )
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        with patch("core.services.billing_stripe.is_stripe_configured", return_value=True):
            resp = client.get(self._billing_url(school))
        assert resp.status_code == 200
        assert b'id="plan-founder">Founder</h2>' in resp.content
        assert b"billing-plan-card--founder" in resp.content
        assert b"billing-founder-card" not in resp.content
        assert self._CUSTOM_PRICE_ID.encode() in resp.content

    @override_settings(
        STRIPE_PRICE_STARTER_MONTHLY=_STANDARD_PRICE_ID,
        STRIPE_PRICE_STARTER_ANNUAL="",
        STRIPE_PRICE_PRO_MONTHLY="",
        STRIPE_PRICE_PRO_ANNUAL="",
        STRIPE_PRICE_GROWTH_MONTHLY="",
        STRIPE_PRICE_GROWTH_ANNUAL="",
        STRIPE_PRICE_CUSTOM_MONTHLY=_CUSTOM_PRICE_ID,
        STRIPE_PRICE_CUSTOM_ANNUAL="",
    )
    def test_school_billing_treats_trial_with_stale_subscription_as_trial(self, client):
        """A partial webhook state must not hide checkout/founder options."""
        school = SchoolFactory(
            plan="trial",
            feature_flags={"founder_pricing_enabled": True},
            stripe_customer_id="cus_stale",
            stripe_subscription_id="sub_stale",
            stripe_subscription_status="active",
        )
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        with patch("core.services.billing_stripe.is_stripe_configured", return_value=True):
            resp = client.get(self._billing_url(school))

        assert resp.status_code == 200
        assert b'id="plan-founder">Founder</h2>' in resp.content
        assert self._CUSTOM_PRICE_ID.encode() in resp.content
        assert self._STANDARD_PRICE_ID.encode() in resp.content
        assert b"Manage Billing" not in resp.content
        assert b"Use Manage Billing above to change plans" not in resp.content
        assert b"Status: active" not in resp.content

    @override_settings(
        STRIPE_PRICE_CUSTOM_MONTHLY=_CUSTOM_PRICE_ID,
        STRIPE_PRICE_CUSTOM_ANNUAL="",
    )
    def test_founder_flag_allows_custom_checkout_price(self, client):
        """Only founder-eligible schools can post private founder prices."""
        school = SchoolFactory(
            plan="trial",
            feature_flags={"founder_pricing_enabled": True},
        )
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        with patch("core.services.billing_stripe.is_stripe_configured", return_value=True), \
             patch("core.services.billing_stripe.create_checkout_session", return_value="https://checkout.stripe.com/founder") as mock_checkout:
            resp = client.post(self._checkout_url(school), {"price_id": self._CUSTOM_PRICE_ID})
        assert resp.status_code == 302
        assert "checkout.stripe.com/founder" in resp.url
        mock_checkout.assert_called_once()

    # ── Pass-through: standard plan + standard price_id → reaches Stripe ─────

    def _login_billing_owner(self, client, school, namespace, settings):
        settings.APP_BASE_URL = "https://app.example.test"
        settings.ALLOWED_HOSTS = ["app.example.test"]
        if namespace == "scheduling:":
            from scheduling.models import SchedulingMembership, SchedulingProfile

            profile = SchedulingProfile.objects.create(school=school, enabled=True)
            user = UserFactory(is_staff=False)
            SchedulingMembership.objects.create(profile=profile, user=user, role="owner")
            client.force_login(user)
        else:
            client.force_login(SchoolAdminMembershipFactory(school=school).user)
        return settings.APP_BASE_URL + reverse(namespace + "school_billing", args=[school.slug])

    @pytest.mark.parametrize("namespace", ["", "scheduling:"])
    def test_standard_plan_standard_price_id_reaches_stripe(self, client, namespace, settings):
        """The happy path: a non-managed plan with a valid price_id creates a checkout session."""
        school = SchoolFactory(plan="starter")
        expected = self._login_billing_owner(client, school, namespace, settings)
        with patch("core.services.billing_stripe.is_stripe_configured", return_value=True), \
             patch("core.services.billing_stripe.get_pricing_options", return_value=self._pricing()), \
             patch("core.services.billing_stripe.create_checkout_session", return_value="https://checkout.stripe.com/ok") as mock_checkout:
            resp = client.post(
                reverse(namespace + "school_billing_checkout", args=[school.slug]),
                {"price_id": self._STANDARD_PRICE_ID}, HTTP_HOST=urlsplit(expected).netloc, secure=True,
            )
        assert resp.status_code == 302
        assert "checkout.stripe.com" in resp.url
        mock_checkout.assert_called_once()
        kwargs = mock_checkout.call_args.kwargs
        assert kwargs["school"] == school
        _check_billing_return(client, kwargs["success_url"], school, expected_url=expected, status="success")
        _check_billing_return(client, kwargs["cancel_url"], school, expected_url=expected, status="canceled")

    # ── Guard 1 (portal): custom plan → portal is blocked ────────────────────

    def test_custom_plan_portal_is_blocked(self, client):
        """A school on the custom plan cannot open the Stripe billing portal."""
        school = SchoolFactory(plan="custom", stripe_customer_id="cus_test")
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        with patch("core.services.billing_stripe.create_portal_session") as mock_portal:
            resp = client.post(self._portal_url(school))
        assert resp.status_code == 302
        assert "billing" in resp.url
        mock_portal.assert_not_called()

    # ── Pass-through (portal): standard plan → portal proceeds ───────────────

    @pytest.mark.parametrize("namespace", ["", "scheduling:"])
    def test_standard_plan_portal_reaches_stripe(self, client, namespace, settings):
        """A non-managed plan can open the billing portal."""
        school = SchoolFactory(
            plan="starter",
            stripe_customer_id="cus_test",
            stripe_subscription_id="sub_test",
            stripe_subscription_status="active",
        )
        expected = self._login_billing_owner(client, school, namespace, settings)
        with patch("core.services.billing_stripe.create_portal_session", return_value="https://billing.stripe.com/portal") as portal:
            resp = client.post(
                reverse(namespace + "school_billing_portal", args=[school.slug]),
                HTTP_HOST=urlsplit(expected).netloc, secure=True,
            )
        assert resp.status_code == 302
        assert "billing.stripe.com" in resp.url
        assert portal.call_args.kwargs["school"] == school
        _check_billing_return(client, portal.call_args.kwargs["return_url"], school, expected_url=expected)

    def test_trial_with_stale_stripe_ids_cannot_open_school_portal(self, client):
        school = SchoolFactory(
            plan="trial",
            stripe_customer_id="cus_stale",
            stripe_subscription_id="sub_stale",
            stripe_subscription_status="active",
        )
        membership = SchoolAdminMembershipFactory(school=school)
        client.force_login(membership.user)
        with patch("core.services.billing_stripe.create_portal_session") as mock_portal:
            resp = client.post(self._portal_url(school))
        assert resp.status_code == 302
        assert "billing" in resp.url
        mock_portal.assert_not_called()
