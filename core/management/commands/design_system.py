"""Build design tokens and audit design-system adoption.

    python manage.py design_system build            # regenerate static/pontora/tokens.css
    python manage.py design_system check            # fail if tokens.css is out of date
    python manage.py design_system audit            # report debt against the baseline
    python manage.py design_system audit --tighten  # record paid-down debt (never raises it)
    python manage.py design_system deadcss --coverage <capture runs or JSON> [--apply]
"""
from django.core.management.base import BaseCommand, CommandError

from collections import Counter

from core.design_system import audit, dead_css, tokens


class Command(BaseCommand):
    help = "Build Pontora design tokens and audit design-system adoption."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=("build", "check", "audit", "deadcss"))
        parser.add_argument("--tighten", action="store_true",
                            help="Lower the baseline to today's counts. Refused if any debt grew.")
        parser.add_argument("--coverage", nargs="+", default=[],
                            help="deadcss: PONTORA_CSS_AUDIT capture runs or JSON files with matched selectors.")
        parser.add_argument("--apply", action="store_true", help="deadcss: rewrite the stylesheets.")

    def handle(self, *args, action, tighten, coverage=(), apply=False, **options):
        if action == "deadcss":
            return self._dead_css(coverage, apply)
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

    def _dead_css(self, coverage, apply):
        if not coverage:
            raise CommandError("deadcss needs --coverage: without observed pages nothing counts as dead")
        matched, unknown = dead_css.observed(coverage)
        if not matched:
            raise CommandError("The coverage holds no matched selectors: run captures with PONTORA_CSS_AUDIT=1")
        names, prefixes = dead_css.corpus(audit.root())
        total = 0
        for path in audit._files("static", ".css"):
            rel = audit._rel(path)
            if audit.exempt(rel) or not audit.counts_legacy_css(rel):
                continue
            text = audit._read(path)
            new_text, removed = dead_css.remove(text, names, prefixes, matched, unknown)
            if not removed:
                continue
            # The rewrite must take away exactly the reported selectors and nothing else.
            expected = Counter(audit.css_selectors(text)) - Counter(removed)
            if Counter(audit.css_selectors(new_text)) != expected:
                raise CommandError(f"{rel}: rewrite changed more than the dead selectors; nothing written")
            total += len(removed)
            self.stdout.write(f"{rel}: {len(removed)} dead selectors")
            for selector in removed:
                self.stdout.write(f"    {selector}")
            if apply:
                path.write_text(new_text, encoding="utf-8")
        self.stdout.write(f"{total} dead selectors{' removed' if apply else ' (report only; --apply rewrites)'}")
