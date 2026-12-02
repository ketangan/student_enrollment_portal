import json

import pytest
from testing.coverage_scope import established_report, main


def test_widened_report_does_not_weaken_the_established_module_gate(tmp_path, capsys):
    report = {'files': {name: {'summary': {'percent_covered': 75}} for name in
        ['core/views_public.py', 'core/services/school_pricing.py', 'scheduling/messaging.py']}}
    source, target = tmp_path / 'all.json', tmp_path / 'gate.json'
    source.write_text(json.dumps(report))
    main([str(source), str(target)])
    assert set(json.loads(target.read_text())['files']) == {'core/services/school_pricing.py', 'scheduling/messaging.py'}
    assert 'core/views_public.py: 75.00%' in capsys.readouterr().out
    assert json.loads(source.read_text()) == report


@pytest.mark.parametrize('files', [{}, {'core/views_public.py': {}}, {'scheduling/messaging.py': {}}])
def test_partial_coverage_cannot_masquerade_as_full_application_measurement(files):
    with pytest.raises(ValueError):
        established_report({'files': files})


def test_email_actions_and_payment_evidence_are_now_enforced_modules():
    names = ['core/views_public.py', 'core/views_school_email_templates.py',
             'core/services/application_fee_validation.py']
    report = {'files': {name: {'summary': {'percent_covered': 75}} for name in names}}
    assert set(established_report(report)['files']) == set(names[1:])
