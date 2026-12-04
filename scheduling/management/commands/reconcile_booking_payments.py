from django.core.management.base import BaseCommand, CommandError

from core.payments import recovery, refunds
from core.payments.models import PaymentAttempt, Refund
from scheduling.checkout import recover_attempt
from core.services.portal_environment import deployment_environment, scope_deployment_schools


class Command(BaseCommand):
    help = "Bounded booking payment recovery. Defaults to test; live Square requires explicit selection."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=20)
        parser.add_argument("--school", help="Limit manual recovery to one business slug.")
        parser.add_argument("--environment", choices=["test", "live"], default="test")
        parser.add_argument("--provider", choices=["stripe", "square"], help="Limit recovery to one payment provider.")

    def handle(self, *args, **options):
        if deployment_environment() == "demo" and options["environment"] == "live":
            raise CommandError("Live payment recovery is not allowed on the demo deployment.")
        limit = options["limit"]
        if not 1 <= limit <= 100:
            raise CommandError("Limit must be between 1 and 100.")
        checked = succeeded = 0
        # Split the budget so a busy checkout queue cannot starve refunds.
        for model, active, prefix, operation in [
            (Refund, Refund.ACTIVE, "attempt__order", refunds.process),
            (PaymentAttempt, PaymentAttempt.ACTIVE, "order", recover_attempt),
        ]:
            scope = {f"{prefix}__purpose__in": ['booking', 'lesson_booking'] if model == PaymentAttempt else ['booking'], f"{prefix}__environment": options["environment"]}
            if options["provider"]:
                scope[f"{prefix}__account__provider"] = options["provider"]
            if options["environment"] == "live":
                scope.setdefault(f"{prefix}__account__provider", "square")
                scope[f"{prefix}__account__scope"] = "connected"
            if options["school"]:
                scope[f"{prefix}__school__slug"] = options["school"]
            records = scope_deployment_schools(recovery.due_records(model, active=active), prefix + "__school__")
            for record in records.filter(**scope)[:max(1, limit // 2)]:
                if checked >= limit:
                    break
                if model == PaymentAttempt and record.order.purpose == 'lesson_booking':
                    from scheduling.trial_checkout import recover_attempt as recover_trial
                    succeeded += bool(recover_trial(record))
                else:
                    succeeded += bool(operation(record))
                checked += 1
        self.stdout.write(f"Checked {checked}; verified {succeeded}. Environment: {options['environment']}.")
