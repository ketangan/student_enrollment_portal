"""Explicit, dry-run-first removal of demo school rows whose configuration was retired."""
from collections import Counter
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import ProtectedError, RestrictedError
from django.db.models.deletion import Collector

from core.models import AdminAuditLog, School, SchoolAdminMembership
from scheduling.models import SchedulingMembership


def refusal(school):
    """Why this school's rows must not be removed, or "" when removal is allowed."""
    if (Path(settings.BASE_DIR) / "configs" / "schools" / f"{school.slug}.yaml").exists():
        return "its school configuration still exists"
    if not school.is_demo:
        return "it is not a demo school"
    if school.stripe_customer_id or school.stripe_subscription_id:
        return "it is linked to Stripe billing"
    return ""


def deletion_counts(schools):
    """Rows Django would delete with these schools, by model label."""
    collector = Collector(using=School.objects.db)
    try:
        collector.collect(schools)
    except (ProtectedError, RestrictedError) as exc:
        raise CommandError(f"Refusing: other records protect these schools ({exc.args[0]})") from exc
    counts = Counter({model._meta.label: len(objects) for model, objects in collector.data.items()})
    for queryset in collector.fast_deletes:
        counts[queryset.model._meta.label] += queryset.count()
    return {label: count for label, count in sorted(counts.items()) if count}


class Command(BaseCommand):
    help = ("Delete demo schools whose YAML configuration was removed, with every row that depends on them. "
            "Dry run unless --apply.")

    def add_arguments(self, parser):
        parser.add_argument("school_slugs", nargs="+")
        parser.add_argument("--apply", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        slugs = sorted(set(options["school_slugs"]))
        queryset = School.objects.filter(slug__in=slugs).order_by("slug")
        schools = list(queryset.select_for_update() if options["apply"] else queryset)
        missing = sorted(set(slugs) - {school.slug for school in schools})
        if missing:
            raise CommandError(f"Unknown school slugs: {', '.join(missing)}. No changes made.")
        refused = [f"{school.slug}: {reason}" for school in schools if (reason := refusal(school))]
        if refused:
            raise CommandError("Refusing: " + "; ".join(refused) + ". No changes made.")
        counts = deletion_counts(schools)
        for label, count in counts.items():
            self.stdout.write(f"{label}: {count}")
        stranded = sorted(get_user_model().objects.filter(school_memberships__school__in=schools)
            .exclude(pk__in=SchoolAdminMembership.objects.exclude(school__in=schools).values("user_id"))
            .exclude(pk__in=SchedulingMembership.objects.exclude(profile__school__in=schools).values("user_id"))
            .distinct().values_list("username", flat=True))
        if stranded:
            self.stdout.write("Accounts left without a school membership (not deleted): " + ", ".join(stranded))
        self.stdout.write("Uploaded files in storage are not removed.")
        if not options["apply"]:
            self.stdout.write("Dry run only. Back up the database before applying.")
            return
        for school in schools:
            AdminAuditLog.objects.create(actor_type="script", action=AdminAuditLog.ACTION_DELETE, model_label="core.school",
                object_id=str(school.pk), object_repr=school.slug,
                extra={"name": "retired_school_rows_deleted", "batch_counts": counts})
        queryset.delete()
        self.stdout.write(f"Deleted {len(schools)} school(s) and their dependent rows.")
