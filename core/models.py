from dataclasses import dataclass
from datetime import timedelta, datetime, time
from math import ceil as _ceil
from django.contrib.postgres.indexes import GinIndex
from django.db import models, transaction
from django.db.models import Max, Q
from django.db.models.expressions import DatabaseDefault
from django.utils import timezone
import os
import re
import uuid
import base64
import secrets
import unicodedata
from django.contrib.auth.models import User
from core.services.config_loader import fixed_program_label, load_school_config
from core.services.form_utils import resolve_label
from core.services import feature_flags as ff
from core.email_style import EMAIL_FONT_CHOICES
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator, RegexValidator

# How many days a trial lasts. Single source of truth — do not hardcode elsewhere.
TRIAL_LENGTH_DAYS = 30

# Show the trial countdown banner only when this many days (or fewer) remain.
# 0 = show only after expiry; set higher to warn earlier.
TRIAL_BANNER_THRESHOLD_DAYS = 10


def generate_submission_status_token() -> str:
    """Top-level callable so Django's migration framework can serialize it."""
    return secrets.token_urlsafe(32)


@dataclass
class SchoolFeatures:
    school: "School"

    def _flags(self) -> dict[str, bool]:
        # Cache per-instance to avoid recomputing on every property access.
        # Effective because School.features caches the SchoolFeatures instance.
        cached = getattr(self, "_cached_flags", None)
        if cached is not None:
            return cached
        flags = ff.merge_flags(plan=self.school.plan, overrides=self.school.feature_flags)
        self._cached_flags = flags
        return flags

    # All defaults below are False (deny by default).  _flags() always
    # contains every key from _FEATURE_MIN_PLAN, so the fallback never
    # fires for known flags.  False ensures that an unregistered flag
    # silently stays off rather than accidentally enabling a feature.

    @property
    def reports_enabled(self) -> bool:
        return bool(self._flags().get("reports_enabled", False))

    @property
    def status_enabled(self) -> bool:
        return bool(self._flags().get("status_enabled", False))

    @property
    def csv_export_enabled(self) -> bool:
        return bool(self._flags().get("csv_export_enabled", False))

    @property
    def audit_log_enabled(self) -> bool:
        return bool(self._flags().get("audit_log_enabled", False))

    @property
    def email_notifications_enabled(self) -> bool:
        return bool(self._flags().get(ff.SCHOOL_EMAIL_FLAG, False))

    @property
    def file_uploads_enabled(self) -> bool:
        return bool(self._flags().get("file_uploads_enabled", False))

    @property
    def custom_branding_enabled(self) -> bool:
        return bool(self._flags().get("custom_branding_enabled", False))

    @property
    def multi_form_enabled(self) -> bool:
        return bool(self._flags().get("multi_form_enabled", False))

    @property
    def custom_statuses_enabled(self) -> bool:
        return bool(self._flags().get("custom_statuses_enabled", False))

    @property
    def leads_enabled(self) -> bool:
        return bool(self._flags().get("leads_enabled", False))

    @property
    def leads_conversion_enabled(self) -> bool:
        return bool(self._flags().get("leads_conversion_enabled", False))

    @property
    def waiver_enabled(self) -> bool:
        return bool(self._flags().get("waiver_enabled", False))

    @property
    def save_resume_enabled(self) -> bool:
        return bool(self._flags().get("save_resume_enabled", False))

    @property
    def ai_summary_enabled(self) -> bool:
        return bool(self._flags().get("ai_summary_enabled", False))

    @property
    def family_portal_enabled(self) -> bool:
        return bool(self._flags().get("family_portal_enabled", False))

    @property
    def broadcast_enabled(self) -> bool:
        return bool(self._flags().get("broadcast_enabled", False))

    @property
    def student_tags_enabled(self) -> bool:
        return bool(self._flags().get("student_tags_enabled", False))

    @property
    def enable_email_branding(self) -> bool:
        return bool(self._flags().get("enable_email_branding", False))


class School(models.Model):
    """
    Multi-tenant anchor. We use ONLY school_slug (Phase 0).
    Branding may be missing; Phase 5 defaults will handle that later.
    """

    
    slug = models.SlugField(unique=True)
    display_name = models.CharField(max_length=255, blank=True, default="")
    website_url = models.URLField(blank=True, default="")
    source_url = models.URLField(blank=True, default="")

    plan = models.CharField(
        max_length=32,
        choices=ff.PLAN_CHOICES,
        default=ff.PLAN_TRIAL,
        blank=True,
        db_index=True,
    )
    feature_flags = models.JSONField(default=dict, blank=True)
    email_notifications_since = models.DateTimeField(null=True, editable=False)
    automatic_email_preferences = models.JSONField(db_default={}, editable=False, blank=True)
    automatic_email_since = models.JSONField(default=dict, db_default={}, editable=False, blank=True)

    # Optional branding fields (can be empty; Phase 5 default applies)
    logo_url = models.CharField(max_length=500, blank=True, default="")
    theme_primary_color = models.CharField(max_length=20, blank=True, default="")
    theme_accent_color = models.CharField(max_length=20, blank=True, default="")


    # Trial billing
    trial_started_at = models.DateTimeField(null=True, blank=True)
    trial_end_date = models.DateField(null=True, blank=True)
    trial_duration_days = models.PositiveSmallIntegerField(
        default=TRIAL_LENGTH_DAYS, db_default=TRIAL_LENGTH_DAYS, editable=False,
        validators=[MinValueValidator(1), MaxValueValidator(365)],
    )
    trial_requires_activation = models.BooleanField(default=False, db_default=False, editable=False)

    # Stripe billing (platform subscription)
    stripe_customer_id = models.CharField(max_length=255, blank=True, default="")
    stripe_subscription_id = models.CharField(max_length=255, blank=True, default="")
    stripe_subscription_status = models.CharField(max_length=50, blank=True, default="")
    payment_grace_ends_at = models.DateTimeField(null=True, blank=True, editable=False)
    is_active = models.BooleanField(default=True)
    is_demo = models.BooleanField(default=False, db_index=True)
    activity_tracking_enabled = models.BooleanField(default=False)
    audit_routine_checks = models.BooleanField(default=True, db_default=True)

    @property
    def audit_level(self):
        if self.activity_tracking_enabled:
            return "detailed"
        return "standard" if self.audit_routine_checks else "essential"
    stripe_cancel_at = models.DateTimeField(null=True, blank=True)
    stripe_cancel_at_period_end = models.BooleanField(default=False)
    stripe_current_period_end = models.DateTimeField(null=True, blank=True)

    # Per-school Stripe keys for collecting application fees directly from applicants.
    # These are the school's OWN Stripe account keys, not the platform's keys.
    app_fee_stripe_public_key = models.CharField(max_length=255, blank=True, default="")
    app_fee_stripe_secret_key = models.CharField(max_length=255, blank=True, default="")

    # DB-driven programs: when set, this field key's options come from SchoolProgram records, not YAML.
    program_field_key = models.CharField(max_length=120, blank=True, default="")
    unified_program_catalog = models.BooleanField(default=False)

    # Webhook token for external lead intake. Generate via ensure_lead_webhook_token(); never auto-set in save().
    lead_webhook_token = models.CharField(max_length=64, blank=True, default="")

    # Per-school SMTP relay. When smtp_host is set, outbound emails use these credentials
    # so they appear in the school's own sent folder rather than coming from Resend.
    smtp_host = models.CharField(max_length=255, blank=True, default="")
    smtp_port = models.PositiveIntegerField(null=True, blank=True)
    smtp_username = models.CharField(max_length=255, blank=True, default="")
    smtp_password = models.CharField(max_length=255, blank=True, default="")
    smtp_from_email = models.EmailField(max_length=255, blank=True, default="")
    smtp_use_tls = models.BooleanField(default=True)

    use_email_branding = models.BooleanField(default=False)
    email_brand_name = models.CharField(max_length=120, blank=True)
    email_brand_color = models.CharField(max_length=7, default="#2563eb",
        validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "Choose a six-digit hex color.")])
    email_signoff = models.TextField(max_length=1000, blank=True)
    email_background_enabled = models.BooleanField(default=True, db_default=True)
    email_body_font = models.CharField(max_length=24, default='arial', db_default='arial', choices=EMAIL_FONT_CHOICES)
    email_heading_font = models.CharField(max_length=24, default='arial', db_default='arial', choices=EMAIL_FONT_CHOICES)
    email_background_color = models.CharField(max_length=7, default='#f3f4f6', db_default='#f3f4f6',
        validators=[RegexValidator(r'^#[0-9a-fA-F]{6}$', 'Choose a six-digit hex color.')])
    email_text_color = models.CharField(max_length=7, default='#17202e', db_default='#17202e',
        validators=[RegexValidator(r'^#[0-9a-fA-F]{6}$', 'Choose a six-digit hex color.')])
    email_accent_color = models.CharField(max_length=7, blank=True, default='', db_default='',
        validators=[RegexValidator(r'^#[0-9a-fA-F]{6}$', 'Choose a six-digit hex color.')])
    email_logo_url = models.URLField(max_length=500, blank=True, default='', db_default='')

    # School-managed overrides for YAML slot values (fees, URLs, messages).
    # Keys match slot keys declared in override_slots: section of the school's YAML.
    # Empty dict = all slots use their YAML defaults.
    config_overrides = models.JSONField(default=dict, blank=True)

    # Default days before a follow-up is due after marking a lead/submission contacted.
    default_follow_up_days = models.PositiveSmallIntegerField(default=2)

    # Notification email recipients managed via the admin settings UI.
    # Comma-separated lists. When non-empty, these override the YAML values.
    # DB takes priority; YAML is the fallback when these fields are empty.
    notification_to_emails = models.TextField(blank=True, default="")
    notification_cc_emails = models.TextField(blank=True, default="")
    notification_bcc_emails = models.TextField(blank=True, default="")
    leads_notify_to_emails = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def features(self) -> "SchoolFeatures":
        cached = getattr(self, "_features_cache", None)
        if cached is None:
            cached = SchoolFeatures(self)
            self._features_cache = cached
        return cached

    def refresh_from_db(self, using=None, fields=None, from_queryset=None):
        super().refresh_from_db(using=using, fields=fields, from_queryset=from_queryset)
        self.__dict__.pop("_features_cache", None)

    # ── Trial helpers ──────────────────────────────────────────────────────

    @property
    def is_trial_plan(self) -> bool:
        return self.plan == ff.PLAN_TRIAL

    @property
    def trial_ends_at(self):
        """UTC datetime when the trial expires, or None if not a trial school."""
        if self.is_demo or not self.is_trial_plan or not self.trial_started_at:
            return None
        if self.trial_end_date:
            # Superadmin override: school gets the full override date (23:59:59 UTC)
            return timezone.make_aware(
                datetime.combine(self.trial_end_date, time(23, 59, 59))
            )
        return self.trial_started_at + timedelta(days=self.trial_duration_days)

    @property
    def trial_pending_activation(self) -> bool:
        return bool(self.is_trial_plan and self.trial_requires_activation
                    and not self.is_demo and self.trial_started_at is None)

    @property
    def subscription_checkout_paused(self) -> bool:
        return self.is_demo or (
            self.trial_requires_activation and self.is_trial_plan and not self.is_trial_expired
        )

    @property
    def trial_days_left(self) -> int:
        """Days remaining in trial, clamped to 0. Ceiling so "expires today" shows 1."""
        ends_at = self.trial_ends_at
        if not ends_at:
            return 0
        seconds_left = (ends_at - timezone.now()).total_seconds()
        if seconds_left <= 0:
            return 0
        return _ceil(seconds_left / 86400)

    @property
    def is_trial_expired(self) -> bool:
        """True only when plan is trial AND the trial window has passed."""
        if not self.is_trial_plan:
            return False
        ends_at = self.trial_ends_at
        if not ends_at:
            return False
        return timezone.now() >= ends_at

    @property
    def show_trial_banner(self) -> bool:
        """Show the trial countdown/expired banner only in the final N days (see TRIAL_BANNER_THRESHOLD_DAYS)."""
        return bool(self.trial_ends_at and self.trial_days_left <= TRIAL_BANNER_THRESHOLD_DAYS)

    def allows_email(self, event_at=None):
        return self.features.email_notifications_enabled and (
            event_at is None or self.email_notifications_since is None or event_at > self.email_notifications_since)

    def allows_notification(self, event, event_at=None):
        from .services.notifications import event_allowed
        return self.allows_email(event_at) and event_allowed(
            self.automatic_email_preferences, self.automatic_email_since, event, event_at)

    def save(self, *args, **kwargs):
        if self._state.adding and isinstance(self.automatic_email_preferences, DatabaseDefault):
            from .services.email_settings import initial_preferences
            self.automatic_email_preferences = initial_preferences(self)
        # Auto-start the trial clock the first time a school is saved as plan="trial".
        # Never overrides an explicitly set trial_started_at.
        if (self.plan == ff.PLAN_TRIAL and self.trial_started_at is None
                and not self.is_demo and not self.trial_requires_activation):
            self.trial_started_at = timezone.now()
        fields = kwargs.get("update_fields")
        self.__dict__.pop("_features_cache", None)
        if self._state.adding or (fields is not None and not {"feature_flags", "plan"}.intersection(fields)):
            return super().save(*args, **kwargs)
        # Serialize Ops, Admin and provisioning writes. Never rewind the cutoff on a stale full save.
        with transaction.atomic():
            prior = School.objects.select_for_update().only("plan", "feature_flags", "email_notifications_since",
                "automatic_email_preferences", "automatic_email_since").get(pk=self.pk)
            if fields is None:
                # Only the preference writer may change these. A stale unrelated form must not resume mail.
                self.automatic_email_preferences = prior.automatic_email_preferences
                self.automatic_email_since = prior.automatic_email_since
            plan = self.plan if fields is None or "plan" in fields else prior.plan
            flags = self.feature_flags if fields is None or "feature_flags" in fields else prior.feature_flags
            self.email_notifications_since = prior.email_notifications_since
            if not prior.allows_email() and ff.merge_flags(plan=plan, overrides=flags)[ff.SCHOOL_EMAIL_FLAG]:
                self.email_notifications_since = timezone.now()
                if fields is not None:
                    kwargs["update_fields"] = {*fields, "email_notifications_since"}
            super().save(*args, **kwargs)

    class Meta:
        verbose_name = "School"
        verbose_name_plural = "Schools"

    def __str__(self) -> str:
        return self.display_name or self.slug

    @property
    def has_active_stripe_subscription(self) -> bool:
        """True when a non-trial plan has an active-like Stripe subscription.

        A trial plan with Stripe IDs is an inconsistent/partial webhook state,
        not a paid subscription. Treating it as active hides checkout options
        and can send users to an unusable Stripe portal.
        """
        return bool(
            self.plan != ff.PLAN_TRIAL
            and self.stripe_customer_id
            and self.stripe_subscription_id
            and self.stripe_subscription_status in ("active", "trialing", "past_due", "unpaid")
        )

    @property
    def is_payment_overdue(self):
        return bool(not self.is_demo and self.payment_grace_ends_at)

    @property
    def is_payment_access_expired(self):
        return bool(self.is_payment_overdue and timezone.now() >= self.payment_grace_ends_at)

    @property
    def is_access_expired(self):
        return self.is_trial_expired or self.is_payment_access_expired


class SchoolBillingOffer(models.Model):
    """Versioned, operator-approved subscription prices, separate from feature access."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="billing_offers")
    mode = models.CharField(max_length=4, choices=[("test", "Test"), ("live", "Live")])
    label = models.CharField(max_length=100)
    account_id = models.CharField(max_length=255)
    portal_configuration_id = models.CharField(max_length=255, blank=True)
    base_price = models.JSONField()
    location_price = models.JSONField(default=dict, blank=True)
    upgrade_price = models.JSONField(default=dict, blank=True)
    included_locations = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    additional_locations = models.PositiveIntegerField(default=0, validators=[MaxValueValidator(999)])
    is_current = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["school", "mode"], condition=Q(is_current=True), name="one_current_billing_offer",
        )]

    @property
    def total_cents(self):
        return self.base_price["amount"] + self.location_price.get("amount", 0) * self.additional_locations

    @property
    def total_display(self):
        return f"${self.total_cents / 100:,.2f} / {self.base_price['interval']}"

    @property
    def line_items(self):
        lines = [{"price": self.base_price["id"], "quantity": 1}]
        if self.additional_locations:
            lines.append({"price": self.location_price["id"], "quantity": self.additional_locations})
        return lines


class SchoolBillingCheckout(models.Model):
    """Durable checkout identity; retries reuse exactly the same Stripe request."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    offer = models.ForeignKey(SchoolBillingOffer, on_delete=models.PROTECT, related_name="checkouts")
    parameters = models.JSONField(default=dict)
    session_id = models.CharField(max_length=255, blank=True)
    subscription_id = models.CharField(max_length=255, blank=True)
    state = models.CharField(max_length=16, default="pending")
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)


class SchoolBillingLocationChange(models.Model):
    """Durable subscription update; retain the original table for existing retry identities."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    checkout = models.ForeignKey(SchoolBillingCheckout, on_delete=models.PROTECT, related_name="location_changes")
    offer = models.ForeignKey(SchoolBillingOffer, on_delete=models.PROTECT)
    previous_offer = models.ForeignKey(SchoolBillingOffer, on_delete=models.PROTECT, related_name="subsequent_location_changes")
    parameters = models.JSONField(default=dict)
    effective_at = models.DateTimeField()
    state = models.CharField(max_length=16, default="pending", choices=[("pending", "Pending"), ("applied", "Applied")])
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["checkout"], condition=Q(state="pending"), name="one_pending_location_change")]


class BillingInvoice(models.Model):
    """Platform invoice state only; parent payments never affect school access."""

    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="billing_invoices")
    provider_id = models.CharField(max_length=255, unique=True)
    subscription_id = models.CharField(max_length=255)
    livemode = models.BooleanField()
    status = models.CharField(max_length=32)
    first_failed_at = models.DateTimeField(null=True)
    updated_at = models.DateTimeField(auto_now=True)


class PaymentNotification(models.Model):
    """Durable outbox, shared by subscription and school-owned payments."""

    key = models.CharField(max_length=255, unique=True)
    school = models.ForeignKey(School, null=True, on_delete=models.SET_NULL)
    recipients = models.JSONField(default=list)
    subject = models.CharField(max_length=255)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_error = models.CharField(max_length=100, blank=True)


class SchoolAdminMembership(models.Model):
    class Role(models.TextChoices):
        OWNER  = "owner",  "Owner"
        EDITOR = "editor", "Editor"
        VIEWER = "viewer", "Viewer"

    # Rank used for >= comparisons; higher = more permissions.
    ROLE_RANK: dict[str, int] = {"owner": 3, "editor": 2, "viewer": 1}

    user       = models.ForeignKey(User, on_delete=models.CASCADE, related_name="school_memberships")
    school     = models.ForeignKey(School, on_delete=models.CASCADE, related_name="admin_memberships")
    role       = models.CharField(max_length=10, choices=Role.choices, default=Role.OWNER)
    is_active  = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    created_by = models.ForeignKey(
        User, null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="created_memberships",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["school", "user"],
                name="unique_school_admin_membership",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user.username} -> {self.school.slug} ({self.role})"

    def has_role(self, minimum_role: str) -> bool:
        return self.ROLE_RANK.get(self.role, 0) >= self.ROLE_RANK.get(minimum_role, 0)


class SchoolProgram(models.Model):
    """
    Authoritative DB record for a school's program/class offering.
    When School.program_field_key is set, the form renderer replaces YAML options
    for that field with active SchoolProgram records for this school.
    """
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="programs")
    name = models.CharField(max_length=255)
    public_forms_enabled = models.BooleanField(default=True)
    # code matches Submission.data[program_field_key] — locked once any submission uses it
    code = models.CharField(max_length=120, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    display_order = models.PositiveIntegerField(default=0)
    capacity = models.PositiveIntegerField(null=True, blank=True)  # None = unlimited
    auto_enroll = models.BooleanField(default=False)  # master switch for auto-enrollment
    waitlist_enabled = models.BooleanField(default=False)  # only meaningful when auto_enroll=True
    # [] = available on all forms; ["enrollment", "summer"] = specific forms only.
    # Exposed in Django admin only for v1 (not in school admin UI).
    form_keys = models.JSONField(default=list, blank=True)
    is_deleted = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("school", "code")]
        ordering = ["display_order", "name"]

    def __str__(self) -> str:
        return f"{self.school.slug} / {self.name} ({self.code})"

    def has_submissions(self) -> bool:
        return self.submissions.exists()

    def has_active_sessions(self) -> bool:
        return self.sessions.filter(is_active=True, is_deleted=False).exists()


class SchoolSession(models.Model):
    """
    Optional sub-grouping of a SchoolProgram (e.g. "Fall 2025", "Tuesdays 5 PM").
    When a program has active sessions, the public form shows sessions instead of
    the bare program.  Capacity / auto-enroll / waitlist are overrideable per session.
    """
    program          = models.ForeignKey(SchoolProgram, on_delete=models.CASCADE, related_name="sessions")
    name             = models.CharField(max_length=200)
    # Slugified from name on create; locked once any submission references this session.
    code             = models.CharField(max_length=64, blank=True, db_index=True)
    start_date       = models.DateField(null=True, blank=True)
    end_date         = models.DateField(null=True, blank=True)
    capacity         = models.PositiveIntegerField(null=True, blank=True)
    auto_enroll      = models.BooleanField(default=False)
    waitlist_enabled = models.BooleanField(default=False)
    is_active        = models.BooleanField(default=True, db_index=True)
    is_deleted       = models.BooleanField(default=False, db_index=True)
    display_order    = models.PositiveIntegerField(default=0)
    created_at       = models.DateTimeField(auto_now_add=True)
    updated_at       = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("program", "code")]
        ordering = ["display_order", "name"]

    def __str__(self) -> str:
        return f"{self.program.school.slug} / {self.program.name} / {self.name}"

    def has_submissions(self) -> bool:
        return self.submissions.exists()


class SchoolEmailTemplate(models.Model):
    """
    Reusable email templates scoped to a school.
    Body is HTML from the contenteditable editor (bold/italic/underline only).
    Token syntax: {{full_name}}, {{first_name}}, {{email}}, {{program}},
                  {{status}}, {{school_name}}
    """
    school     = models.ForeignKey(School, on_delete=models.CASCADE, related_name="email_templates")
    purpose = models.CharField(max_length=16, choices=[("enrollment", "Enrollment"), ("bookings", "Bookings")], default="enrollment")
    booking_kind = models.CharField(max_length=16, choices=[("both", "Parties and workshops"), ("party", "Parties"), ("workshop", "Workshops")], default="both")
    booking_link = models.CharField(max_length=16, choices=[("none", "No link"), ("payment", "Payment link"), ("guests", "Guest details / selections link"), ("guide", "Design guide (PDF)")], default="none")
    booking_event = models.CharField(max_length=32, blank=True, default="", choices=[
        ("", "Staff-composed email"), ("party_confirmation", "Party confirmation"),
        ("party_reminder", "Guest-selection reminder"), ("workshop_confirmation", "Workshop confirmation"),
        ("payment_request", "Party payment request"), ("rescheduled", "Workshop schedule update"),
        ("canceled", "Workshop cancellation"), ("booking_updated", "Reservation update"),
        ("booking_canceled", "Reservation cancellation"),
        ("party_appointment_reminder", "Party appointment reminder"),
        ("workshop_appointment_reminder", "Workshop appointment reminder"),
        ("payment_received", "Payment confirmation"),
        ("refund_completed", "Refund confirmation")])
    heading = models.CharField(max_length=160, blank=True)
    booking_action_enabled = models.BooleanField(default=True)
    booking_guide_enabled = models.BooleanField(default=True)
    booking_links = models.JSONField(null=True, blank=True, default=None)
    booking_details_in_body = models.BooleanField(default=False)
    name       = models.CharField(max_length=120)
    subject    = models.CharField(max_length=255)
    body       = models.TextField()
    is_active  = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["school", "booking_event"],
            condition=models.Q(purpose="bookings") & ~models.Q(booking_event=""),
            name="school_booking_event_unique")]

    def __str__(self) -> str:
        return f"{self.school.slug} / {self.name}"


class SchoolCustomToken(models.Model):
    """School-defined placeholder tokens for email templates (e.g. teacher, price, day)."""
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="custom_tokens")
    key    = models.CharField(max_length=50)   # used as {{key}} in templates
    label  = models.CharField(max_length=120)  # display name shown in editor panel

    class Meta:
        unique_together = [("school", "key")]
        ordering = ["key"]

    def __str__(self) -> str:
        return f"{self.school.slug} / {self.key}"


def generate_public_id() -> str:
    """Short, URL-safe identifier for sharing with school admins.

    10 random bytes -> 14 chars base64url (no padding). ~80 bits entropy.
    """

    return base64.urlsafe_b64encode(secrets.token_bytes(10)).decode("ascii").rstrip("=")



class StudentTag(models.Model):
    """Internal school-owned labels, assigned explicitly to application records."""

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="student_tags")
    name = models.CharField(max_length=64)
    normalized_name = models.CharField(max_length=192, editable=False)
    is_archived = models.BooleanField(default=False)

    class Meta:
        ordering = ["normalized_name", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["school", "normalized_name"], name="student_tag_school_name_unique"),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError

        self.name = " ".join(unicodedata.normalize("NFKC", self.name).split())
        if not self.name or len(self.name) > 64 or any(unicodedata.category(c).startswith("C") for c in self.name):
            raise ValidationError({"name": "Use a tag name between 1 and 64 characters, without control characters."})
        self.normalized_name = self.name.casefold()

    def save(self, *args, **kwargs):
        self.clean()
        if kwargs.get("update_fields") is not None:
            kwargs["update_fields"] = set(kwargs["update_fields"]) | {"name", "normalized_name"}
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Submission(models.Model):
    """
    Stores a single application submission for a given school.
    The payload is dynamic and will match the YAML-configured fields later (Phase 2+).
    """
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="submissions")
    tags = models.ManyToManyField(StudentTag, blank=True, related_name="submissions")

    # Public-facing identifier (safe to share; does not reveal sequential DB ids)
    public_id = models.CharField(
        verbose_name="Application ID",
        max_length=16,
        unique=True,
        db_index=True,
        editable=False,
        blank=True,
        null=False,
        default=generate_public_id,
    )

    form_key = models.CharField(max_length=64, default="default", db_index=True, help_text="Identifies which form was used, in case the school has multiple forms.")

    # JSONB on Postgres automatically; Django uses JSONField
    data = models.JSONField(default=dict)

    created_at = models.DateTimeField(auto_now_add=True)

    status = models.CharField(
        max_length=40,
        db_index=True,
        default="New",
    )

    ai_summary = models.JSONField(
        null=True,
        blank=True,
        help_text="Claude-generated summary (dict with 'summary' and 'criteria_scores').",
    )
    ai_summary_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the AI summary was last generated.",
    )

    # Internal staff notes — never shown to applicants.
    internal_notes = models.TextField(blank=True, default="")

    # Follow-up scheduling (Phase 11)
    next_follow_up_at = models.DateTimeField(null=True, blank=True)
    last_contacted_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Per-school sequential application number.
    # Assigned on first save via select_for_update(School) to serialize concurrent creates.
    # null=True for existing rows; backfilled by data migration 0022.
    # No db_index=True — the unique_together constraint below already creates an index.
    school_submission_number = models.PositiveIntegerField(null=True, blank=True)

    # Application fee payment tracking (Phase 18).
    # payment_status choices: "" (not applicable), "pending", "paid", "waived", "failed"
    payment_intent_id = models.CharField(max_length=255, blank=True, default="")
    payment_status = models.CharField(max_length=20, blank=True, default="")

    # FK to SchoolProgram — set at submission time when school uses DB-driven programs.
    # Nullable: schools without program_field_key still work; existing rows are NULL until backfill.
    program = models.ForeignKey(
        "SchoolProgram",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="submissions",
    )

    # FK to SchoolSession — set when the selected program option was a session-namespaced value.
    # NULL for schools without sessions, or submissions made before sessions were added.
    session = models.ForeignKey(
        "SchoolSession",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="submissions",
    )

    # Family status page — token-based public URL, admin-authored notes visible to family.
    status_token = models.CharField(max_length=64, unique=True, default=generate_submission_status_token)
    public_notes = models.TextField(blank=True, default="")

    # Schedule change request — set when a family submits updated scheduling preferences.
    schedule_change_requested = models.BooleanField(default=False)
    schedule_change_requested_at = models.DateTimeField(null=True, blank=True)

    # Denormalized search text — computed from student name, parent contact, and program name.
    # Kept in sync by save() and by a bulk recompute after SchoolProgram renames.
    # Powers DB-level ILIKE search via a pg_trgm GIN index (migration 0052).
    search_text = models.TextField(blank=True, default="")

    # Public form retry guard. Nullable for admin-created/seeded/legacy rows.
    submit_fingerprint = models.CharField(max_length=64, unique=True, null=True, blank=True)

    class Meta:
        unique_together = [("school", "school_submission_number")]
        indexes = [
            # GIN index with pg_trgm opclass — created in migration 0052 after
            # the pg_trgm extension is enabled. Makes ILIKE '%q%' index-scannable.
            GinIndex(
                fields=["search_text"],
                name="submission_search_trgm_idx",
                opclasses=["gin_trgm_ops"],
            ),
        ]

    _SEARCH_EMAIL_KEYS = ("contact_email", "guardian_email", "parent_email", "email", "applicant_email")
    _SEARCH_PHONE_KEYS = ("contact_phone", "guardian_phone", "parent_phone", "phone", "applicant_phone")

    def _compute_search_text(self) -> str:
        """
        Build the denormalized search string for this submission.
        Must not access self.school (avoids extra DB query) and must not call
        program_display_name() (which can load the school's form configuration).
        """
        data = self.data or {}
        parts: list[str] = []

        # Student name — pure data parsing, mirrors student_display_name()
        first = data.get("student_first_name") or data.get("first_name") or data.get("child_first_name")
        last = data.get("student_last_name") or data.get("last_name") or data.get("child_last_name")
        if first or last:
            parts.append(f"{first or ''} {last or ''}".strip())
        elif data.get("applicant_name") or data.get("student_name"):
            parts.append(str(data.get("applicant_name") or data["student_name"]).strip())

        # Program name — use already-cached FK instance (free) or fetch name-only (cheap).
        if self.program_id:
            cached = self.__dict__.get("program")
            if cached is not None:
                parts.append(cached.name)
            else:
                # Targeted single-column fetch — avoids full model instantiation.
                prog_name = SchoolProgram.objects.filter(pk=self.program_id).values_list("name", flat=True).first()
                if prog_name:
                    parts.append(prog_name)

        # Parent email
        for k in self._SEARCH_EMAIL_KEYS:
            v = (data.get(k) or "").strip()
            if v:
                parts.append(v)
                break

        # Parent phone
        for k in self._SEARCH_PHONE_KEYS:
            v = (data.get(k) or "").strip()
            if v:
                parts.append(v)
                break

        return " ".join(parts)

    def save(self, *args, **kwargs):
        # Invariant: a session submission must always reference the session's own program.
        if self.session_id is not None and self.program_id is None:
            self.program_id = self.session.program_id

        # Recompute search_text whenever data or program may have changed.
        # update_fields=None means a full save — always recompute.
        # Otherwise only recompute when a relevant field is in the update set.
        update_fields = kwargs.get("update_fields")
        _search_triggers = {"data", "program", "program_id"}
        if update_fields is None or _search_triggers.intersection(update_fields):
            self.search_text = self._compute_search_text()
            if update_fields is not None:
                uf = list(update_fields)
                if "search_text" not in uf:
                    uf.append("search_text")
                kwargs["update_fields"] = uf

        if self.pk is None and self.school_submission_number is None:
            with transaction.atomic():
                # Lock the school row to serialize concurrent submission creates for
                # the same school. Any second transaction blocks until this one commits.
                School.objects.select_for_update().get(pk=self.school_id)
                last = (
                    Submission.objects
                    .filter(school_id=self.school_id)
                    .aggregate(Max("school_submission_number"))
                    ["school_submission_number__max"]
                ) or 0
                self.school_submission_number = last + 1
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        num = self.school_submission_number
        return f"{self.school.slug} #{num}" if num else f"{self.school.slug} submission #{self.id}"
    
    def student_display_name(self) -> str:
        """
        Best-effort extraction of a student/applicant name from dynamic JSON.
        Works across our current YAMLs and is easy to extend later.
        """
        data = self.data or {}

        # Common patterns in our configs
        first = data.get("student_first_name") or data.get("first_name") or data.get("child_first_name")
        last = data.get("student_last_name") or data.get("last_name") or data.get("child_last_name")

        if first or last:
            return f"{first or ''} {last or ''}".strip()

        # TSCA
        applicant = data.get("applicant_name") or data.get("student_name")
        if applicant:
            return str(applicant).strip()

        return ""

    def program_display_name(self, label_map: dict | None = None, *, fixed_label: str | None = None) -> str:
        """Bulk callers pass the resolved form label (empty string when absent)."""
        data = self.data or {}
        label_map = label_map or {}

        # If the program FK is set, use it directly — most reliable for DB-backed programs.
        if self.program_id and self.program:
            return self.program.name

        # Kimberlas: class_name
        if data.get("class_name"):
            raw = data.get("class_name")
            # Try to convert value -> label using YAML option map
            return resolve_label("class_name", raw, label_map) or str(raw)

        # Dancemaker: dance_style (+ skill_level)
        if data.get("dance_style") and data.get("skill_level"):
            dance = data.get("dance_style")
            level = data.get("skill_level")

            dance_label = resolve_label("dance_style", dance, label_map) or str(dance)
            level_label = resolve_label("skill_level", level, label_map) or str(level)

            return f"{dance_label} ({level_label})"

        if data.get("dance_style"):
            raw = data.get("dance_style")
            return resolve_label("dance_style", raw, label_map) or str(raw)

        if fixed_label is None:
            fixed_label = fixed_program_label(load_school_config(self.school.slug))
        if fixed_label:
            return fixed_label
        
        # Enrollment Request Demo (and any other simple “single select program” YAML)
        if data.get("interested_in"):
            raw = data.get("interested_in")
            return resolve_label("interested_in", raw, label_map) or str(raw)

        # Backward-compat if any configs used this older key
        if data.get("program_interest"):
            raw = data.get("program_interest")
            return resolve_label("program_interest", raw, label_map) or str(raw)

        # Multi-form demo (program + optional experience level)
        if data.get("program"):
            program_raw = data.get("program")
            program_label = resolve_label("program", program_raw, label_map) or str(program_raw)

            level_raw = (data.get("experience_level") or "").strip()
            if level_raw:
                level_label = resolve_label("experience_level", level_raw, label_map) or str(level_raw)
                return f"{program_label} ({level_label})"

            return program_label
        
        return ""


def submission_upload_path(instance, filename: str) -> str:
    """
    Keep uploads organized by school + submission id.
    Example: uploads/dancemaker-studio/12345/<uuid>__waiver.pdf
    """
    safe_name = os.path.basename(filename or "upload")
    return f"uploads/{instance.submission.school.slug}/{instance.submission_id}/{uuid.uuid4().hex}__{safe_name}"


class SubmissionFile(models.Model):
    submission = models.ForeignKey(
        "Submission",
        on_delete=models.CASCADE,
        related_name="files",
    )

    # Matches the YAML field key (ex: "proof_of_residency")
    field_key = models.CharField(max_length=120)

    file = models.FileField(upload_to=submission_upload_path)

    original_name = models.CharField(max_length=255, blank=True, default="")
    content_type = models.CharField(max_length=120, blank=True, default="")
    size_bytes = models.BigIntegerField(default=0)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"{self.submission.school.slug} #{self.submission_id} {self.field_key}"
    

# ---------------------------------------------------------------------------
# DraftSubmission — save-and-resume magic link drafts
# ---------------------------------------------------------------------------

_DRAFT_EXPIRY_DAYS = 7


def _generate_draft_token() -> str:
    # token_urlsafe(32) produces ~43 chars; max_length=128 gives headroom for future rotation
    return secrets.token_urlsafe(32)


def _default_token_expires_at():
    return timezone.now() + timedelta(days=_DRAFT_EXPIRY_DAYS)


class DraftSubmission(models.Model):
    """
    Persists a partially-completed application so the applicant can resume
    via a magic-link email.  On final submit the draft is NOT deleted —
    submitted_at is set instead, allowing the link to render "already submitted."
    Expired/submitted drafts are candidates for periodic cleanup.

    Security note: the raw token is stored (not hashed).  This is an accepted
    MVP tradeoff — enrollment data is low-sensitivity and the token is
    short-lived (7 days).  Future: HMAC-SHA256 if sensitivity increases.
    """

    school = models.ForeignKey(
        "School", on_delete=models.CASCADE, related_name="draft_submissions"
    )
    # Mirrors Submission.form_key: "default" for single-form, "multi" for multi-form
    form_key = models.CharField(max_length=64, default="default")
    data = models.JSONField(default=dict)

    # token_urlsafe(32) ≈ 43 chars; 128 gives ample headroom for future rotation
    token = models.CharField(
        max_length=128, unique=True, db_index=True, default=_generate_draft_token
    )
    token_expires_at = models.DateTimeField(default=_default_token_expires_at)

    # Admin-initiated enrollment: link back to the Lead that started this draft.
    # Nullable — family-initiated drafts have no lead. SET_NULL so draft survives lead deletion.
    # Used for: (1) idempotent draft reuse, (2) bypassing save_resume_enabled in resume_draft_view.
    lead = models.ForeignKey(
        "Lead",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="enrollment_drafts",
    )

    # Cached applicant email — used to send/resend the magic link
    email = models.CharField(max_length=254, blank=True, default="")
    # Multi-form only: last completed step key; blank = not past step 1
    last_form_key = models.CharField(max_length=64, blank=True, default="")
    # Throttle: don't resend email more than once per cooldown window
    last_email_sent_at = models.DateTimeField(null=True, blank=True)
    # Set on successful final submit (draft kept so link shows "already submitted")
    submitted_at = models.DateTimeField(null=True, blank=True)

    # Immutable quote and provider identity for retrying the same application fee.
    payment_quote = models.JSONField(default=dict, blank=True)
    payment_intent_id = models.CharField(max_length=255, null=True, blank=True, unique=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["token"]),
            models.Index(fields=["token_expires_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "lead"],
                condition=Q(submitted_at__isnull=True),
                name="unique_active_draft_per_lead",
            ),
        ]

    def is_expired(self) -> bool:
        return timezone.now() > self.token_expires_at

    def is_submitted(self) -> bool:
        return self.submitted_at is not None

    def extend_expiry(self) -> None:
        """Reset the 7-day expiry window. Call before each save."""
        self.token_expires_at = timezone.now() + timedelta(days=_DRAFT_EXPIRY_DAYS)

    def __str__(self) -> str:
        return f"Draft {self.school.slug} / {self.email or 'no-email'} ({self.form_key})"


# ---------------------------------------------------------------------------
# Lead — pre-application interest capture
# ---------------------------------------------------------------------------

LEAD_STATUS_NEW = "new"
LEAD_STATUS_CONTACTED = "contacted"
LEAD_STATUS_TRIAL_SCHEDULED = "trial_scheduled"
LEAD_STATUS_TRIAL_COMPLETED = "trial_completed"
LEAD_STATUS_ENROLLED = "enrolled"
LEAD_STATUS_LOST = "lost"

LEAD_STATUS_CHOICES = [
    (LEAD_STATUS_NEW, "New"),
    (LEAD_STATUS_CONTACTED, "Contacted"),
    (LEAD_STATUS_TRIAL_SCHEDULED, "Trial Scheduled"),
    (LEAD_STATUS_TRIAL_COMPLETED, "Trial Completed"),
    (LEAD_STATUS_ENROLLED, "Enrolled"),
    (LEAD_STATUS_LOST, "Lost"),
]

LEAD_SOURCE_CHOICES = [
    ("website", "Website"),
    ("referral", "Referral"),
    ("social", "Social Media"),
    ("walk_in", "Walk-in"),
    ("phone", "Phone"),
    ("event", "Event"),
    ("other", "Other"),
    ("manual", "Manual Entry"),
    ("website_lead_form", "Lead Form"),   # public /lead/ form
    ("webhook", "Webhook"),               # external webhook intake
]


class Lead(models.Model):
    """
    Pre-application interest record. A family can have multiple inquiries
    at one school. Normalized email is indexed for lookup, not unique.
    """

    # Identity
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="leads")
    public_id = models.CharField(
        max_length=16,
        unique=True,
        editable=False,
        db_index=True,
        blank=True,
    )
    name = models.CharField(max_length=200)
    email = models.EmailField()
    phone = models.CharField(max_length=50, blank=True, default="")

    # Normalized for dedup + search
    normalized_email = models.EmailField(db_index=True)
    normalized_phone = models.CharField(max_length=50, blank=True, default="", db_index=True)

    # Interest
    interested_in_label = models.CharField(max_length=200, blank=True, default="")
    interested_in_value = models.CharField(max_length=200, blank=True, default="")

    # Attribution
    source = models.CharField(
        max_length=50,
        choices=LEAD_SOURCE_CHOICES,
        blank=True,
        default="website",
    )
    utm_source = models.CharField(max_length=100, blank=True, default="")
    utm_medium = models.CharField(max_length=100, blank=True, default="")
    utm_campaign = models.CharField(max_length=100, blank=True, default="")

    # Pipeline
    status = models.CharField(
        max_length=40,
        choices=LEAD_STATUS_CHOICES,
        default=LEAD_STATUS_NEW,
        db_index=True,
    )
    notes = models.TextField(blank=True, default="")
    last_contacted_at = models.DateTimeField(null=True, blank=True)
    next_follow_up_at = models.DateTimeField(null=True, blank=True)
    lost_reason = models.CharField(max_length=255, blank=True, default="")

    # Which named lead form produced this record ("" = legacy /lead/ route)
    form_key = models.CharField(max_length=100, blank=True, default="", db_index=True)

    # Extra data: message, student_name, src param, webhook extras
    data = models.JSONField(default=dict, blank=True)

    # Conversion (Feature 6 will populate these)
    converted_submission = models.ForeignKey(
        "Submission",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="converted_leads",
    )
    converted_at = models.DateTimeField(null=True, blank=True)

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = []
        indexes = [
            models.Index(fields=["school", "status"]),
            models.Index(fields=["school", "normalized_email"]),
            models.Index(fields=["school", "created_at"]),
            models.Index(fields=["school", "next_follow_up_at"]),
            models.Index(fields=["school", "status", "next_follow_up_at"]),
        ]

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = generate_public_id()
        self.normalized_email = (self.email or "").lower().strip()
        self.normalized_phone = re.sub(r"\D", "", self.phone or "")
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class AdminAuditLog(models.Model):
    class Source(models.TextChoices):
        STAFF = "staff", "Staff"
        CUSTOMER = "customer", "Customer"
        SYSTEM = "system", "System"
        SCHEDULED = "scheduled", "Scheduled job"
        IMPORT = "import", "Import"
        SCRIPT = "script", "Admin script"
        VISITOR = "visitor", "Unauthenticated visitor"
        UNKNOWN = "unknown", "Unknown"

    actor_type = models.CharField(max_length=16, choices=Source.choices, default=Source.UNKNOWN,
                                  db_default="unknown", db_index=True)
    actor_username = models.CharField(max_length=150, blank=True, default="", db_default="")
    actor_reference = models.CharField(max_length=64, blank=True, default="", db_default="")
    environment = models.CharField(max_length=16, default="unknown", db_default="unknown", db_index=True,
        choices=(("production", "Production"), ("demo", "Demo"), ("unknown", "Unclassified legacy")))
    ACTION_ADD = "add"
    ACTION_CHANGE = "change"
    ACTION_DELETE = "delete"
    ACTION_ACTION = "action"  # e.g. export_csv

    ACTION_CHOICES = (
        (ACTION_ADD, "Add"),
        (ACTION_CHANGE, "Change"),
        (ACTION_DELETE, "Delete"),
        (ACTION_ACTION, "Action"),
    )

    created_at = models.DateTimeField(auto_now_add=True)

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="admin_audit_logs",
    )

    action = models.CharField(max_length=16, choices=ACTION_CHOICES)

    # What object was affected
    model_label = models.CharField(max_length=128)  # e.g. "core.Submission"
    object_id = models.CharField(max_length=64, blank=True, default="")
    object_repr = models.TextField(blank=True, default="")

    # What changed
    changes = models.JSONField(default=dict, blank=True)  # {"field": {"from": x, "to": y}}

    # Request context
    path = models.TextField(blank=True, default="")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True, default="")

    # Any extra metadata (counts, filters, etc.)
    extra = models.JSONField(default=dict, blank=True)

    _MODEL_LABEL_MAP = {
        "auth.user": "User",
        "core.opserror": "Error",
        "scheduling.partyrequest": "Party request",
        "scheduling.schedulingprofile": "Scheduling profile",
        "scheduling.session": "Session",
        "scheduling.reservation": "Reservation",
        "scheduling.squareconnection": "Square connection",
        "scheduling.lessonbooking": "Lesson booking",
        "scheduling.workshoprequest": "Workshop request",
        "core.school": "School",
        "core.submission": "Submission",
        "core.submissiondraft": "Draft",
        "core.lead": "Lead",
        "core.schoolprogram": "Program",
        "core.schoolsession": "Session",
        "core.schoolemailtemplate": "Email Template",
        "core.schooladminmembership": "Team Member",
        "core.demoaccesstoken": "Access Token",
        "core.adminauditlog": "Audit Log",
    }

    class Meta:
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.created_at} {self.action} {self.model_label}#{self.object_id}"

    def save(self, *args, **kwargs):
        if self._state.adding and self.actor_id is not None:
            self.actor_type = self.Source.STAFF
            self.actor_username = self.actor.get_username()
            self.actor_reference = str(self.actor_id)
        if self._state.adding and self.environment == "unknown":
            from core.services.audit_environment import infer_environment
            self.environment = infer_environment(self, using=kwargs.get("using") or "default")
        super().save(*args, **kwargs)

    @property
    def actor_label(self):
        if self.actor_username:
            return self.actor_username
        if self.actor_id:
            return self.actor.get_username()
        if self.actor_type == self.Source.IMPORT and (self.extra or {}).get("source") == "wix":
            return "Wix import"
        return self.get_actor_type_display()

    @property
    def change_rows(self):
        from core.services.audit_display import change_rows
        return change_rows(self.changes, self.extra)

    @property
    def human_model_label(self) -> str:
        return self._MODEL_LABEL_MAP.get(self.model_label.lower(), self.model_label)

    @property
    def human_summary(self) -> str:
        extra = self.extra or {}
        changes = self.changes or {}
        name = extra.get("name", "")
        if self.model_label.startswith("scheduling.") and isinstance(changes, dict):
            from core.services.audit_display import booking_summary
            summary = booking_summary(changes)
            if summary:
                return summary

        if name == "audit_level_updated":
            return "Audit logging level changed"

        if name == "page_view":
            page = extra.get("page", "")
            student = extra.get("student", "")
            labels = {
                "dashboard": "Viewed dashboard",
                "submissions_list": "Viewed submissions list",
                "submission_detail": f"Viewed submission — {student}" if student else "Viewed submission detail",
                "leads_list": "Viewed leads list",
                "reports": "Viewed reports",
            }
            return labels.get(page, f"Viewed {page}" if page else "Page view")

        if name == "demo_access":
            return "One-click login"

        if name == "demo_access_fail":
            return "One-click login failed: " + extra.get("reason", "Unknown reason")

        if name == "lead_created":
            lead_name = extra.get("lead_name", "")
            source = extra.get("source", "")
            return f"Created lead — {lead_name}" if lead_name else f"Created lead ({source})" if source else "Created lead"

        if name == "lead_created_from_public_form":
            program = extra.get("program", "")
            return f"Lead submitted via website — {program}" if program else "Lead submitted via website"

        if name == "lead_status_update":
            from_s = extra.get("from", "")
            to_s = extra.get("to", "")
            if from_s and to_s:
                return f"Lead status: {from_s} → {to_s}"
            return "Lead status changed"

        if name == "inline_status_update":
            status_change = changes.get("status", {})
            from_s = status_change.get("from", "")
            to_s = status_change.get("to", "")
            if from_s and to_s:
                return f"Status: {from_s} → {to_s}"
            return "Status updated"

        if name == "status_update":
            from_s = extra.get("from", "")
            to_s = extra.get("to", "")
            if from_s and to_s:
                return f"Status: {from_s} → {to_s}"
            return "Status changed"

        if name == "lead_update":
            changed = extra.get("changed", [])
            if changed:
                fields = ", ".join(c.get("field", "?") for c in changed[:3])
                suffix = f" (+{len(changed) - 3} more)" if len(changed) > 3 else ""
                return f"Edited lead — {fields}{suffix}"
            return "Edited lead"

        if name == "submission_update":
            fields = extra.get("fields", [])
            if fields:
                return f"Edited — {', '.join(fields)}"
            return "Edited submission"

        if name == "program_created":
            prog = extra.get("program_name", "")
            return f"Created program — {prog}" if prog else "Created program"

        if name in ("program_edited", "program_auto_enroll_changed",
                    "program_capacity_changed", "program_waitlist_changed"):
            prog = extra.get("program_name", "")
            labels = {
                "program_edited": "Edited program",
                "program_auto_enroll_changed": "Changed auto-enroll",
                "program_capacity_changed": "Changed capacity",
                "program_waitlist_changed": "Changed waitlist setting",
            }
            label = labels.get(name, "Updated program")
            return f"{label} — {prog}" if prog else label

        if name == "program_deleted":
            prog = extra.get("program_name", "")
            return f"Deleted program — {prog}" if prog else "Deleted program"

        if name == "email_template_created":
            return "Created email template"

        if name in ("email_template_updated", "email_template_edited"):
            return "Edited email template"

        if name == "email_template_deleted":
            return "Deleted email template"

        if name == "manual_message_sent":
            subject = extra.get("subject", "")
            to = extra.get("to", "")
            if subject and to:
                return f'Sent email to {to} — “{subject}”'
            if subject:
                return f'Sent email — “{subject}”'
            return "Sent email"

        if name == "update_smtp":
            host = extra.get("host", "")
            if host and host != "(cleared)":
                return f"Updated SMTP — {host}"
            return "Cleared SMTP settings"

        if name == "clear_smtp":
            return "Cleared SMTP settings"

        if name == "acknowledge_schedule_change":
            return "Acknowledged scheduling change request"

        if name == "follow_up_set":
            date = extra.get("date", "")
            return f"Set follow-up — {date}" if date else "Set follow-up"

        if name == "generate_ai_summary":
            return "Generated AI summary"

        if name == "post_public_note":
            return "Added internal note"

        if name == "start_enrollment":
            return "Started enrollment from lead"

        if name == "member_added":
            username = extra.get("username", extra.get("email", ""))
            return f"Added team member — {username}" if username else "Added team member"

        if name == "member_removed":
            username = extra.get("username", extra.get("email", ""))
            return f"Removed team member — {username}" if username else "Removed team member"

        if name == "member_role_changed":
            username = extra.get("username", "")
            role = extra.get("new_role", extra.get("role", ""))
            if username and role:
                return f"Changed {username} role to {role}"
            return "Changed team member role"

        if name == "convert_demo":
            return "Converted demo to customer"

        if name == "login_ok":
            return "Logged in"

        if name == "login_fail":
            attempted = extra.get("username_attempted", "")
            summary = f"Login failed — {attempted}" if attempted else "Login failed"
            return f"{summary}: {extra['reason']}" if extra.get("reason") else summary

        if name == "ops_password_reset":
            return "Reset user password (ops)"

        if name == "auto_enrolled":
            return "Auto-enrolled (capacity available)"

        if name == "auto_waitlisted":
            return "Auto-waitlisted (at capacity)"

        if name == "export":
            count = extra.get("count", "")
            return f"Exported {count} submissions" if count else "Exported submissions"

        if name:
            return name.replace("_", " ").title()

        if self.action == "change" and changes:
            fields = ", ".join(changes.keys())
            return f"Changed: {fields}"
        if self.action == "add":
            return "Created"
        if self.action == "delete":
            return "Deleted"

        return "—"


DEMO_TOKEN_DAYS = 14


class DemoAccessToken(models.Model):
    """
    Magic-link token for one-click login.
    purpose="demo": prospect demo access (uses demo domain, shows demo banner).
    purpose="onboarding": real admin login after conversion (uses app domain, no banner).
    """

    PURPOSE_DEMO = "demo"
    PURPOSE_ONBOARDING = "onboarding"
    PURPOSE_CHOICES = [(PURPOSE_DEMO, "Demo"), (PURPOSE_ONBOARDING, "Onboarding")]

    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="demo_tokens")
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    last_used_at = models.DateTimeField(null=True, blank=True)
    pages_visited = models.JSONField(default=list, blank=True)
    purpose = models.CharField(max_length=20, choices=PURPOSE_CHOICES, default=PURPOSE_DEMO)
    destination = models.CharField(max_length=16, default="enrollment", db_default="enrollment",
        choices=(("enrollment", "Enrollment"), ("scheduling", "Scheduling")))
    recipient = models.ForeignKey(User, null=True, blank=True, on_delete=models.CASCADE,
        related_name="portal_access_tokens")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"DemoToken({self.school.slug}, {self.purpose}, expires {self.expires_at.date()})"

    @property
    def is_expired(self) -> bool:
        return timezone.now() >= self.expires_at

    @property
    def days_remaining(self) -> int:
        delta = self.expires_at - timezone.now()
        return max(0, delta.days)


class OnboardingChecklistItem(models.Model):
    ITEMS = [
        ("school_created", "School created"),
        ("plan_configured", "Plan configured"),
        ("trial_configured", "Trial configured"),
        ("admin_invited", "Admin user invited"),
        ("team_access_configured", "Team access configured"),
        ("branding_configured", "Branding configured"),
        ("programs_configured", "Programs configured"),
        ("workflows_configured", "Enrollment workflows configured"),
        ("payment_configured", "Payment workflow configured"),
        ("email_templates_reviewed", "Email templates reviewed"),
        ("lead_capture_configured", "Lead capture configured"),
        ("website_integration_complete", "Website integration complete"),
        ("test_submission_completed", "Test submission completed"),
        ("email_delivery_verified", "Email delivery verified"),
        ("reports_verified", "Reports verified"),
        ("production_workspace_verified", "Production workspace verified"),
        ("capabilities_reviewed", "Enabled features and launch data reviewed"),
        ("scheduling_verified", "Booking schedule and policies verified"),
        ("live_payment_verified", "Payment launch verified"),
        ("recovery_verified", "Payment recovery and webhooks verified"),
        ("release_verified", "Tested release and rollback verified"),
        ("customer_approved", "Customer launch approval recorded"),
        ("school_marked_live", "School marked Live"),
    ]
    ITEM_LABELS = dict(ITEMS)

    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="onboarding_items")
    item = models.CharField(max_length=50, choices=ITEMS)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["school", "item"], name="unique_school_onboarding_item")
        ]

    def __str__(self) -> str:
        return f"{self.school.slug} — {self.item}"


class DemoArchive(models.Model):
    """Lightweight snapshot of demo data taken before conversion (rollback insurance)."""

    school = models.OneToOneField(School, on_delete=models.CASCADE, related_name="demo_archive")
    archived_at = models.DateTimeField(auto_now_add=True)
    archived_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    submissions_json = models.JSONField(default=list)
    leads_json = models.JSONField(default=list)
    config_yaml = models.TextField(blank=True)

    class Meta:
        verbose_name = "Demo Archive"

    def __str__(self) -> str:
        return f"DemoArchive({self.school.slug}, {self.archived_at.date()})"


class OpsError(models.Model):
    """Latest safe context per failure group. Technical details belong in Sentry."""
    fingerprint = models.CharField(max_length=64, unique=True)
    environment = models.CharField(max_length=16)
    school = models.ForeignKey(School, null=True, on_delete=models.SET_NULL)
    reference = models.UUIDField(db_index=True)
    summary = models.CharField(max_length=160)
    source = models.CharField(max_length=200)
    screen = models.CharField(max_length=150, blank=True)
    exception_type = models.CharField(max_length=100, blank=True)
    actor_username = models.CharField(max_length=150, blank=True)
    severity = models.CharField(max_length=16)
    first_seen = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now, db_index=True)
    occurrences = models.PositiveBigIntegerField(default=1)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.CharField(max_length=150, blank=True)


class OpsIncident(models.Model):
    SEV_CRITICAL = "critical"
    SEV_HIGH = "high"
    SEV_MEDIUM = "medium"
    SEV_LOW = "low"
    SEVERITY_CHOICES = [
        (SEV_CRITICAL, "Critical"),
        (SEV_HIGH, "High"),
        (SEV_MEDIUM, "Medium"),
        (SEV_LOW, "Low"),
    ]

    STATUS_OPEN = "open"
    STATUS_MONITORING = "monitoring"
    STATUS_RESOLVED = "resolved"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_MONITORING, "Monitoring"),
        (STATUS_RESOLVED, "Resolved"),
    ]

    title = models.CharField(max_length=200)
    occurred_at = models.DateTimeField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)
    severity = models.CharField(max_length=16, choices=SEVERITY_CHOICES, default=SEV_MEDIUM, db_index=True)

    affected_school = models.ForeignKey(
        "School", null=True, blank=True, on_delete=models.SET_NULL, related_name="incidents"
    )
    affected_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="incidents_as_affected"
    )

    symptoms = models.TextField(help_text="What was reported or observed.")
    root_cause = models.TextField(blank=True)
    resolution = models.TextField(blank=True)
    prevention_notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="incidents_created"
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-occurred_at"]

    def __str__(self):
        return f"[{self.severity}] {self.title}"

    # StatusBadge tones (templates/ui/badge.html); colours live in the design-system tokens.
    SEVERITY_TONES = {SEV_CRITICAL: "danger", SEV_HIGH: "danger", SEV_MEDIUM: "warning", SEV_LOW: "info"}
    STATUS_TONES = {STATUS_OPEN: "warning", STATUS_MONITORING: "info", STATUS_RESOLVED: "success"}

    def severity_tone(self):
        return self.SEVERITY_TONES.get(self.severity, "")

    def status_tone(self):
        return self.STATUS_TONES.get(self.status, "")


# ── Broadcast ─────────────────────────────────────────────────────────────────

class BroadcastMessage(models.Model):
    """
    One broadcast send action and its recipient snapshot. Tagged sends reserve
    this record before delivery; compose drafts remain in the session.
    """
    school = models.ForeignKey(
        "School", on_delete=models.CASCADE, related_name="broadcasts"
    )
    subject = models.CharField(max_length=500)
    body = models.TextField()
    cc_email = models.CharField(max_length=500, blank=True, default="")
    bcc_email = models.CharField(max_length=500, blank=True, default="")

    # Which audience sources were included
    include_leads = models.BooleanField(default=False)
    include_submissions = models.BooleanField(default=False)

    # Filter snapshots stored at send time for display in sent history
    leads_filter = models.JSONField(default=dict)
    submissions_filter = models.JSONField(default=dict)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True, blank=True,
        on_delete=models.SET_NULL,
        related_name="broadcasts_created",
    )
    sent_at = models.DateTimeField(auto_now_add=True)
    recipient_count = models.IntegerField(default=0)
    sent_count = models.IntegerField(default=0)
    skipped_count = models.IntegerField(default=0)
    failed_count = models.IntegerField(default=0)
    send_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    delivery_state = models.CharField(max_length=20, default="complete", choices=[
        ("complete", "Complete"), ("started", "Delivery started"), ("review", "Needs review"),
    ])

    class Meta:
        ordering = ["-sent_at"]

    def __str__(self) -> str:
        return f"{self.school.slug} — {self.subject[:60]}"

    def audience_label(self) -> str:
        parts = []
        if self.include_leads:
            lf = self.leads_filter or {}
            tokens = list(lf.get("statuses", [])) + list(lf.get("programs", []))
            parts.append("Leads" + (f" ({', '.join(tokens[:3])})" if tokens else ""))
        if self.include_submissions:
            sf = self.submissions_filter or {}
            tokens = list(sf.get("programs", []))
            parts.append("Submissions" + (f" ({', '.join(tokens[:3])})" if tokens else ""))
            if sf.get("tag_labels"):
                label = "Tags (all)" if sf.get("tag_match") == "all" else "Tags"
                parts.append(f"{label}: {', '.join(sf['tag_labels'])}")
        return " + ".join(parts) or "—"


class BroadcastRecipient(models.Model):
    SOURCE_LEAD = "lead"
    SOURCE_SUBMISSION = "submission"
    SOURCE_CHOICES = [
        (SOURCE_LEAD, "Lead"),
        (SOURCE_SUBMISSION, "Submission"),
        ("manual", "Email address"),
    ]

    STATUS_SENT = "sent"
    STATUS_SKIPPED = "skipped"
    STATUS_FAILED = "failed"
    STATUS_PENDING = "pending"
    STATUS_UNCONFIRMED = "unconfirmed"
    STATUS_CHOICES = [
        (STATUS_SENT, "Sent"),
        (STATUS_SKIPPED, "Skipped"),
        (STATUS_FAILED, "Failed"),
        (STATUS_PENDING, "Not attempted"),
        (STATUS_UNCONFIRMED, "Delivery unconfirmed"),
    ]

    broadcast = models.ForeignKey(
        BroadcastMessage, on_delete=models.CASCADE, related_name="recipients"
    )
    email = models.CharField(max_length=500)
    name = models.CharField(max_length=300, blank=True, default="")
    source = models.CharField(max_length=16, choices=SOURCE_CHOICES)
    source_id = models.IntegerField(null=True, blank=True)
    merge_data = models.JSONField(default=dict)
    status = models.CharField(
        max_length=16, choices=STATUS_CHOICES, default=STATUS_SENT
    )
    skipped_reason = models.CharField(max_length=200, blank=True, default="")

    class Meta:
        ordering = ["name", "email"]

    def __str__(self) -> str:
        return f"{self.email} ({self.status})"
