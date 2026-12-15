"""Explicit, dry-run-first maintenance of a single demo-only account."""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError
from django.db import transaction

from core.models import AdminAuditLog, School
from core.services.demo_access import demo_only_account, eligible_members


class Command(BaseCommand):
    help = "Rename one demo-only account without removing audit history. Dry run unless --apply."

    def add_arguments(self, parser):
        parser.add_argument("school_slug")
        parser.add_argument("--username", required=True)
        parser.add_argument("--rename", required=True)
        parser.add_argument("--delete-old-audit", action="store_true")
        parser.add_argument("--apply", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        if options["delete_old_audit"]:
            raise CommandError("Deleting audit history is no longer supported.")
        User = get_user_model()
        school = School.objects.filter(slug=options["school_slug"], is_demo=True).first()
        users = User.objects.select_for_update() if options["apply"] else User.objects.all()
        user = users.filter(username=options["username"]).first()
        if school is None or user is None or user.is_superuser or not demo_only_account(user, school):
            raise CommandError("Refusing a missing, live, privileged or cross-school account.")
        if not any(eligible_members(school, destination).filter(user=user).exists() for destination in ("enrollment", "scheduling")):
            raise CommandError("The account must be an active member of the specified demo.")
        new_name = options["rename"]
        try:
            User._meta.get_field("username").clean(new_name, user)
        except ValidationError as exc:
            raise CommandError("Invalid username.") from exc
        if User.objects.filter(username=new_name).exclude(pk=user.pk).exists():
            raise CommandError("That username belongs to another account; no changes made.")
        self.stdout.write(f"Account {user.pk}: {user.username} -> {new_name}")
        if not options["apply"]:
            self.stdout.write("Dry run only. Back up the database before applying.")
            return
        previous = user.username
        user.username = new_name
        user.save(update_fields=["username"])
        AdminAuditLog.objects.create(action="change", model_label="auth.user", object_id=str(user.pk),
            actor_type="script", object_repr=new_name, changes={"username": {"from": previous, "to": new_name}},
            extra={"name": "demo_account_updated", "school_id": school.pk})
        self.stdout.write("Applied. Password, permissions, memberships and business records were preserved.")
