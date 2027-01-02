"""Explicitly bind a demo school to the dedicated customer payment test account."""
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from stripe import StripeError

from core.models import AdminAuditLog, School
from core.payments import accounts, recurring_stripe
from core.payments.models import PaymentAccount
from core.services import billing_stripe
from core.services.portal_environment import deployment_environment


class Command(BaseCommand):
    help = "Check demo customer payments. Use --enable or --pause to change collection."

    def add_arguments(self, parser):
        parser.add_argument("school_slug")
        actions = parser.add_mutually_exclusive_group()
        actions.add_argument("--enable", action="store_true")
        actions.add_argument("--pause", action="store_true")

    def handle(self, school_slug, enable, pause, **options):
        if deployment_environment() != "demo":
            raise CommandError("Only available on the demo deployment.")
        schools = School.objects.filter(slug=school_slug, is_demo=True)
        if not schools.exists():
            raise CommandError("A demo school is required.")
        if not pause:
            if not accounts.hosted_collection_ready():
                raise CommandError("Dedicated demo configuration is incomplete.")
            try:
                recurring_stripe._merchant_api(billing_stripe.customer_transport())
            except (ValidationError, StripeError):
                raise CommandError("Dedicated merchant verification failed.") from None
        try:
            with transaction.atomic():
                school = schools.select_for_update().get()
                bindings = PaymentAccount.objects.select_for_update().filter(
                    school=school, scope=PaymentAccount.Scope.CUSTOMER_DEMO)
                account = bindings.first()
                if not pause:
                    merchant = accounts.customer_merchant()
                    if PaymentAccount.objects.filter(provider="stripe", reference=merchant).exclude(
                            pk=account.pk if account else None).exists():
                        raise CommandError("Merchant already in use.")
                    if account and account.reference != merchant:
                        raise CommandError("Cannot replace an existing merchant.")
                if not enable and not pause:
                    return "Verified; no changes. Collection: " + ("enabled" if account and account.enabled else "off")
                if account is None:
                    if pause:
                        return "No customer payment account."
                    account = PaymentAccount(school=school, scope=PaymentAccount.Scope.CUSTOMER_DEMO,
                                             reference=merchant)
                changed = account.enabled != enable
                if changed:
                    account.enabled = enable
                    account.save()
                if enable and not accounts.request_collection_ready(school, account):
                    raise CommandError("School or billing access not ready.")
                if changed:
                    AdminAuditLog.objects.create(
                        actor_type="script", environment="demo", action="action",
                        model_label=account._meta.label_lower, object_id=str(account.pk),
                        object_repr=f"Payment account #{account.pk}",
                        extra={"school_id": school.pk, "name": "demo_customer_collection", "enabled": enable},
                    )
                return "Collection enabled." if enable else "Collection paused."
        except (IntegrityError, School.DoesNotExist):
            raise CommandError("School or merchant binding changed. Recheck before continuing.") from None
