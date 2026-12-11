"""Load an already-redacted, explicitly mapped Wix snapshot into demo only."""
import json
import sys

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from scheduling.wix_review_import import import_review


class Command(BaseCommand):
    help = "Dry-run a redacted Wix review import (use --commit to save)."

    def add_arguments(self, parser):
        parser.add_argument("--school", required=True)
        parser.add_argument("--input", required=True, help="Prepared JSON path, or - for stdin")
        parser.add_argument("--commit", action="store_true")

    def handle(self, *args, **options):
        try:
            if options["input"] == "-":
                payload = json.load(sys.stdin)
            else:
                with open(options["input"], encoding="utf-8") as stream:
                    payload = json.load(stream)
            result = import_review(payload, school_slug=options["school"], commit=options["commit"])
        except (ValidationError, ValueError, KeyError) as exc:
            raise CommandError("Import rejected; verify the prepared data and demo target.") from exc
        self.stdout.write(json.dumps({"committed": options["commit"], **result}, sort_keys=True))
