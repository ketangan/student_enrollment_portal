# Regression Execution

The full suite retains every collected Python case and the existing JavaScript
and combined coverage gates. No existing test is retired by partitioning.

## Local Benchmark

Run only when explicitly requested, with no other test run using these databases:

```sh
venv/bin/python scripts/run_regression.py --detach --output /private/tmp/pontora-regression-UNIQUE-RUN
```

The runner starts two application workers, one migration worker and one browser
worker, plus JavaScript checks. Application files stay intact for fixture locality;
files are balanced by collected case count, not historical duration. Migration
tests remain sequential within their worker. CPU and database contention can limit
the improvement; a speedup is not assumed.

This owner-approved parallel runner uses fixed disposable local databases derived
from the validated `PONTORA_TEST_DATABASE_URL`, with `_app_1`, `_app_2`,
`_migrations` and `_browser` suffixes. It rejects non-loopback or non-test database
targets. This is intentional worker isolation, not additional preview databases.
Each worker also gets separate uploads, coverage, logs and JUnit output. The shared
runner lock prevents two orchestrators from using those databases simultaneously.
Do not launch separate targeted tests against them during a full run.

Use `--serial` to benchmark the identical partitions sequentially, or `--workers 1`
to reduce application concurrency. Use a fresh output directory for every run.
Cold database setup, laptop load and sleep affect comparisons; lid closure can
still suspend the run despite bounded idle-sleep prevention.

## Completeness and Evidence

- `migration` and `browser` are explicit, mutually exclusive pytest markers.
  Unmarked cases belong to application tests. Name substrings no longer decide
  which worker executes a case.
- All workers collect the same inventory. Their manifests must show exactly one
  assignment and execution for every case, and successful worker exits.
- Parametrized cases with random values or timestamps need stable explicit IDs.
  Test inputs and assertions should remain unchanged.
- Combined coverage includes every worker and retains existing 90% gates. A worker
  failure, incomplete inventory, failed gate or changed source fingerprint fails
  the run. Existing explicit skips remain pytest skips, not new exclusions.
- `status.json` records revision, source fingerprints, worker timings and exits.
  Worker logs, XML, manifests and combined coverage remain in the output directory.
- GitHub CI runs two jobs per group, each with its own PostgreSQL service.
  Application files stay together. Browser and migration jobs alternate sorted
  test IDs to share the cost of slower files, preserving pytest order within
  each job. CI verifies all six inventories and combines all six coverage files.

Run targeted tests after edits. Start full regression detached only on request,
return without waiting, and inspect its results when the owner asks. Do not modify
tested source until the run completes or is explicitly stopped.
