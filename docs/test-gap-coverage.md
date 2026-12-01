# Regression Gap Coverage

November 30, 2026. This records the thirteen audit areas, not a claim of exhaustive
coverage. Passing local tests is not proof of hosted delivery or physical-device
compatibility. No real customer messages or payment-provider operations are used.

## Coverage Map

| Area | Added or strengthened verification | Remaining boundary |
| --- | --- | --- |
| 1. Browser tests absent from release gate | Required CI browser partition and sequential local runner; tests require all three coverage partitions. Existing pricing browser tests now run in that partition. | CI execution on Linux remains pending until pushed. |
| 2. Weak outcome assertions | Enrollment verifies the exact persisted family/program; class acceptance verifies the resulting reservation; cancellation verifies both canceled records and distinct outgoing recipients; legacy enrollment/status tests now assert their own saved records. | Not every older test has been rewritten. |
| 3. Unsafe legacy E2E setup | Shared validator rejects non-test Django settings, unsafe database names/hosts, credentials in browser origins and non-loopback URLs. Existing-server reuse is disabled. Node tests exercise accepted/rejected configurations. | Legacy TypeScript suite was not executed this batch; the new required browser suite uses pytest's isolated test DB/live server. |
| 4. Booking browser journeys | Customer selection POST, cancellation recipient switching, replacement message, private-note exclusion, no scroll jump, exact outbox results, settings persistence, test email and branding color/text/preference persistence. | These are joined high-risk workflows, not a single complete inquiry-to-refund UI test. |
| 5. Client-specific browser coverage | Real SBMC enrollment and isolation of booking-only email controls; Kid Works tour intake and staff detail; shared class-request policy through staff reservation creation, each desktop/phone. | Class-request fixture is capability-based, not a full replay of Brigitte's live configuration. |
| 6. Layout regressions | Six booking settings routes checked for consistent main width and horizontal overflow at desktop, phone and two tablet sizes; location/header/menu non-overlap assertions and screenshots. | No pixel-diff baseline; assertions do not replace visual review of every state. |
| 7. Party financial notices | Existing receipt/refund contracts parameterized for parties and workshops: recipient, initial-payment exclusion, split refunds, retries, uncertainty, template controls, immutable amounts, activation and environment gates. | Real provider acceptance remains separate. |
| 8. Reminder-to-customer-form integration | Queued reminder followed by real CSRF-validated customer submissions for zero, one or all completed selections; final worker delivery must include/omit the selection link correctly, once, without changing price. | Browser and worker boundaries are joined through additional integration tests, not a live scheduled host. |
| 9. Financial batching | 205 additional payments cross the 200-event boundary in both domains; exact event identities, recipient and no duplication on repeated sweeps. Reversed payments before/after capture cannot deliver receipts. Pending refunds cannot block another customer's completed refund; later completion sends once. | This is bounded correctness testing, not a production-volume load test. |
| 10. Partial coverage denominator | Measure all of core, scheduling and testing; publish complete JSON. Preserve the previous per-module 90% gate without pretending newly measured legacy core modules already meet it. Tests reject incomplete coverage reports. | Whole-core 90% coverage is NOT established by this change. Use the new full report to prioritize uncovered branches. |
| 11. Tablet/touch checks | Chromium touch emulation at 768x1024 and 1024x768, plus 390x844 phone and 1440x900 desktop; tap menu, selector persistence, layout geometry and manual screenshot inspection. | Physical Android Chrome, virtual keyboard, hardware printing and device-specific behavior remain pending. |
| 12. Hosted acceptance | Tests require explicit go-live evidence: enabling delivery/payments does not auto-certify inbox delivery, worker recovery or a real payment. Demo evidence cannot certify production. Worker integration exercises environment fencing with a local transport. | Real inbox, maintenance-host execution, provider checkout/refund and production acceptance cannot be certified locally. |
| 13. Accessibility | Axe WCAG A/AA checks on notification settings, keyboard preview toggle with ARIA state, touch navigation and minimum menu target size. Found and fixed save-status contrast. | Accessibility scanning is scoped, not a whole-application compliance certification. |

## Test Locations

- `scheduling/tests/test_browser_regression.py`: booking UI, layouts, previews,
  settings, cancellation and customer selections.
- `core/tests/test_client_browser.py`, `scheduling/tests/test_class_request_browser.py`:
  client workflows and permission behavior.
- `scheduling/tests/test_financial_notifications.py`,
  `scheduling/tests/test_notification_journeys.py`: money, reminder and worker contracts.
- `core/tests/test_go_live_checklist.py`: explicit environment-specific acceptance.
- `scripts/tests/test_ci_workflow.py`, `test_regression_runner.py`,
  `test_coverage_scope.py`, `e2e_safety.test.cjs`: gate completeness, source stability,
  reporting and test-environment safety.

## Running and Evidence

The required Python browser stage uses `testing.browser`, a real Chromium browser
and pytest-django's existing disposable test database. Browser network requests
are restricted to that test's live-server origin. It does not sign into the normal
local preview, change its records, or contact real providers. Screenshots and
Playwright traces are saved for inspection.

```sh
PONTORA_BROWSER_QA=1 venv/bin/python -m pytest -p testing.browser -m browser --reuse-db
venv/bin/python scripts/run_regression.py --output test-results/UNIQUE-RUN --detach
```

Only start a full run after the preceding DB test process has exited. The runner
executes application, migrations and browser partitions sequentially; records
revision, source fingerprints, step logs and exit codes; rejects changed-source
passes; and uses bounded macOS idle-sleep prevention. Do not edit the tested
worktree while it runs. Lid closure may still suspend it.

The prior `regression-20261130-email-triggers` passed with unchanged source. New
full-run evidence belongs to `regression-20261130-test-gaps`: verified passed with
unchanged source, 6,633 application tests, 30 migration tests, 18 browser tests and
256 JavaScript tests. All required gates passed. Expanded combined statement/branch
coverage is 89.99%; this does not imply every newly measured core module meets 90%.
See the release tracker for the exact revision, fingerprint and remaining hosted
and physical-device acceptance boundaries.
