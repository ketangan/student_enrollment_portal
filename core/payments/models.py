import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q


class PaymentAccount(models.Model):
    """Operator-provisioned merchant binding; never accepts a customer's API key."""

    class Scope(models.TextChoices):
        CONNECTED = "connected", "Connected merchant"
        PLATFORM_DEMO = "platform_demo", "Pontora shared sandbox (demos only)"
        CUSTOMER_DEMO = "customer_demo", "Customer Payments (demo only)"

    class Provider(models.TextChoices):
        STRIPE = "stripe", "Stripe"
        SQUARE = "square", "Square"

    school = models.ForeignKey("core.School", on_delete=models.PROTECT)
    provider = models.CharField(max_length=8, choices=Provider.choices, default=Provider.STRIPE)
    location_reference = models.CharField(max_length=100, blank=True)
    reference = models.CharField(max_length=100)
    scope = models.CharField(max_length=16, choices=Scope.choices, default=Scope.CONNECTED)
    environment = models.CharField(max_length=8, default="test")
    enabled = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(environment="test") | Q(environment="live", provider="square", scope="connected"), name="payment_account_environment_valid"),
            models.CheckConstraint(condition=Q(scope__in=["connected", "platform_demo"])
                | Q(scope="customer_demo", provider="stripe", environment="test"), name="payment_account_scope_valid"),
            models.UniqueConstraint(fields=["reference"], condition=Q(scope__in=["connected", "customer_demo"], provider="stripe"), name="payment_connected_reference_unique"),
            models.UniqueConstraint(fields=["school", "environment", "provider"],
                condition=Q(provider="stripe", scope="connected") | Q(scope="platform_demo"), name="payment_account_school_provider_unique"),
            models.UniqueConstraint(fields=["school"], condition=Q(scope="customer_demo"), name="payment_customer_demo_unique"),
            models.UniqueConstraint(fields=["school", "environment", "reference", "location_reference"], condition=Q(provider="square", scope="connected"), name="payment_square_location_unique"),
            models.CheckConstraint(condition=Q(provider="stripe", location_reference="") | (Q(provider="square") & ~Q(location_reference="")), name="payment_provider_binding_valid"),
        ]


class PaymentOrder(models.Model):
    """Current commercial quote; booking amendments retain before/after audit evidence.

    Individual payment attempts and ledger entries remain immutable evidence.
    """

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    school = models.ForeignKey("core.School", on_delete=models.PROTECT)
    purpose = models.CharField(max_length=40)
    source_key = models.CharField(max_length=100)
    environment = models.CharField(max_length=8, default="test")
    merchant_reference = models.CharField(max_length=100)
    account = models.ForeignKey(PaymentAccount, null=True, blank=True, on_delete=models.PROTECT)
    currency = models.CharField(max_length=3, default="usd")
    total_cents = models.PositiveIntegerField()
    deposit_cents = models.PositiveIntegerField()
    description = models.CharField(max_length=200)
    review_only = models.BooleanField(default=False, editable=False)
    import_notifications_from = models.DateTimeField(null=True, editable=False)
    import_source = models.CharField(max_length=40, blank=True, default="", db_default="", editable=False)
    import_reference = models.CharField(max_length=200, blank=True, default="", db_default="", editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["school", "environment", "purpose", "source_key"], name="payment_source_unique"),
            models.CheckConstraint(condition=(Q(import_source="", import_reference="") |
                (~Q(import_source="") & ~Q(import_reference=""))), name="payment_import_identity_complete"),
            models.CheckConstraint(condition=Q(import_source="") | Q(review_only=True),
                name="payment_import_guard_required"),
            models.UniqueConstraint(fields=["school", "environment", "import_source", "import_reference"],
                condition=~Q(import_source=""), name="payment_import_identity_unique"),
            models.CheckConstraint(condition=Q(environment__in=["test", "live"]), name="payment_environment_valid"),
            models.CheckConstraint(condition=Q(currency="usd"), name="payment_currency_valid"),
            models.CheckConstraint(condition=Q(total_cents__gte=0, total_cents__lte=99999999, deposit_cents__gte=0, deposit_cents__lte=models.F("total_cents")), name="payment_quote_valid"),
        ]

    @property
    def total(self):
        from .service import totals
        return totals(self)["total"]

    @property
    def deposit(self):
        return Decimal(self.deposit_cents) / 100

    @property
    def import_restricted(self):
        # Keep the legacy flag too: older code must remain safe during a rollback.
        # Future communications/payments require a separate reviewed activation policy.
        return self.review_only or bool(self.import_source or self.import_reference)

    def require_actionable(self):
        from django.core.exceptions import ValidationError
        if self.import_source or self.import_reference:
            raise ValidationError("Imported bookings cannot send notifications or change payments until separately approved.")
        if self.review_only:
            raise ValidationError("Imported review bookings cannot send notifications or change payments.")


class PaymentRequest(models.Model):
    """One bill's contact snapshot, not a client directory or authority to charge."""

    PURPOSE = "payment_request"

    order = models.OneToOneField(PaymentOrder, on_delete=models.PROTECT, related_name="payment_request")
    payer_name = models.CharField(max_length=100)
    payer_email = models.EmailField()
    student_name = models.CharField(max_length=100)
    due_date = models.DateField(null=True, blank=True)
    last_retry_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.CharField(max_length=240, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    canceled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True,
                                    blank=True, related_name="+")
    canceled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(Q(canceled_at__isnull=True, canceled_by__isnull=True)
                           | Q(canceled_at__isnull=False, canceled_by__isnull=False)),
                name="payment_request_cancellation_complete",
            ),
        ]


class BillAssociation(models.Model):
    """Staff-attested history only. Never a payment mandate or a customer identity."""
    class Kind(models.TextChoices):
        PAYER = "payer", "Payer"
        STUDENT = "student", "Student"

    bill = models.ForeignKey(PaymentRequest, on_delete=models.PROTECT, related_name="associations")
    kind = models.CharField(max_length=7, choices=Kind.choices)
    group_key = models.UUIDField(db_index=True, editable=False)
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    confirmed_at = models.DateTimeField(auto_now_add=True)
    revoked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
    revoked_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["bill", "kind"], condition=Q(revoked_at__isnull=True),
                                    name="payments_one_active_bill_link"),
            models.CheckConstraint(condition=Q(kind__in=["payer", "student"]), name="payments_valid_bill_link_kind"),
            models.CheckConstraint(
                condition=Q(revoked_at__isnull=True, revoked_by__isnull=True)
                | Q(revoked_at__isnull=False, revoked_by__isnull=False),
                name="payments_link_revocation_complete",
            ),
        ]


class LedgerEntry(models.Model):
    """Append-only financial evidence, with its source recorded explicitly."""

    order = models.ForeignKey(PaymentOrder, on_delete=models.PROTECT, related_name="entries")
    school = models.ForeignKey("core.School", on_delete=models.PROTECT)
    environment = models.CharField(max_length=8)
    key = models.UUIDField(unique=True)
    kind = models.CharField(max_length=8, choices=[("payment", "Payment"), ("refund", "Refund"), ("void", "Entry correction")])
    amount_cents = models.PositiveIntegerField()
    reference = models.CharField(max_length=100)
    channel = models.CharField(max_length=8, default="offline", choices=[("offline", "Offline"), ("stripe", "Stripe"), ("square", "Square"), ("terminal", "Square Terminal (staff-recorded)"), ("cash", "Cash")])
    external_reference = models.CharField(max_length=100, blank=True)
    extra_charge_cents = models.PositiveIntegerField(default=0)
    paid_on = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=240, blank=True)
    reverses = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversal")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["school", "environment", "reference"], name="payment_receipt_unique"),
            models.CheckConstraint(condition=Q(kind__in=["payment", "refund", "void"]), name="payment_entry_kind_valid"),
            models.CheckConstraint(condition=Q(environment__in=["test", "live"]), name="payment_entry_environment_valid"),
            models.CheckConstraint(condition=Q(amount_cents__gt=0, amount_cents__lte=99999999), name="payment_entry_amount_valid"),
            models.CheckConstraint(condition=Q(channel__in=["offline", "terminal", "cash"], actor__isnull=False) | Q(channel__in=["stripe", "square"], actor__isnull=True), name="payment_entry_source_valid"),
            models.CheckConstraint(condition=(Q(kind="void", channel__in=["terminal", "cash"], reverses__isnull=False) | (~Q(kind="void") & Q(reverses__isnull=True))), name="payment_correction_source_valid"),
            models.CheckConstraint(condition=(~Q(channel__in=["terminal", "cash"]) | Q(kind__in=["payment", "void"], paid_on__isnull=False)), name="payment_terminal_details_valid"),
            models.CheckConstraint(condition=Q(extra_charge_cents=0) | Q(channel__in=["terminal", "cash"], kind__in=["payment", "void"], extra_charge_cents__lte=models.F("amount_cents")), name="payment_extra_charge_valid"),
        ]

    @property
    def amount(self):
        return Decimal(self.amount_cents) / 100

    @property
    def extra_charge(self):
        return Decimal(self.extra_charge_cents) / 100


class RecoveryRecord(models.Model):
    """Durable, bounded recovery; a crashed worker's lease expires without losing the operation."""

    checked_at = models.DateTimeField(null=True)
    next_check_at = models.DateTimeField(null=True, db_index=True)
    lease_until = models.DateTimeField(null=True)
    lease_token = models.UUIDField(null=True)
    recovery_failures = models.PositiveIntegerField(default=0)
    attention = models.CharField(max_length=240, blank=True)

    class Meta:
        abstract = True


class RecurringCustomer(models.Model):
    """Provider identity, not a contact directory. Shared test merchants span schools."""

    account = models.ForeignKey(PaymentAccount, on_delete=models.PROTECT)
    provider_customer = models.CharField(max_length=100, unique=True)
    payer_key = models.UUIDField()


class RecurringEvent(RecoveryRecord):
    """Signed notification pointers only. Resolve the school from verified Stripe objects."""
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    merchant_reference = models.CharField(max_length=100)
    event_id = models.CharField(max_length=100)
    event_type = models.CharField(max_length=100)
    object_reference = models.CharField(max_length=100)
    occurred_at = models.DateTimeField()
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["merchant_reference", "event_id"], name="recurring_event_unique"),
        ]


class RecurringAgreement(RecoveryRecord):
    """One fixed monthly USD offer. Never infer the member or payer from email."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    school = models.ForeignKey("core.School", on_delete=models.PROTECT)
    account = models.ForeignKey(PaymentAccount, on_delete=models.PROTECT)
    merchant_reference = models.CharField(max_length=100)
    member_key = models.UUIDField()
    service_key = models.UUIDField()
    # Staff contact snapshot, never a provider identity or permission to charge.
    billing_payer_key = models.UUIDField(null=True, blank=True)
    payer_name = models.CharField(max_length=100, blank=True)
    payer_email = models.EmailField(blank=True)
    cancellation_reason = models.CharField(max_length=240, blank=True)
    student_name = models.CharField(max_length=100)
    description = models.CharField(max_length=200)
    amount_cents = models.PositiveIntegerField()
    first_charge = models.DateField()
    terms = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    link_key = models.UUIDField(null=True, blank=True, editable=False)
    link_issued_at = models.DateTimeField(null=True, blank=True, editable=False)
    setup_key = models.UUIDField(null=True, unique=True)
    setup_at = models.DateTimeField(null=True)
    checkout_session = models.CharField(max_length=100, unique=True, null=True, blank=True)
    cancel_mode = models.CharField(max_length=10, blank=True)
    cancel_requested_at = models.DateTimeField(null=True)
    cancel_at = models.DateTimeField(null=True)
    ended_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["school", "member_key", "service_key"],
                                    condition=Q(ended_at__isnull=True), name="recurring_one_open_agreement"),
            models.CheckConstraint(condition=Q(amount_cents__range=(50, 99999999)),
                                   name="recurring_amount_valid"),
            models.CheckConstraint(condition=Q(setup_key__isnull=True, setup_at__isnull=True)
                                   | Q(setup_key__isnull=False, setup_at__isnull=False),
                                   name="recurring_setup_complete"),
            models.CheckConstraint(condition=Q(cancel_mode="", cancel_requested_at__isnull=True)
                                   | Q(cancel_mode__in=["period_end", "immediate"], cancel_requested_at__isnull=False),
                                   name="recurring_cancel_request_valid"),
        ]

    @property
    def status(self):
        if self.ended_at:
            return "ended"
        if self.cancel_at:
            return "ending"
        if self.cancel_requested_at:
            return "cancel_pending"
        return "active" if hasattr(self, "authorization") else "pending"


class RecurringAuthorization(models.Model):
    """Write-once evidence from a completed setup and matching provider subscription."""

    agreement = models.OneToOneField(RecurringAgreement, related_name="authorization", on_delete=models.PROTECT)
    customer = models.ForeignKey(RecurringCustomer, on_delete=models.PROTECT)
    provider_setup = models.CharField(max_length=100, unique=True)
    provider_subscription = models.CharField(max_length=100, unique=True)
    accepted_at = models.DateTimeField()
    terms = models.TextField()
    activated_at = models.DateTimeField(auto_now_add=True)


class RecurringReview(models.Model):
    """Retain a provider reference for investigation, not an unverified ledger entry."""

    agreement = models.ForeignKey(RecurringAgreement, on_delete=models.PROTECT, related_name="reviews")
    reason = models.CharField(max_length=40)
    reference = models.CharField(max_length=100)
    provider_customer = models.CharField(max_length=100)
    provider_subscription = models.CharField(max_length=100)
    intent = models.CharField(max_length=100, blank=True)
    reported_cents = models.BigIntegerField(default=0)
    currency = models.CharField(max_length=3, blank=True)
    occurred_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    acknowledged_at = models.DateTimeField(null=True)
    acknowledged_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["agreement", "provider_subscription", "reason", "reference",
                                            "intent", "reported_cents", "currency"],
                                    name="recurring_review_unique"),
            models.UniqueConstraint(fields=["provider_subscription"], condition=Q(reason="unexpected_activation"),
                                    name="recurring_unexpected_binding_unique"),
        ]


class RecurringInvoice(RecoveryRecord):
    """Provider-managed collection; retrying an invoice never creates a checkout."""

    PURPOSE = "recurring_invoice"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    agreement = models.ForeignKey(RecurringAgreement, related_name="invoices", on_delete=models.PROTECT)
    order = models.OneToOneField(PaymentOrder, related_name="recurring_invoice", on_delete=models.PROTECT)
    period_start = models.DateField()
    provider_invoice = models.CharField(max_length=100, unique=True)
    failed_at = models.DateTimeField(null=True)
    paid_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["agreement", "period_start"], name="recurring_one_invoice_per_month"),
        ]

    @property
    def status(self):
        if self.paid_at:
            return "paid"
        return "failed" if self.failed_at else "open"


class PaymentAttempt(RecoveryRecord):
    """One immutable checkout request, retried with the same provider idempotency key."""

    ACTIVE = ("pending", "open", "unknown")
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    order = models.ForeignKey(PaymentOrder, related_name="attempts", on_delete=models.PROTECT)
    account = models.ForeignKey(PaymentAccount, on_delete=models.PROTECT)
    amount_cents = models.PositiveIntegerField()
    state = models.CharField(max_length=10, default="pending", choices=[
        ("pending", "Starting checkout"), ("open", "Awaiting payment"),
        ("unknown", "Checkout needs verification"), ("paid", "Payment verified"), ("expired", "Checkout expired"),
    ])
    provider_session = models.CharField(max_length=100, null=True, unique=True)
    provider_intent = models.CharField(max_length=100, null=True, unique=True)
    checkout_url = models.URLField(max_length=2000, blank=True)
    success_url = models.URLField(max_length=2000)
    cancel_url = models.URLField(max_length=2000)
    expires_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    entry = models.OneToOneField(LedgerEntry, null=True, on_delete=models.PROTECT)
    close_requested = models.BooleanField(default=False)
    submitted_at = models.DateTimeField(null=True, blank=True)
    collection_method = models.CharField(max_length=10, default="online", choices=[
        ("online", "Online"), ("terminal", "Terminal"), ("invoice", "Provider invoice")])
    device_reference = models.CharField(max_length=100, blank=True)
    terminal_checkout_id = models.CharField(max_length=255, null=True, unique=True)
    terminal_status = models.CharField(max_length=20, blank=True)
    adjustment_cents = models.IntegerField(default=0)
    adjustment_kind = models.CharField(max_length=10, blank=True, choices=[
        ("purchase", "Additional purchase"), ("discount", "Discount"), ("credit", "Manual credit")])
    adjustment_reason = models.CharField(max_length=240, blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["order"], condition=Q(state__in=["pending", "open", "unknown"]), name="payment_one_active_attempt"),
            models.CheckConstraint(condition=Q(state__in=["pending", "open", "unknown", "paid", "expired"]), name="payment_attempt_state_valid"),
            models.CheckConstraint(condition=Q(amount_cents__gt=0, amount_cents__lte=99999999), name="payment_attempt_amount_valid"),
            models.CheckConstraint(condition=(
                Q(collection_method="online", device_reference="", terminal_checkout_id__isnull=True, expires_at__isnull=False)
                | (Q(collection_method="terminal", expires_at__isnull=False) & ~Q(device_reference=""))
                | Q(collection_method="invoice", state="paid", provider_intent__isnull=False,
                    provider_session__isnull=True, success_url="", cancel_url="", checkout_url="",
                    expires_at__isnull=True, device_reference="", terminal_checkout_id__isnull=True,
                    entry__isnull=False)), name="payment_attempt_collection_valid"),
            models.UniqueConstraint(fields=["order"], condition=Q(collection_method="invoice"),
                                    name="recurring_one_invoice_payment"),
            models.CheckConstraint(condition=Q(adjustment_cents=0, adjustment_kind="", adjustment_reason="") | (
                Q(collection_method="terminal", requested_by__isnull=False) & (
                    Q(adjustment_cents=0, adjustment_kind="")
                    | Q(adjustment_kind="purchase", adjustment_cents__gt=0, adjustment_cents__lte=models.F("amount_cents"))
                    | Q(adjustment_kind__in=["discount", "credit"], adjustment_cents__lt=0, adjustment_cents__gte=-99999999)
                )), name="payment_attempt_adjustment_valid"),
        ]

    @property
    def amount(self):
        return Decimal(self.amount_cents) / 100

    @property
    def terminal_message(self):
        from .square_terminal import status_message
        return status_message(self)


class Refund(RecoveryRecord):
    """Approved refund intent, not proof of returned money. Only succeeded writes the ledger."""

    ACTIVE = ("queued", "unknown", "pending", "requires_action")
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    key = models.UUIDField(unique=True)
    attempt = models.ForeignKey(PaymentAttempt, related_name="refunds", on_delete=models.PROTECT)
    amount_cents = models.PositiveIntegerField()
    reduction_cents = models.PositiveIntegerField(default=0)
    reason = models.CharField(max_length=240)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    state = models.CharField(max_length=20, default="queued", choices=[
        ("queued", "Approved; not submitted"), ("unknown", "Refund needs verification"),
        ("pending", "Refund processing"), ("requires_action", "Provider action required"),
        ("succeeded", "Refund verified"), ("failed", "Refund failed"), ("canceled", "Refund canceled"),
    ])
    provider_refund = models.CharField(max_length=100, null=True, unique=True)
    entry = models.OneToOneField(LedgerEntry, null=True, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount_cents__gt=0, amount_cents__lte=99999999), name="payment_refund_amount_valid"),
            models.CheckConstraint(condition=Q(reduction_cents__gte=0, reduction_cents__lte=models.F("amount_cents")), name="payment_refund_reduction_valid"),
            models.CheckConstraint(condition=Q(state__in=["queued", "unknown", "pending", "requires_action", "succeeded", "failed", "canceled"]), name="payment_refund_state_valid"),
        ]

    @property
    def amount(self):
        return Decimal(self.amount_cents) / 100


class ProviderEventReceipt(models.Model):
    """Minimal verified-event inbox. No raw payment or customer payloads retained."""

    account = models.ForeignKey(PaymentAccount, on_delete=models.PROTECT)
    environment = models.CharField(max_length=8, default="test")
    event_id = models.CharField(max_length=100)
    event_type = models.CharField(max_length=100)
    occurred_at = models.DateTimeField(null=True, blank=True)
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["account", "environment", "event_id"], name="payment_provider_event_unique"),
            models.CheckConstraint(condition=Q(environment__in=["test", "live"]), name="payment_event_environment_valid"),
        ]
