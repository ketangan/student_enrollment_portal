from django.db import migrations


def materialize(apps, schema_editor):
    profiles = apps.get_model("scheduling", "SchedulingProfile")
    templates = apps.get_model("core", "SchoolEmailTemplate")
    db = schema_editor.connection.alias
    inactive = set(templates.objects.using(db).filter(purpose="bookings", is_active=False)
                   .values_list("school_id", "booking_event"))
    for profile in profiles.objects.using(db).select_for_update().iterator():
        choices = profile.notification_preferences.copy()
        # Legacy confirmations used standard wording even if a template was inactive.
        for key, value in (
            ("party_confirmation", profile.party_notifications_enabled),
            ("party_reminder", profile.party_notifications_enabled),
            ("workshop_confirmation", profile.workshop_notifications_enabled),
        ):
            choices.setdefault(key, value)
        for key, value in (
            ("party_appointment_reminder", profile.appointment_reminders_enabled),
            ("workshop_appointment_reminder", profile.appointment_reminders_enabled),
            ("payment_received", profile.payment_confirmations_enabled),
            ("refund_completed", profile.refund_confirmations_enabled),
        ):
            choices.setdefault(key, value and (profile.school_id, key) not in inactive)
        if choices != profile.notification_preferences:
            profile.notification_preferences = choices
            profile.save(using=db, update_fields=["notification_preferences"])


class Migration(migrations.Migration):
    dependencies = [("scheduling", "0083_notification_event_since"), ("core", "0091_school_automatic_email")]
    operations = [migrations.RunPython(materialize, migrations.RunPython.noop)]
