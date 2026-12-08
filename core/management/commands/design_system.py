"""Build design tokens and audit design-system adoption.

    python manage.py design_system build            # regenerate static/pontora/tokens.css
    python manage.py design_system check            # fail if tokens.css is out of date
    python manage.py design_system audit            # report debt against the baseline
    python manage.py design_system audit --tighten  # record paid-down debt (never raises it)
"""
from django.core.management.base import BaseCommand, CommandError

from core.design_system import audit, tokens


class Command(BaseCommand):
    help = "Build Pontora design tokens and audit design-system adoption."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=("build", "check", "audit"))
        parser.add_argument("--tighten", action="store_true",
                            help="Lower the baseline to today's counts. Refused if any debt grew.")

    def handle(self, *args, action, tighten, **options):
        if action == "build":
            tokens.css_path().parent.mkdir(parents=True, exist_ok=True)
            tokens.css_path().write_text(tokens.render_css(), encoding="utf-8")
            self.stdout.write(f"Wrote {tokens.css_path()}")
        elif action == "check":
            if tokens.css_path().read_text(encoding="utf-8") != tokens.render_css():
                raise CommandError("static/pontora/tokens.css is out of date: run design_system build")
            self.stdout.write("tokens.css matches tokens.json")
        else:
            self._audit(tighten)

    def _audit(self, tighten):
        report, baseline = audit.scan(), audit.load_baseline()
        if baseline is None:
            audit.write_baseline(report)
            self.stdout.write(f"Created {audit.BASELINE}")
            return
        violations, stale = audit.compare(report, baseline)
        for rule, files in sorted(report.counts.items()):
            self.stdout.write(f"{rule}: {sum(files.values())} in {len(files)} files")
        for rule, items in sorted(report.lists.items()):
            self.stdout.write(f"{rule}: {len(items)}")
        for line in violations:
            self.stderr.write(f"NEW DEBT  {line}")
        for line in stale:
            self.stdout.write(f"PAID DOWN {line}")
        if violations:
            raise CommandError(f"{len(violations)} design-system violations; fix them, do not raise the baseline")
        if tighten and stale:
            audit.write_baseline(report)
            self.stdout.write(f"Baseline tightened ({len(stale)} entries)")
        elif stale:
            raise CommandError("Debt was paid down: run design_system audit --tighten and commit baseline.json")
