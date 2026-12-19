"""Only the scoped Ops preview may change an existing school's access."""
import json
from copy import copy

from django import forms
from django.utils import timezone
from django.utils.crypto import salted_hmac

from core.design_system.forms import PontoraFormRenderer
from core.forms_trial import validate_deferred_trial_edit
from core.models import AdminAuditLog
from core.services import feature_flags as ff
from core.services.audit_display import flag_diff
from core.services.ops_access import feature_rows
from scheduling.features import first_owners, valid_workspace_team, workspace_hold, workspace_team
from scheduling.school_navigation import INVENTORY_FLAG, school_policy


def validate_access_fields(form, values):
    school = form.instance
    proposed = form.data.get("plan", school.plan)
    validate_deferred_trial_edit(school, {**values, "plan": proposed})
    if school.pk and proposed != school.plan:
        form.add_error("plan" if "plan" in form.fields else None, "Manage plan changes under School access in Ops.")
    # Pre-upgrade forms sometimes posted an empty object. It must never clear a flag.
    if form.data.get("feature_flags") not in (None, "", "{}", {}):
        raise forms.ValidationError(
            "Use School Email Delivery for email, or School access for feature changes in Ops."
        )


def review_key(*state):
    # Bind the decision to one actor and snapshot without sending extension data to the browser.
    return salted_hmac("ops.access", json.dumps(state, sort_keys=True, default=str), algorithm="sha256").hexdigest()


class SchoolAccessForm(forms.Form):
    default_renderer = PontoraFormRenderer
    plan = forms.ChoiceField(choices=ff.PLAN_CHOICES)
    reason = forms.ChoiceField(choices=[
        ("", "Select reason"), ("agreement", "Approved agreement"),
        ("correction", "Access correction"), ("review", "Demo review"),
    ])
    choices = (("inherit", "Use default"), ("on", "On"), ("off", "Off"))

    def __init__(self, school, actor, data=None, *, schedule):
        self.school = school
        self.schedule = schedule
        # Restoring the original flags must not revive a previous confirmation.
        last_edit = AdminAuditLog.objects.filter(
            model_label="core.school", object_id=str(school.pk), action="change",
        ).order_by("-pk").values_list("pk", flat=True).first()
        self.revision = review_key(
            actor.pk, school.pk, last_edit, school.slug, school.is_demo, school.is_active, school.plan,
            school.trial_requires_activation, school.trial_started_at, school.trial_end_date,
            school.trial_duration_days, school.is_trial_expired, school.payment_grace_ends_at,
            school.is_payment_access_expired, school.feature_flags, school.stripe_subscription_id,
            (schedule["profile"].pk, schedule["profile"].enabled, schedule.get("inventory")) if schedule else None,
        )
        super().__init__(data=data, initial={"plan": school.plan})
        if schedule is None and school.is_active and school.feature_flags.get(INVENTORY_FLAG, False) is False:
            self.fields["prepare_scheduling"] = forms.ChoiceField(
                label="Scheduling & Booking", initial="keep",
                choices=[("keep", "No workspace"), ("prepare", "Prepare inactive workspace")],
                help_text="Preparation does not give staff access or open public bookings.",
            )
        if schedule and not schedule.get("invalid") and not schedule["inventory_invalid"]:
            self._workspace_field(schedule["profile"], self.data.get("workspace"))
            choices = [("on", "On"), ("off", "Off")]
            initial = "on" if schedule["inventory"] else "off"
            if schedule["inventory_legacy"]:
                choices.insert(0, ("keep", f"Keep current access ({initial})"))
                initial = "keep"
            self.fields[INVENTORY_FLAG] = forms.ChoiceField(
                label="Inventory", choices=choices, initial=initial,
                help_text="Controls staff access to catalogs and stock. Location stock checks stay separate.",
            )
        self.rows = list(feature_rows(school.plan, school.feature_flags))
        for row in self.rows:
            key = row["key"]
            if row["invalid"] or key in {ff.SCHOOL_EMAIL_FLAG, "ai_summary_enabled"}:
                continue
            value = row["override"]
            self.fields[key] = forms.ChoiceField(
                label=row["label"], choices=self.choices,
                initial="inherit" if value is None else ("on" if value else "off"),
            )

    def _workspace_field(self, profile, requested):
        self.workspace_hold = workspace_hold(profile, self.schedule["navigation"])
        if self.workspace_hold:
            return
        self.team = workspace_team(profile, requested)
        self.locations = dict(profile.locations.order_by("pk").values_list("pk", "name"))
        choices = [("keep", "Keep on" if profile.enabled else "Keep off")]
        if self.team:
            if not valid_workspace_team(self.team, self.locations):
                self.workspace_hold = "Check location assignments and keep an active owner with all locations."
                return
            choices.append(("off", "Turn off") if profile.enabled else ("on", "Restore team access"))
        else:
            self.owners = {str(member.user_id): member for member in first_owners(profile, requested)}
            if not self.owners:
                self.workspace_hold = "Review team access first. Setup needs an eligible owner with all locations."
                return
            choices.extend((key, f"Turn on for {member.user.username}") for key, member in self.owners.items())
        self.fields["workspace"] = forms.ChoiceField(
            label="Scheduling & Booking", initial="keep", choices=choices,
            help_text="Workspace access only. Review workflow grants separately.",
        )

    def clean(self):
        data = super().clean()
        allowed = {"action", "approval", "revision", "csrfmiddlewaretoken"} | self.fields.keys()
        if (set(self.data) - allowed or any(len(self.data.getlist(k)) != 1 for k in self.data)):
            raise forms.ValidationError("Unexpected access fields. Reopen School access.")
        if self.errors:
            return data
        school = self.school
        validate_deferred_trial_edit(school, data)
        plan = data["plan"]
        if plan == ff.PLAN_TRIAL and not school.is_trial_plan and not school.is_demo:
            # Project School.save's automatic start without changing the current account.
            trial = copy(school)
            trial.plan = plan
            trial.trial_started_at = trial.trial_started_at or timezone.now()
            if trial.is_trial_expired:
                raise forms.ValidationError(
                    "The trial would already be expired. Review the trial end date before switching plans."
                )
        self.plan_label = dict(ff.PLAN_CHOICES)[plan]
        flags = school.feature_flags.copy()
        if INVENTORY_FLAG in self.fields and data[INVENTORY_FLAG] != "keep":
            enabled = data[INVENTORY_FLAG] == "on"
            if not enabled and self.schedule["inventory"]:
                from scheduling.inventory_control import validate_inventory_pause
                validate_inventory_pause(self.schedule["profile"])
            flags[INVENTORY_FLAG] = enabled
            if school.feature_flags.get(INVENTORY_FLAG) != enabled:
                self.inventory_change = "On" if enabled else "Off"
        for row in self.rows:
            key = row["key"]
            if key not in data:
                continue
            if data[key] == "inherit":
                flags.pop(key, None)
            else:
                flags[key] = data[key] == "on"
        effective = ff.merge_flags(plan=plan, overrides=flags)
        if effective[ff.SCHOOL_EMAIL_FLAG] != school.allows_email():
            raise forms.ValidationError("Review email delivery separately before changing this plan.")
        if effective["ai_summary_enabled"] and not school.features.ai_summary_enabled:
            if "ai_summary_enabled" in flags:
                raise forms.ValidationError("Review the existing AI exception before changing this plan.")
            # Never add AI access just by upgrading. This pin is visible in preview and history.
            flags["ai_summary_enabled"] = False
        if (flags.get("leads_conversion_enabled") is True and not effective["leads_enabled"]
                and (school.features.leads_enabled or school.feature_flags.get("leads_conversion_enabled") is not True)):
            raise forms.ValidationError("Lead conversion tracking requires Leads Pipeline. Remove its On override first.")
        self.changes = {}
        workspace_state = None
        if data.get("workspace", "keep") != "keep":
            if plan != school.plan or flag_diff(school.feature_flags, flags):
                raise forms.ValidationError("Change scheduling separately from plan or access changes.")
            profile = self.schedule["profile"]
            self.initial_owner = not self.team
            team_state = [(m.pk, m.user_id, m.user.username, m.user.email, m.role, m.is_active,
                           m.user.is_active, m.all_locations, sorted(loc.pk for loc in m.locations.all()))
                          for m in self.team]
            workspace_state = (profile.capabilities, profile.payment_provider, self.schedule["navigation"],
                               self.locations, team_state)
            self.changes["scheduling_enabled"] = {"old": self.schedule["profile"].enabled,
                                                  "new": data["workspace"] != "off"}
            if self.initial_owner:
                member = self.owners[data["workspace"]]
                self.workspace_owner = member.user
                team_state.append((member.pk, member.user_id, member.user.username, member.user.email))
                self.changes["initial_scheduling_owner_id"] = {"old": None, "new": member.user_id}
        if data.get("prepare_scheduling") == "prepare":
            if plan != school.plan or flag_diff(school.feature_flags, flags):
                raise forms.ValidationError("Prepare scheduling separately from plan or access changes.")
            school_policy(school)
            # Never inherit the legacy inventory default on a newly provisioned workspace.
            flags[INVENTORY_FLAG] = False
            self.changes["scheduling_profile"] = {"old": "absent", "new": "inactive"}
        self.flags = flags
        if school.plan != plan:
            self.changes["plan"] = {"old": school.plan, "new": plan}
        overrides = flag_diff(school.feature_flags, flags)
        if overrides:
            self.changes["feature_flags"] = overrides
        self.impact = [dict(new, previous=old) for old, new in zip(self.rows, feature_rows(plan, flags))
                       if old != new]
        self.approval = review_key(self.revision, data, self.impact, workspace_state)
        return data
