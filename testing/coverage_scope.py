"""Preserve the established gate while exposing all core coverage in a separate report."""
import argparse
import json
from pathlib import Path

ESTABLISHED = (
    'scheduling/', 'testing/', 'core/payments/', 'core/services/portal_environment.py',
    'core/services/audit_environment.py', 'core/services/demo_access.py',
    'core/templatetags/account_menu.py', 'core/admin/portal_scope.py',
    'core/management/commands/maintain_demo_account.py', 'core/services/school_pricing.py',
    'core/forms_school_pricing.py', 'core/views_school_pricing.py', 'core/services/email_content.py',
    'core/services/go_live.py', 'core/services/onboarding.py', 'core/views_health.py',
    'core/services/application_fee_validation.py', 'core/views_school_email_templates.py',
    'core/design_system/', 'core/templatetags/pontora.py', 'core/views_design_system.py',
    'core/management/commands/design_system.py', 'core/management/commands/retire_school_rows.py',
)


def established_report(report):
    files = {name: entry for name, entry in report['files'].items() if name.startswith(ESTABLISHED)}
    if not files or not any(name.startswith('core/') and name not in files for name in report['files']):
        raise ValueError('Expected both established coverage and newly measured core modules.')
    return {**report, 'files': files}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args(argv)
    report = json.loads(args.report.read_text())
    args.output.write_text(json.dumps(established_report(report)))
    for name, entry in sorted(report['files'].items()):
        if name.startswith('core/') and not name.startswith(ESTABLISHED):
            print(f"{name}: {entry['summary']['percent_covered']:.2f}% (reported; not yet under the 90% gate)")


if __name__ == '__main__':  # pragma: no cover
    main()
