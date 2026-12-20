"""Read-only release check. Never migrate limits or infer a student assignment."""
from django.core.management.base import BaseCommand, CommandError
from django.db.models import CharField, Count, F, Q, Value
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Concat

from core.models import School, Submission
from core.services.capacity import get_capacity_summary, legacy_capacity_summary
from core.services.config_loader import load_school_config, program_select


class Command(BaseCommand):
    help = "Compare the old staff soft caps with placement counts for one school."

    def add_arguments(self, parser):
        parser.add_argument("--school", required=True)

    def handle(self, *args, school, **options):
        school = School.objects.filter(slug=school).first()
        if not school:
            raise CommandError("School not found.")
        config = load_school_config(school.slug)
        if not config:
            raise CommandError("Missing school configuration. Hold for review.")
        raw = config.raw
        key = school.program_field_key
        if not key:
            self.stdout.write("No database binding. Retain YAML-only capacity.")
            return
        old = legacy_capacity_summary(school, raw)
        new = get_capacity_summary(school, raw)
        issues = []
        leads = raw.get("leads") or {}
        if (not program_select(raw, key=key) or raw.get("program_field_key", key) != key
                or not isinstance(leads, dict) or leads.get("program_field_key", key) != key):
            issues.append("application field mismatch")
        capacity = raw.get("capacity") or {}
        limits = capacity.get("programs", {}) if isinstance(capacity, dict) else None
        if not isinstance(limits, dict) or any(type(v) is not int or v <= 0 for v in limits.values()):
            issues.append("invalid legacy limit")
        selections = Submission.objects.filter(school=school).annotate(
            answer=KeyTextTransform(key, "data"),
        )
        unlinked = selections.filter(program=None).filter(
            Q(session__isnull=False) | (Q(answer__isnull=False) & ~Q(answer=""))
        ).count()
        if unlinked:
            issues.append(f"unlinked selections: {unlinked}")
        linked = selections.filter(program__isnull=False)
        session_code = Concat(Value("session:"), Cast("session_id", CharField()))
        program_code = Concat(Value("program:"), F("program__code"))
        matches = (
            Q(session=None) & (Q(answer=F("program__code")) | Q(answer=program_code))
            | Q(session__isnull=False, session__program_id=F("program_id"), answer=session_code)
        )
        mismatched = linked.count() - linked.filter(matches, program__school=school).count()
        if mismatched:
            issues.append(f"mismatched selections: {mismatched}")
        counts = dict(linked.values_list("status").order_by().annotate(n=Count("pk")))
        for label in ("Enrolled", "Waitlisted", "New", "Declined", "Archived"):
            self.stdout.write(f"{label}: {counts.pop(label, 0)}")
        self.stdout.write(f"Other statuses: {sum(counts.values())}")
        self.stdout.write("Option | old count/limit | DB enrolled/limit")
        for code in sorted(old.keys() | new.keys()):
            before, after = old.get(code), new.get(code)
            self.stdout.write(f"{code} | {_display(before)} | {_display(after)}")
            if before and (not after or before["max"] != after["max"]):
                issues.append("limit or session mismatch")
            elif before and before["current"] != after["current"]:
                self.stdout.write("  Different counts: check legacy soft cap versus enrolled seats.")
            if after and after["current"] > after["max"]:
                issues.append("over capacity")
        if issues:
            raise CommandError("Hold for review: " + ", ".join(sorted(set(issues))))
        self.stdout.write("No blocking reconciliation issue detected. No changes made.")


def _display(row):
    return f"{row['current']}/{row['max']}" if row else "no cap"
