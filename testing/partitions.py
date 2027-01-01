"""Explicit regression groups and deterministic test shards."""
from collections import defaultdict
import json
from pathlib import Path

import pytest


def shard_files(nodeids, count):
    """Balance collected case counts while retaining module/fixture locality."""
    if count < 1:
        raise ValueError("Shard count must be positive")
    files = defaultdict(list)
    for nodeid in nodeids:
        files[nodeid.split("::", 1)[0]].append(nodeid)
    shards = [[] for _ in range(count)]
    for filename in sorted(files, key=lambda name: (-len(files[name]), name)):
        target = min(range(count), key=lambda index: (len(shards[index]), index))
        shards[target].extend(files[filename])
    return [sorted(shard) for shard in shards]


def pytest_addoption(parser):
    group = parser.getgroup("regression")
    group.addoption("--regression-group", choices=["application", "migrations", "browser"])
    group.addoption("--regression-shards", type=int, default=1)
    group.addoption("--regression-shard", type=int, default=0)
    group.addoption("--regression-manifest")


def category(item):
    browser = item.get_closest_marker("browser") is not None
    migration = item.get_closest_marker("migration") is not None
    if browser and migration:
        raise pytest.UsageError(f"Conflicting regression groups: {item.nodeid}")
    return "browser" if browser else "migrations" if migration else "application"


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    group = config.getoption("regression_group")
    if group is None:
        return
    if config.getoption("keyword") or config.getoption("markexpr"):
        raise pytest.UsageError("Regression groups cannot be combined with -k/-m filtering")
    count, index = config.getoption("regression_shards"), config.getoption("regression_shard")
    if not 0 <= index < count:
        raise pytest.UsageError("Invalid regression shard selection")
    universe = sorted(item.nodeid for item in items)
    members = [item.nodeid for item in items if category(item) == group]
    if group == "application":
        selected = set(shard_files(members, count)[index])
    else:
        # Spread expensive cases from the same migration or browser file across runners.
        selected = set(sorted(members)[index::count])
    kept, deselected = [], []
    for item in items:
        (kept if item.nodeid in selected else deselected).append(item)
    items[:] = kept
    config.hook.pytest_deselected(items=deselected)
    manifest = config.getoption("regression_manifest")
    if manifest:
        path = Path(manifest)
        path.parent.mkdir(parents=True, exist_ok=True)
        config._regression_inventory = {"group": group, "shard": index, "shards": count,
                                       "universe": universe, "selected": sorted(selected)}
        path.write_text(json.dumps(config._regression_inventory, indent=2))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    report = (yield).get_result()
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        if not hasattr(item.config, "_regression_executed"):
            item.config._regression_executed = set()
        item.config._regression_executed.add(item.nodeid)


def pytest_sessionfinish(session, exitstatus):
    config = session.config
    inventory = getattr(config, "_regression_inventory", None)
    if inventory is not None:
        inventory.update(executed=sorted(getattr(config, "_regression_executed", set())), exit_status=int(exitstatus))
        Path(config.getoption("regression_manifest")).write_text(json.dumps(inventory, indent=2))
