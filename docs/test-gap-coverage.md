# Regression Gap Coverage

## December 12: Full Regression Verification

After all four coverage batches, the requested full regression passed: **8,086
Python tests** (162 browser cases), **355 JavaScript tests** and **15 visual-contract
tests**, plus migration-drift, partition-inventory and coverage gates. Duration
18m38s, exit 0. Evidence: `test-results/regression-20261212-plushie-coverage/status.json`.
Revision `c9e95a2` plus local additions; unchanged fingerprint
`a07dfbeebf6c5a9910409eac06a76966b965d84dd75f034a8d68bfc79a3ad8c5`, matched again
before this documentation update. Owner approved the scoped tests/docs push.
CI for that exact commit remains pending; unrelated local design-review changes
are not part of the release. Historical per-batch verification below is retained.

## December 12: Remaining Exception Journeys Added

Added 13 real Chromium cases across `test_booking_exceptions_browser.py`,
`test_terminal_recovery_browser.py` and `test_party_payment_handoff_browser.py`:

- Paid family move and participant removal on desktop/phone: preserve the surviving
  person's identity, choices and frozen recipe, release only removed materials,
  retain the original payment/order, leave the other family untouched and capture
  exactly one correctly addressed update with the current state signature.
- Two staff tabs: reject the stale review after another editor saves contact
  details; reopen and successfully retry without losing current details or money.
- Correct a cash payment without rewriting its original evidence; record an extra
  purchase, verify totals/history and download the resulting PDF receipt.
- Protected imported-booking choices and contact edits on phone/tablet: preserve
  review-only status and unavailable amounts, hide payment/email actions, and
  verify notification capture/worker execution creates no message, money or attempt.
- Receive part of a forecast delivery, reject workshop completion with a physical
  shortage, receive the remainder and complete with exactly one stock deduction.
- Square Terminal pending, lost-response and canceled-then-retried journeys:
  recover through actual staff controls, create no duplicate charge, then partially
  refund once while retaining the confirmed booking and accurate balance/history.
- Public party intake on desktop/phone: review, return to change headcount,
  recalculate tax/deposit/balance, accept policies and settle signed duplicate
  payment events into exactly one confirmed booking and ledger payment.
- Current saved-message composer: choose a payment-link template, attach a PDF
  statement, follow the rendered email link as the customer, pay the deposit and
  receive exactly one confirmation despite duplicate payment events/worker runs.
  Local manual messages intentionally remain drafts; this test explicitly queues
  that captured draft through the existing local simulator, not external delivery.

Final verification: **538 passed, four migration tests deselected**, 139.76s pytest
/ 145.00s runner. Evidence: `test-results/plushie-exceptions-final-20261212/status.json`,
HEAD `c9e95a2` plus local tests, unchanged within-run fingerprint
`24ab854eaae139b23b03ac19e46f4abea4e257f8f3cc41fef7b7816793338b31`.
Related suites cover editing, customer checkout, Terminal recovery, cash payments,
refunds, documents, inventory, imported-record safeguards and email requests.
Earlier fixture/selector failures were corrected before this passing run.
Documentation updated afterward; no full regression requested or run.

Reviewed screenshots of phone payment/refund and paid-move details, desktop cash
receipt and email composer, and phone public party review. Chromium touch emulation
used desktop 1440x900, phone 390x900/768 and tablet-width 1024x768/900; 1024x900 is
not a physical-tablet acceptance claim. Existing visual inventory callers reviewed;
no UI or reference baseline changed and no paired hosted comparison performed.

### Remaining Boundaries

The earlier table below is the audit that motivated this batch, not an unchanged
list of wholly missing journeys. Representative browser paths now cover its eight
unconditional areas. Branch combinations remain deliberately layered with backend
and JavaScript tests: payment arrival during a stale edit, changed package/processing
party checkout, supplier date changes after confirmation, imported calendar/prep
navigation, and individual provider decline/late-webhook variants are not each
duplicated as full browser journeys. The combined run includes the corresponding
available service tests; this is not a claim of exhaustive coverage.

Physical Square Terminal/network/decline acceptance, real provider checkout and
inbox delivery, physical devices/keyboards, other browser engines and paper printing
remain separate acceptance work. Camps remain conditional on launch scope. The
previously noted phone week-calendar text truncation is still a UI follow-up.
Application code, schemas, SBMC configuration/templates and hosted data are unchanged.
No new functional defect was established by this batch; no push or deployment.

## December 12: Medium-Priority Operational Journeys Added

`scheduling/tests/test_operational_journeys_browser.py` adds ten Chromium cases:

- Follow the actual delivered workshop-confirmation link, save one participant,
  reload and return for the other. Queued reminders render current completion
  state at delivery, omit the selection prompt/link after completion, and do not
  duplicate email or change the paid amount. Desktop and phone.
- Reject a save from an already-open customer form after the session starts,
  without saving choices or allocating stock.
- Follow the actual party email link, save partial guest progress, return and
  submit both guests without losing names/selections or double-reserving stock.
  Desktop and phone. The test resolves the delivered signed token rather than
  regenerating a potentially different timestamped token.
- Studio Prep: complete missing choices, add a persistent internal note, prepare
  both participants, open the print view, render a PDF, complete the booking and
  find it in completed bookings. Preparation preserves physical stock; completion
  deducts exactly once and preserves payment evidence. Phone and both tablet sizes.
- Switch Pacific/Central/Eastern studios and reload: calendar, editor,
  confirmation and reminder retain the same 10 AM local event time in winter and
  summer. Restricted staff cannot see unassigned studios or open their bookings.

Verification: **215 passed, three migration tests deselected**, 87.58s pytest /
89.49s runner, `test-results/plushie-medium-final-20261212/status.json`, unchanged
fingerprint `debb2f24a6ea4bf5703e14d43098d71d4054a26919fc9511b51078e5825dc72b`.
Then strengthened the final calendar capture to wait for a visible loaded event:
**all ten browser cases passed again**, 40.35s pytest / 42.33s runner,
`test-results/plushie-medium-browser-verified-20261212/status.json`, unchanged
fingerprint `af10333377c3d74ab875889dbdf58d5d8043bdc4bc9f1f22cb49b74c230f16b7`.
Both runs use HEAD `c9e95a2` plus local tests; the 205 related backend cases were
unchanged between runs. Documentation updated afterward. No full regression run.

Reviewed representative desktop follow-up, phone guest list/prep/calendar and
tablet print screenshots. The shared capability-based inventory fixture has
synthetic data and placeholder catalog images; these are workflow checks, not
Plushie branding acceptance. Existing visual inventory callers reviewed; no UI
or baseline changed and no paired demo comparison performed. Physical tablets,
mobile keyboards, other browsers and paper-printer output remain unverified.

## December 12: Reassessment After Both Test Batches

The initial high/medium gaps now have representative joined browser coverage,
not exhaustive coverage of every branch. Reviewed the browser-marked modules,
legacy TypeScript E2E tests, relevant Django suites and booking/payment/preparation
JavaScript tests. This is a source-based workflow audit, not a new whole-repository
coverage measurement. No new functional defect was demonstrated by these runs.

| Next priority | Remaining normal-use scenario | Existing coverage and precise missing boundary |
| --- | --- | --- |
| High | Square counter payment declines, is cancelled, loses connectivity or settles late; staff recovers without charging twice | `test_terminal_collection.py`, `test_square_payments.py`, `test_payment_recovery.py` and `terminal_collection.test.cjs` cover service/polling behavior. The new browser payment journeys use Stripe-shaped signed fixtures, not the Square terminal dialog through recovery and receipt. This is the most important provider-specific browser gap; physical Terminal acceptance is separate. |
| High | Move a paid family to another session, or reduce headcount, while preserving the correct people, selections, price and money | `test_booking_edits.py` covers moves, last-place races, participant removal and agreed pricing. New browser tests cover contact edits, durations and party headcount increases, not the session picker/removal review through destination roster, released stock and updated customer email. |
| High | Correct a cash entry, add an extra purchase, or partially refund an overpayment and inspect the receipt/statement | `test_terminal_payments.py`, `test_booking_refunds.py`, `test_booking_documents.py` and terminal/document JS tests cover accounting and PDF contracts. Missing one joined browser correction/refund workflow through the revised totals, immutable history, downloaded document and emailed attachment. Full cancellation refunds do not cover this branch. |
| Medium | Two open tabs: customer changes choices or another staff member records money after an edit preview | Revision/concurrency tests exist in `test_booking_edits.py`, `test_party_amendments.py`, `test_participant_preparation.py` and payment suites. Missing two-browser-context stale-error/reload/retry journeys proving entered work and current financial state are handled correctly. Customer cutoff is now covered but is a different condition. |
| Medium | Public party booking changes package/headcount before checkout, including a processing payment or stale quote | `test_customer_edits.py`, party intake suites and `party_experience.test.cjs` cover the rules. Current joined party lifecycle begins with staff intake; public direct-package intake/back/edit/payment handoff still lacks equivalent browser coverage. |
| Medium | An expected shipment arrives partially, then remaining materials are delayed after bookings already exist | `test_inventory.py` covers partial receipts, retries, finite stock and concurrent receipt/booking. Browser coverage checks future availability and delivery changes before checkout, plus ordinary preparation. Missing post-confirmation shortage handling and partial receiving through actual preparation/completion without counting expected stock twice. |
| Medium | Staff uses a protected imported Wix booking in normal calendar/prep screens | `test_imported_review_safety.py`, `test_review_import_choices.py`, `test_wix_review_import.py` cover payment/email fences, choices and import retry isolation. Missing joined browser verification that reachable controls keep those fences intact throughout an edited imported booking. |
| Medium | Staff sends a payment request; customer follows it, pays, and gets exactly one current confirmation | `test_payment_requests.py` covers permissions, retries, duplicate suppression and delivery. Cash intake and online checkout are joined separately; the payment-request UI-to-email-link-to-payment handoff remains unjoined. |
| Conditional | Multi-day camp booking and per-day roster/preparation | `test_camps.py` and `test_camp_payments.py` cover backend contracts. Browser journey remains appropriate only if camps are in the intended launch scope. |

Newly sharpened by this review: provider-specific Square browser recovery,
cash correction/extra-purchase documents, stale-tab user recovery and protected
import UI journeys. Do not describe these as completely untested features: their
backend/JS safeguards already exist. The next highest-value batch is the first
three rows, not duplicating more happy-path settings screenshots.

Visual observation: at 390px, the week calendar's short event block truncates its
details/time text. The event remains reachable and its detail dialog passed the
test, but readability needs a separate UI follow-up. Evidence:
`test-results/plushie-medium-browser-verified-20261212/browser/test_location_switch_keeps_calendar_editor_and_email_local_time[7-390].png`.
No UI fix or approval of this visual limitation is implied by the passing tests.

## December 12: High-Priority Journeys Added

Added 11 browser cases and strengthened eight existing calendar-dialog cases
to submit real forms and verify saved outcomes. These complement the six
incoming-stock browser cases added earlier; they do not replace backend tests.

| Priority area | New evidence | Remaining boundary |
| --- | --- | --- |
| Multi-participant workshop checkout | `test_plushie_checkout_browser.py`: choose now/later, required participant details, review/back/edit, exact total, signed payment events, confirmation and one customer email despite repeated worker runs. Desktop and phone. | Live provider checkout and inbox acceptance are not simulated-test evidence. |
| Staff phone/walk-in booking | `test_staff_booking_journeys_browser.py`: create two-seat booking, two cash payments, exact balance/ledger, confirmation capture, reload and calendar roster. Desktop and phone. | Payment-request composer/delivery is still covered separately by integration tests, not this joined cash journey. |
| Party lifecycle | `test_party_lifecycle_browser.py`: staff-created approval inquiry through reservation and online deposit/balance; direct staff package through cash deposit/balance; customer guest choices; completed choices suppress due reminders; headcount increase preserves choices and recalculates tax/balance. Desktop and tablet portrait. | Public party intake, partial guest-save/reload and live delivery remain separate acceptance boundaries. Staff direct packages intentionally start offline; the test does not silently attach an online account. |
| Calendar submissions and recurrence | `test_staff_notification_browser.py` now submits all four edit/cancel modal actions at phone/tablet sizes and verifies persistence and exactly one matching email. `test_staff_booking_journeys_browser.py` submits one/following recurring edits, checks affected session/reservation durations and capacities, exact recipient sets, and reopens the saved editor. | Not every recurrence/conflict combination is repeated in a browser; existing integration tests remain essential. |
| Paid cancellation | `test_plushie_checkout_browser.py`: individual versus whole-session cancellation, pending refunds create no refund ledger entry, verified completion refunds only affected orders, exact customer emails, private-note exclusion, repeated processing/reload creates no duplicate refund. Tablet landscape. | Provider refund settlement and physical terminal behavior need provider/hardware acceptance. |
| Interrupted/retried checkout | `test_plushie_checkout_browser.py`: return without payment cannot confirm a booking; retry reuses the attempt; duplicate signed events record one payment; later balance payment creates only the correct second charge and clears the balance. | Browser refresh/retry and signed-event recovery are covered; this is not a new concurrency or external outage simulation. |

Final combined targeted run: **338 passed**, 245.12s pytest / 248.58s runner,
including 34 browser cases and the related checkout, staff intake, party
amendment, guest-list, recurring-edit, session-change, cancellation and payment
recovery suites. Evidence: `test-results/plushie-priority-final-20261212/status.json`.
HEAD `c9e95a2`; unchanged within-run fingerprint
`807e28dd8e77ea4bad4a1949e750d060f9f79dadd617125c11b4f3cb9ef0eb7c`.
Subsequent changes are documentation only. Earlier new-test fixture/selector
errors were corrected before this passing run; application code was unchanged.

Chromium touch emulation covers desktop 1440x900, phone 390x844/390x900,
tablet portrait 768x1024 and landscape 1024x768 across these modules.
Representative desktop party payment, tablet reservation/payment, phone workshop
confirmation and phone calendar-editor screenshots were inspected. Existing
visual inventory callers were reviewed; no UI changed, paired hosted comparison
was run or visual baseline approved. Physical devices/other browsers remain
unverified. Provider responses are controlled fixtures, browser provider redirects
are intercepted locally and mail uses an in-memory backend. No full regression,
push, deployment, live payment or real customer email was performed.

## December 12: Normal Plushie Workflow Review

This is a source review, not a fresh test run or a statement that these features
are broken. Existing backend/service/request coverage is substantial. The main
gap is joined browser journeys that prove UI actions, saved records, customer
messages and financial outcomes agree. A Django `Client` test, even one named
`browser_flow`, does not exercise browser JavaScript. Existing browser tests for
shared school trial booking do not establish Plushie workshop/party coverage.

| Priority | Everyday scenario to strengthen | Existing evidence and missing boundary |
| --- | --- | --- |
| High | Parent books a workshop for several participants, chooses designs now or later, pays and receives confirmation | `test_experience_demo.py`, `test_workshop_followup.py` cover backend behavior; the incoming-stock browser journey books one participant with simulated checkout. Missing joined multi-participant browser checkout, back/edit, refresh/retry and deferred-selection journeys with controlled provider events. |
| High | Staff books a phone/walk-in customer into a session, records cash or sends a payment request | `test_staff_workshops.py`, `test_staff_parties.py` cover intake and permission/payment contracts. Missing browser submission through the resulting calendar/reservation, balance and notice. |
| High | Party inquiry becomes a reservation; host pays a deposit, submits guest choices, changes headcount and pays the balance | `test_staff_parties.py`, `test_guest_lists.py`, `test_party_amendments.py`, `test_checkout.py` cover parts. Missing a joined party browser lifecycle asserting the agreed quote, surviving selections, payment balance and reminder suppression. |
| High | Staff edits/reschedules from the calendar, including one versus following recurring sessions | `test_recurring_session_editor.py` covers persistence/conflicts. `test_staff_notification_browser.py` mounts calendar dialogs and previews but does not submit them; its recurring test changes recipient scope only. Add actual submission, calendar refresh, reopen/persistence and exact affected-recipient assertions. |
| High | Cancel one paid reservation without cancelling other families, or cancel the whole session and handle refunds | `test_reservation_cancellation_email.py`, `test_booking_refunds.py` cover backend contracts. `test_browser_regression.py` submits session cancellation without refund. Missing paid individual/session browser cancellation through refund status, accurate remaining balance and single-recipient/multiple-recipient notices. |
| High | Customer closes checkout, returns, retries, or payment completes while the browser shows pending | `test_payment_recovery.py`, `test_square_payments.py`, `test_terminal_collection.py` cover money protections. Missing Plushie browser recovery/status transitions proving one booking/payment, no premature confirmation and correct remaining balance. Simulate provider events; hardware/provider acceptance remains separate. |
| Medium | Customer follows confirmation/reminder links, completes only some choices, then returns later | `test_notification_journeys.py` joins real customer POSTs to the worker; `test_browser_regression.py` completes one remaining selection. Missing browser email-link-to-partial-save/reload/completion journey, including the customer cutoff and reminder wording after completion. |
| Medium | Staff works through today's roster: edit choices, add notes, mark prepared, print and complete | `test_studio_preparation.py`, `test_participant_preparation.py`, `test_completion.py` cover rules and print HTML. Missing joined tablet browser actions and print rendering; physical printing is not established by HTML assertions. |
| Medium | Staff switches studios and schedules in Pacific, Central or Eastern time | `test_location_access.py`, `test_staff_parties.py`, `test_customer_calendar_choices.py` cover scope/timezone contracts. Missing joined multi-location browser journey asserting the same local event time in calendar, editor, confirmation and reminder, plus restricted-staff navigation. |
| Conditional | Family books a multi-day camp and staff sees each occurrence correctly | `test_camps.py` includes request-level registration and all-or-nothing capacity/payment protections, not a real browser journey. Add camp registration/calendar/preparation E2E if camps are in the intended launch scope. |

Do not replace detailed integration/concurrency tests with enormous brittle UI
tests. Use focused journeys with explicit saved-state, totals and recipient
assertions, plus representative phone/tablet coverage. Start with workshop and
party booking, calendar submissions, paid cancellations and payment recovery.
Settings/composer previews, branding, resend and inline locations already have
browser tests; prioritize the missing operational journeys over duplicating them.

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
