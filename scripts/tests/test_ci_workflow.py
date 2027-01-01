"""The faster CI must retain the required check and fail closed on any partition."""
from itertools import product
from pathlib import Path

import yaml


def workflow():
    return yaml.safe_load((Path(__file__).parents[2] / ".github/workflows/ci.yml").read_text())


def test_browser_runner_uses_a_playwright_supported_pinned_os():
    assert workflow()["jobs"]["python-tests"]["runs-on"] == "ubuntu-24.04"


def test_python_partitions_are_complements_with_isolated_databases():
    job = workflow()["jobs"]["python-tests"]
    matrix = job["strategy"]["matrix"]
    assert matrix == {"group": ["browser", "migrations", "application"], "shard": [0, 1]}
    assert job["services"]["postgres"]["image"] == "postgres:18"
    assert job["strategy"]["fail-fast"] is False
    command = next(s for s in job["steps"] if s.get("name") == "Test with local-only providers")
    assert command["env"]["TEST_GROUP"] == "${{ matrix.group }}"
    assert command["env"]["TEST_SHARD"] == "${{ matrix.shard }}"
    assert int(command["env"]["TEST_SHARDS"]) == len(matrix["shard"])
    assert '--regression-group="$TEST_GROUP"' in command["run"]
    assert '--regression-shard="$TEST_SHARD" --regression-shards="$TEST_SHARDS"' in command["run"]
    assert '--regression-manifest=partition.json --maxfail=0' in command["run"]
    assert "--data-file=coverage-part" in command["run"]


def test_every_browser_job_collects_separate_evidence_and_only_one_job_checks_drift():
    steps = {s.get("name"): s for s in workflow()["jobs"]["python-tests"]["steps"]}
    assert steps["Check migration drift"]["if"] == "matrix.group == 'migrations' && matrix.shard == 0"
    for name in ("Set up browser dependencies", "Install real browser and accessibility checks"):
        assert steps[name]["if"] == "matrix.group == 'browser'"
    evidence = steps["Upload browser evidence"]
    assert evidence["if"] == "always() && matrix.group == 'browser'"
    assert evidence["with"]["name"] == "browser-evidence-${{ matrix.shard }}"
    assert evidence["with"]["if-no-files-found"] == "error"
    upload = steps["Upload coverage partition"]["with"]
    assert upload["name"] == "coverage-${{ matrix.group }}-${{ matrix.shard }}"
    assert upload["path"].split() == ["coverage-part", "partition.json"]


def test_required_gate_cannot_pass_on_failed_partitions_or_partial_coverage():
    job = workflow()["jobs"]["test"]
    assert job["needs"] == "python-tests" and job["if"] == "always()"
    assert job["steps"][0]["run"] == 'test "$PYTHON_RESULT" = success'
    steps = {s.get("name"): s for s in job["steps"]}
    combine = steps["Combine every partition"]["run"]
    inventory = steps["Verify complete test inventory"]["run"]
    matrix = workflow()["jobs"]["python-tests"]["strategy"]["matrix"]
    paths = [f"coverage-parts/coverage-{group}-{index}" for group, index in product(matrix["group"], matrix["shard"])]
    assert sorted(combine.split()[4:]) == sorted(f"{path}/coverage-part" for path in paths)
    assert sorted(inventory.split()[3:]) == sorted(f"{path}/partition.json" for path in paths)
    assert "testing.coverage_scope coverage.json" in steps["Separate established gate without hiding core gaps"]["run"]
    assert "testing.coverage_gate" in steps["Check every established module"]["run"]
    assert "--test-coverage-branches=90" in steps["Test scheduling browser controls"]["run"]


def test_only_superseded_pull_request_runs_are_cancelled():
    assert workflow()["concurrency"]["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"


def test_main_runs_checks_and_launch_services_have_coverage_gates():
    config = workflow()
    # PyYAML's YAML 1.1 loader interprets the GitHub Actions 'on' key as True.
    assert "main" in config.get("on", config.get(True))["push"]["branches"]
    steps = config["jobs"]["python-tests"]["steps"]
    command = next(s["run"] for s in steps if s.get("name") == "Test with local-only providers")
    source = command.split("--source=", 1)[1].split()[0].split(",")
    assert set(source) == {"core", "scheduling", "testing"}
    browser = next(s for s in steps if s.get('name') == 'Install real browser and accessibility checks')
    assert 'playwright install --with-deps chromium' in browser['run']
    assert 'npm ci' in browser['run']
