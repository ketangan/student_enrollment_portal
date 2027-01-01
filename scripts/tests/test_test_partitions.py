import ast
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from testing import partitions, partition_check


def item(nodeid, *markers):
    return SimpleNamespace(nodeid=nodeid, get_closest_marker=lambda name: True if name in markers else None)


def config(tmp_path, **changes):
    options = dict(regression_group='application', regression_shards=2, regression_shard=0,
                   regression_manifest=str(tmp_path / 'manifest.json'), keyword='', markexpr='')
    options.update(changes)
    return SimpleNamespace(getoption=options.__getitem__, hook=SimpleNamespace(pytest_deselected=Mock()))


def test_file_shards_are_deterministic_disjoint_complete_and_keep_fixtures_together():
    ids = [f'{name}.py::test_{i}' for name, size in [('large', 10), ('medium', 8), ('small', 2)] for i in range(size)]
    shards = partitions.shard_files(ids, 2)
    assert shards == partitions.shard_files(list(reversed(ids)), 2)
    assert set(shards[0]).isdisjoint(shards[1]) and set(sum(shards, [])) == set(ids)
    assert list(map(len, shards)) == [10, 10]
    for filename in ('large', 'medium', 'small'):
        assert sum(any(n.startswith(filename + '.py') for n in shard) for shard in shards) == 1
    with pytest.raises(ValueError):
        partitions.shard_files(ids, 0)


def test_categories_use_explicit_markers_not_names():
    assert partitions.category(item('migration_mentioned_in_name.py::test_browser_text')) == 'application'
    assert partitions.category(item('a.py::test_upgrade', 'migration')) == 'migrations'
    assert partitions.category(item('a.py::test_ui', 'browser')) == 'browser'
    with pytest.raises(pytest.UsageError):
        partitions.category(item('a.py::test_conflict', 'browser', 'migration'))


def test_collection_hook_records_every_test_and_only_selects_requested_shard(tmp_path):
    cases = [item('a.py::test_one'), item('b.py::test_two'),
             item('c.py::test_upgrade', 'migration'), item('d.py::test_ui', 'browser')]
    original = [case.nodeid for case in cases]
    cfg = config(tmp_path)
    partitions.pytest_collection_modifyitems(cfg, cases)
    manifest = json.loads((tmp_path / 'manifest.json').read_text())
    assert manifest['universe'] == original
    assert manifest['selected'] == ['a.py::test_one'] == [case.nodeid for case in cases]
    assert len(cfg.hook.pytest_deselected.call_args.kwargs['items']) == 3
    assert manifest['group'] == 'application' and manifest['shard'] == 0 and manifest['shards'] == 2


@pytest.mark.parametrize('changes', [dict(keyword='some'), dict(markexpr='not browser'),
    dict(regression_shards=0), dict(regression_shard=-1), dict(regression_shard=2),
    dict(regression_group='migrations', regression_shard=2), dict(regression_group='browser', regression_shard=-1)])
def test_partial_or_invalid_release_selection_is_rejected(tmp_path, changes):
    with pytest.raises(pytest.UsageError):
        partitions.pytest_collection_modifyitems(config(tmp_path, **changes), [])


def test_normal_targeted_invocation_is_unchanged_and_manifest_is_optional(tmp_path):
    cases = [item('test_a.py::test_one')]
    partitions.pytest_collection_modifyitems(config(tmp_path, regression_group=None), cases)
    assert len(cases) == 1 and not (tmp_path / 'manifest.json').exists()
    partitions.pytest_collection_modifyitems(config(tmp_path, regression_manifest=None), cases)
    assert len(cases) == 1 and not (tmp_path / 'manifest.json').exists()


@pytest.mark.parametrize('group,marker', [('migrations', 'migration'), ('browser', 'browser')])
def test_slow_files_split_deterministically_without_reordering_selected_tests(tmp_path, group, marker):
    cases = [item(f'slow.py::test_{i}', marker) for i in (4, 1, 3, 0, 2)] + [item('other.py::test_app')]

    def selected(index, count, source):
        cfg = config(tmp_path, regression_group=group, regression_shards=count, regression_shard=index)
        items = list(source)
        partitions.pytest_collection_modifyitems(cfg, items)
        return [case.nodeid for case in items]

    original = selected(0, 1, cases)
    assert len(original) == 5
    for index in (0, 1):
        expected = sorted(original)[index::2]
        assert selected(index, 2, cases) == [name for name in original if name in expected]
        assert sorted(selected(index, 2, reversed(cases))) == expected


def manifests():
    universe = ['a', 'b', 'c', 'd']
    return [dict(group=group, shard=index, shards=count, universe=universe, selected=[selected],
                 executed=[selected], exit_status=0)
            for group, index, count, selected in [('application', 0, 2, 'a'), ('application', 1, 2, 'b'),
                                                  ('migrations', 0, 1, 'c'), ('browser', 0, 1, 'd')]]


def test_inventory_guard_and_command_line_require_every_collected_case(tmp_path, monkeypatch, capsys):
    assert partition_check.validate_manifests(manifests()) == 4
    paths = []
    for i, manifest in enumerate(manifests()):
        path = tmp_path / f'{i}.json'
        path.write_text(json.dumps(manifest))
        paths.append(str(path))
    monkeypatch.setattr('sys.argv', ['partition_check', *paths])
    partition_check.main()
    assert 'All 4 collected tests assigned exactly once.' in capsys.readouterr().out


@pytest.mark.parametrize('group', ['browser', 'migrations'])
def test_split_ci_inventory_requires_every_shard_even_with_complete_test_ids(group):
    data = manifests()[:2]
    for name in ('migrations', 'browser'):
        for index in (0, 1):
            selected = [f'{name}-{index}']
            data.append(dict(group=name, shard=index, shards=2, selected=selected, executed=selected, exit_status=0))
    universe = sorted(m['selected'][0] for m in data)
    for manifest in data:
        manifest['universe'] = universe
    assert partition_check.validate_manifests(data) == 6
    second = next(m for m in data if m['group'] == group and m['shard'] == 1)
    second['shard'] = 0
    with pytest.raises(ValueError, match='partition'):
        partition_check.validate_manifests(data)
    second.update(shard=1, shards=3)
    with pytest.raises(ValueError, match='inconsistent'):
        partition_check.validate_manifests(data)


@pytest.mark.parametrize('fault', ['none', 'missing_group', 'duplicate_group', 'missing_shard',
    'different_universe', 'duplicate_universe', 'outside', 'empty', 'duplicate_test', 'inconsistent_shards', 'zero_shards'])
def test_inventory_fails_closed(fault):
    data = deepcopy(manifests())
    if fault == 'none':
        data = []
    elif fault == 'missing_group':
        data = data[:2]
    elif fault == 'duplicate_group':
        data.append(deepcopy(data[0]))
    elif fault == 'missing_shard':
        data.pop(1)
    elif fault == 'different_universe':
        data[0]['universe'] = ['a']
    elif fault == 'duplicate_universe':
        data[0]['universe'] = ['a', 'a']
    elif fault == 'outside':
        data[0]['selected'] = ['unknown']
    elif fault == 'empty':
        data[0]['selected'] = []
    elif fault == 'duplicate_test':
        data[0]['selected'] = ['a', 'b']
    elif fault == 'inconsistent_shards':
        data[0]['shards'] = 3
    else:
        data[0]['shards'] = data[1]['shards'] = 0
    with pytest.raises(ValueError):
        partition_check.validate_manifests(data)


@pytest.mark.parametrize('fault', ['missing', 'partial', 'failed'])
def test_inventory_rejects_unexecuted_or_failed_partitions(fault):
    data = manifests()
    if fault == 'missing':
        del data[0]['executed']
    elif fault == 'partial':
        data[0]['executed'] = []
    else:
        data[0]['exit_status'] = 1
    with pytest.raises(ValueError, match='execute'):
        partition_check.validate_manifests(data)
    assert partition_check.validate_manifests(data, collection_only=True) == 4


def test_execution_reports_record_call_setup_failures_and_skips_but_not_teardown(tmp_path):
    cfg = config(tmp_path)
    cases = [item('a.py::test_one'), item('b.py::test_two')]
    partitions.pytest_collection_modifyitems(cfg, cases)
    for when, outcome in [('setup', 'passed'), ('call', 'passed'), ('teardown', 'passed'), ('setup', 'skipped')]:
        node = SimpleNamespace(config=cfg, nodeid=cases[0].nodeid)
        hook = partitions.pytest_runtest_makereport(node, None)
        next(hook)
        with pytest.raises(StopIteration):
            hook.send(SimpleNamespace(get_result=lambda: SimpleNamespace(when=when, outcome=outcome)))
    partitions.pytest_sessionfinish(SimpleNamespace(config=cfg), 0)
    manifest = json.loads((tmp_path / 'manifest.json').read_text())
    assert manifest['executed'] == ['a.py::test_one'] and manifest['exit_status'] == 0
    partitions.pytest_sessionfinish(SimpleNamespace(config=config(tmp_path)), 0)


def test_schema_changing_tests_are_explicitly_isolated():
    root = Path(__file__).parents[2]
    found = []
    for directory in ('core/tests', 'scheduling/tests'):
        for path in (root / directory).rglob('test*.py'):
            tree = ast.parse(path.read_text())
            for function in ast.walk(tree):
                if not isinstance(function, ast.FunctionDef) or not function.name.startswith('test_'):
                    continue
                changes_schema = any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                                     and node.func.attr == 'migrate' for node in ast.walk(function))
                if changes_schema:
                    assert any(ast.unparse(decorator) == 'pytest.mark.migration' for decorator in function.decorator_list), (path, function.name)
                    found.append(function.name)
    assert len(found) >= 30
