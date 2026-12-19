from django.contrib import admin
from django.db import models
from core.admin.portal_scope import PortalScopedAdminMixin

from .models import SchedulingMembership, SchedulingProfile


class OperatorOnlyAdmin(PortalScopedAdminMixin, admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_delete_permission(self, request, obj=None):
        return self.has_module_permission(request)


@admin.register(SchedulingProfile)
class SchedulingProfileAdmin(OperatorOnlyAdmin):
    # Compatibility columns are no longer authoritative; edit branding on School.
    exclude = ("branded_booking_email", "email_brand_name", "email_brand_color", "email_signoff")
    list_display = ("school", "enabled")
    list_filter = ("enabled",)
    search_fields = ("school__slug", "school__display_name")
    list_select_related = ("school",)
    raw_id_fields = ("school",)
    formfield_overrides = {models.JSONField: {"widget": admin.widgets.AdminTextareaWidget}}
    # Only the shared preference writer records activation boundaries for delayed work.
    readonly_fields = ("enabled", "capabilities", "payment_provider", "calendar_enabled", "default_dashboard_view",
        "notification_preferences", "party_notifications_enabled", "workshop_notifications_enabled",
        "appointment_reminders_enabled", "payment_confirmations_enabled", "refund_confirmations_enabled",
        "payment_confirmations_since", "refund_confirmations_since")

    def get_readonly_fields(self, request, obj=None):
        # Moving a workspace would transfer access and its entire history.
        return self.readonly_fields + (("school",) if obj else ())

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if not change:
            return super().save_model(request, obj, form, change)
        # A normal full-row save can overwrite a concurrent access change.
        obj.save(update_fields=form.changed_data)


@admin.register(SchedulingMembership)
class SchedulingMembershipAdmin(OperatorOnlyAdmin):
    readonly_fields = ("all_locations", "locations")
    portal_school_lookup = "profile__school__"
    list_display = ("user", "profile", "role", "is_active")
    list_filter = ("role", "is_active")
    search_fields = ("user__username", "profile__school__slug")
    list_select_related = ("user", "profile__school")
    raw_id_fields = ("user", "profile")
