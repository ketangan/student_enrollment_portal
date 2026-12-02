# Release Tracker

### December 1: Isolated Parallel Regression Benchmark (Demo Push Approved)

- Owner approved test optimizations without deleting tests or reducing quality.
  Two whole-file application partitions, migration tests and browser tests now run
  concurrently, using separate disposable local test databases and upload folders.
  JavaScript runs alongside them. Application and migration assertions are retained;
  migration test bodies have not been refactored in this first benchmark.
- Explicit migration markers replace name-based routing. A complete inventory and
  execution check rejects missing, duplicate or incomplete worker selections.
  Five parametrized tests now have stable IDs; randomized inputs are unchanged.
  Coverage is combined from every worker with unchanged thresholds. CI uses the
  same grouping. Serial mode supports a like-for-like follow-up comparison.
- Targeted runner/safety/coverage checks: 69 passed. Targeted branch/statement
  coverage: runner 95.26%, partition plugin 100%, inventory checker 93.22%, database
  safety 100%. Evidence: `test-results/parallel-runner-targeted.xml` and
  `test-results/parallel-runner-targeted-coverage`.
- Full collection audit: 6,992 cases assigned exactly once (3,447 per application
  worker, 33 migration cases, 65 browser cases). The 27 renamed payment/scheduling
  cases passed on the isolated application worker database; evidence:
  `test-results/parallel-stable-cases.xml`. `git diff --check` passed.
- Benchmark requested at `/private/tmp/pontora-regression-20261201-parallel-workers/`.
  Completed successfully in 10m55s: 6,894 application, 33 migration and 65 browser
  tests passed (6,992 total). JavaScript, exact-once inventory, migration drift and
  all combined coverage gates passed. Source fingerprint stayed unchanged:
  `ef190544a6be49e5b940268dedf5bfe05c6c604cdc19e089cf237a94a9a1a981`.
  Compared with the preceding 27m34s run, this saved about 16m39s (60% less wall
  time). That baseline had two subsequently corrected stale test failures; this
  is one observed comparison, not a guarantee across machine load/cache states.
- No application behavior or preview configuration changed. No production or demo
  database is used. Owner approved pushing these test/runner/CI/documentation changes
  to `main` after the successful benchmark. Only release documentation changed after
  that run; GitHub CI on the pushed revision remains pending. Production promotion
  is not authorized. Unrelated nested worktree changes are excluded. Prior revision `0daded2`
  passed GitHub CI run `46777589631`; actual demo deployment remains unverified.
  Operational instructions: `docs/regression-testing.md`.

### December 1: Approved Demo Push, Regression Corrections

- Owner requested deployment before any further regression-speed optimizations.
  No new categorization, parallel workers or migration-test refactoring is included.
  Previously implemented settings, timezone, inline-room and payment work is included.
- Full run `/private/tmp/pontora-regression-20261201-application-drafts/` completed
  in 27m34s with unchanged source fingerprint
  `0e023e4a27481a6db847a0ad6dca59fd0d792c647e753c2be6eb405d8c83e2b3`.
  Application: 6,857 passed, two failed. Migrations: 33 passed. Browser: 65 passed.
  Migration drift, JavaScript tests and all coverage gates passed.
- Both failures were stale test contracts: admissions supplied only a succeeded
  status without payment identity/amount, and room settings expected the replaced
  standalone Add Room link. Updated the payment fixture with complete evidence;
  updated the room assertion to verify the inline link and opened editor.
  No application code changed after the full run.
- Correction verification: 137 tests passed across admissions, settings layout,
  inline rooms and payment protection/draft flows. Evidence:
  `test-results/pre-push-regression-corrections.xml`. `git diff --check` passed.
  The original full run remains recorded as failed; it is not relabeled as passing.
- Push to `main` approved for demo only. GitHub CI must pass on the pushed revision
  before automatic demo web/maintenance deployment. Deployment confirmation remains
  pending. Production promotion is not authorized. Nested local agent worktree
  changes are excluded from the release.

### December 1: Unpaid Applications Remain Drafts (Local Review)

- Owner approved removing unpaid completion when an application fee is required.
  Missing Stripe credentials and provider failures now retain the draft, send no
  enrollment confirmation and offer Retry. Processing payments offer Check payment.
  Single-form and multi-step callers use the same fee decision without treating
  credential availability as a waiver. Existing configured `waived_for_forms`
  rules and fee-disabled schools remain supported; no separate staff waiver UI
  was introduced. SBMC's configured fee-disabled enrollment remains unchanged.
- Reuses existing Stripe account/environment validation, payment verification,
  draft locking, completion, enrollment and email delivery. Additive migration
  `core.0079_draft_application_payment` stores an immutable quote and unique
  nullable provider identity on drafts; existing drafts retain their data/tokens.
  Applied only to the existing isolated local preview database, not demo/production.
- Refreshes and concurrent retries reuse the same idempotency key, provider
  identity and amount. Ambiguous attempts older than 23 hours, or whose account
  credentials changed, require reconciliation rather than risk a duplicate charge.
  Stripe can prune idempotency keys after 24 hours:
  https://docs.stripe.com/api/idempotent_requests
- Verified signed success webhooks can finish newly tracked applications after
  the browser closes, including webhook-before-create-response ordering. They
  retrieve authoritative payment evidence, retain school/admission gates and
  reuse completion deduplication. Separate paid drafts preserve each payment's
  evidence instead of silently merging by family name/email. Development bypass
  cannot override a payment attempt already underway.
- Deployment dependency: school-owned application-fee webhooks and their signing
  secrets must be configured for browser-independent completion. Legacy untracked
  intents retain browser-confirmation behavior. Existing notification delivery
  services are unchanged; this is not a new guaranteed email-delivery mechanism.
- Final targeted verification: **408 passed**, including 11 Chromium browser
  checks at 1440x900 and 390x900 (touch-enabled phone emulation), SBMC enrollment,
  Kidworks, payment failure/retry/processing, duplicate confirmations, concurrent
  creation, wrong evidence, account isolation, explicit configured waivers and
  migration preservation. Manually inspected payment screenshots. No real Stripe
  charge or physical-device verification was performed.
- Targeted statement/branch coverage: payment validator 100%, new payment-attempt
  helper 95.45%, application webhook module 88.57%; combined 92.86%. These are
  targeted figures, not full-regression coverage. No thresholds were reduced.
  Evidence: `test-results/application-drafts-final.xml`,
  `test-results/application-drafts-coverage.json`, and `test-results/browser/`.
  Migration drift check and `git diff --check` passed. Existing duplicate jazzmin
  template-tag warning remains. Preview continues on port 8002.
- Separate existing UI finding: SBMC's phone Email Templates header clips the
  Add Template button text. This payment batch does not change that settings UI;
  record it for a scoped follow-up rather than claim all SBMC UI is clean.
- Requested detached regression output:
  `/private/tmp/pontora-regression-20261201-application-drafts/`.
  Results pending; runner records base revision and full working-tree fingerprint,
  logs, exit status and bounded sleep prevention. Do not attribute prior regression
  results to these changes. Subsequent demo push approval is recorded above.

### December 1: Enrollment Test Gaps and Payment Evidence (Local Review)

- Stopped `/private/tmp/pontora-regression-20261201-inline-room-rerun/` at the
  owner's request before edits. Runner and child processes exited; durable status
  records KeyboardInterrupt, exit 1 and unchanged source. This is a cancelled run,
  not a completed regression result. At that point full regression was not restarted;
  the subsequent application-draft batch above records the next requested run.
- Added 96 behavioral backend cases across legacy enrollment email editing,
  submission actions and payment protections, plus four Chromium browser cases.
  Existing branded/booking email flows and SBMC enrollment services are reused;
  no parallel UI, model or email-delivery implementation was introduced.
- Email tests verify real create/edit persistence, length/empty-body validation,
  owner/editor/viewer and school/purpose isolation, deactivate/reactivate compose
  visibility, token validation/duplicates/deletion confirmation and audit records.
- Submission tests exercise portal CSV/ZIP/print output (not just admin helpers),
  filters, mixed-school/invalid IDs, duplicate/missing files, exact print limit,
  escaped content, actual contact/status writes, terminal-status preservation,
  manual enrollment audit context and transactional rollback on audit failure.
- Payment tests use real completion/database/email-outbox paths; only external
  Stripe responses and deliberate failures are substituted. Cover wrong redirect
  claims, provider failure/retry, expiration/ownership, development-only access,
  unchanged paid evidence, notification failure and concurrent confirmation
  yielding exactly one submission and one email pair.
- New tests reproduced expired-draft acceptance by dev bypass and missing explicit
  production defense when settings conflict. Added expiry and IS_PROD guards.
  Normal configuration already disables bypass in production; this is additional
  protection, not evidence that deployed production had bypass enabled.
- With explicit owner approval, application-fee confirmation now validates Stripe
  intent ID, succeeded status, school/draft metadata, USD and exact amount received.
  New intents carry server-generated `application_fee_cents` metadata so an
  in-progress paid quote survives later configuration changes. Old intents without
  this quote must match the current configured fee. A legacy intent whose fee
  changed may require staff reconciliation; it is not silently marked paid.
  No payment schema migration or change to subscription/booking payment services.
- At that stage, deliberately unchanged business policy: failure to create a Stripe application
  fee intent can still complete the application unpaid (existing Phase 18 test).
  The subsequent owner-approved application-draft batch above supersedes that policy.
- Verification: final targeted batch 326 passed, exit 0, including SBMC workflows,
  deployment/domain isolation, original payment/email/export tests and coverage
  gate tests. Final submission-action rerun 25 passed (two additional cases,
  328 unique backend/gate cases overall). Four browser cases passed at 1440x900
  and 390x900, exercising real editor save/reload and rejected-payment feedback.
  Manually inspected payment screenshots. No physical-device or real Stripe
  charge verification; no visible UI markup was changed in this batch.
- Targeted combined statement/branch coverage: legacy email view module 98.5%,
  new payment validator 100%, bulk contact/download/print and inline-status
  functions 100%, profile-export function 94.44%. These are targeted measurements,
  NOT a new full-suite coverage claim. Email views and the payment validator now
  join the existing 90% per-module regression gate without lowering any threshold.
- Evidence: `test-results/coverage-gap-final.xml`,
  `test-results/submission-actions-final.xml`,
  `test-results/enrollment-action-browser.xml`,
  `test-results/coverage-gap-final.json`, and
  `test-results/enrollment-action-browser/`. Base revision:
  `cafe436c238111b6c682480447284c22603308e9`.
  Tested-source SHA-256: `047d8fc688bab6876e0b8a771f1e50f7df164dc311680ea12d49d183b8c38c5e`
  (SHA-256 of ordered shasum output for views_public.py, application_fee_validation.py,
  the four new test files, test_phase18.py, test_enrollment_link_domains.py,
  testing/coverage_scope.py and scripts/tests/test_coverage_scope.py).
- Remaining previously identified gaps: other submission/operations workflows,
  broader notification failure cases, legacy demo seed commands and physical-device
  coverage. No push, demo activation or production promotion performed.

### December 1: Inline Add Room and Regression Corrections (Local Review)

- Completed US-zone/runtime regression: 27m22s versus baseline 28m51s (about
  1m29s / 5% faster, not a major speedup). Exact source remained unchanged.
  Application stage: 6,732 passed and two failed; migrations: 32 passed;
  browser, JavaScript and all coverage gates passed. Run evidence:
  `/private/tmp/pontora-regression-20261201-us-zones-runtime/`.
- Both failures were existing setup tests posting UTC for a new location.
  Updated those fixtures to valid US zones so they again exercise inventory
  initialization and audit-failure rollback, without relaxing assertions.
- Add room now opens an inline row in its location. Reuses RoomForm, setup
  permission checks, validation, duplicate protection, audit and persistence;
  Add/Edit share one partial. The server fixes the new room's location from
  the authorized enclosing section, ignoring a tampered posted location.
  Existing standalone URLs remain supported. No changes to enrollment/payments.
- Backend targeted checks: 162 passed. Browser checks: 14 passed, including
  cancel/no-write, invalid input, focus, save/reload, location ownership and
  desktop/phone/tablet layouts. Screenshot review prompted a scoped validation
  alignment fix; all six final browser cases (four-viewport room workflows plus
  isolation checks) passed after that change. Inspected clean screenshots at all
  four sizes; final XML is `test-results/inline-add-room-browser-final.xml`.
  Evidence: `test-results/inline-add-room-targeted.xml`,
  `test-results/inline-add-room-browser.xml`, and
  `test-results/inline-add-room-browser/`. Physical-device checks remain pending.
- Requested next detached full regression:
  `/private/tmp/pontora-regression-20261201-inline-room-rerun/`.
  Results pending; no push or deployment.

#### Coverage Follow-up From the Completed Run

These are verified test gaps, not claims that the corresponding features are
broken. Review used the full coverage JSON plus source, routes and existing tests.
Overall measured coverage is 90.05% combined, but branch coverage is 86.28%.
`testing/coverage_scope.py` excludes many older core modules from the per-module
90% gate, while still reporting them. Passing the gate does not mean each
customer-facing workflow is adequately tested.

1. **Enrollment email templates (high):**
   `core/views_school_email_templates.py` is 36.5% covered. Legacy create/edit
   POST paths and custom-token create/delete have little or no execution.
   Existing legacy tests largely check GET markup and rendering. Add real
   save/read-back, validation boundaries, cross-school/role denial, delete and
   reactivate visibility, token-in-use protection, audit and safe-redirect cases.
   The branded workspace tests do not substitute for the legacy path.
2. **Submission exports and bulk actions (high):**
   `core/views_school_submissions.py` is 68.14% covered. Profile export, inline
   status, bulk mark-contacted, bulk download and bulk print bodies have 0%
   coverage. Existing export-profile tests exercise Django admin helpers, not
   these portal routes. Test mixed-school IDs, viewer denial, CSV values and
   escaping, ZIP filenames/duplicate or unreadable files, print limits, empty
   selections, status validation and actual persisted/audited outcomes.
3. **Enrollment payment bypass/completion (high):**
   `core/views_public.py` is 79.61%; the dev payment-bypass body is unexecuted,
   and draft completion is 52.2%. Add endpoint/config tests proving bypass stays
   unavailable in production, school/draft ownership, expired/replayed drafts,
   and exactly one completion/notification. Configuration already contains a
   production guard; this finding is missing verification, not a proven bypass.
4. **Operations access lifecycle (high):**
   `core/views_ops.py` is 70.09%; welcome-email and demo-token-extension bodies
   have 0% coverage. Exercise operator-only POST, missing/expired/current tokens,
   correct school, extension baseline, audit evidence and failed email feedback.
5. **Enrollment notification failures (medium):**
   `core/services/notifications.py` is 84.77%; resume/status link functions are
   62.5%/58.8%. Add missing sender/recipient, transport exception, correct school
   connection and failure-alert assertions. Delivery failure must not appear as
   success or leak a different school's link. Some success/domain tests exist.
6. **Demo seed commands (medium, inventory first):** seven legacy school/demo
   seed commands have 0% coverage. Confirm which remain supported, then test
   environment guards, repeatability, reset scope and preservation of unrelated
   tenants. Retire unused commands rather than testing dead code for a number.
7. **Browser/device evidence (release limitation):** the shared browser fixture
   exercises Chromium. Responsive touch emulation and axe do not establish
   Safari/iOS, Android keyboard, physical tablet or printer behavior. Keep a
   small cross-browser/device release checklist for actual customer workflows.

Prioritize 1-4 as route-level behavioral tests, then notification failures.
Do not replace existing assertions with mocks or disable checks to raise the
percentage. Expanding the core coverage gate should follow meaningful coverage,
not lower thresholds or exclude additional production code.

### December 1: US Time Zones and Regression Runtime (Local Review)

- Replaced the worldwide Python zoneinfo dropdown with one shared US shortlist:
  eight state-region choices plus Puerto Rico/USVI, Guam/Northern Mariana Islands,
  and American Samoa. Friendly labels retain IANA values and daylight-saving
  behavior. No external API was involved. Repository audit found no second
  worldwide selector; inline and standalone location editors reuse LocationForm.
- Existing saved zones outside the shortlist remain selectable only on that
  record. Existing scheduling locks, authorization and stored timestamps are
  unchanged. No database migration or SBMC policy/default change.
- Regression optimization: session-cancellation and initial-ledger migration
  tests check rollback at their feature boundary before upgrading preserved
  records to latest, avoiding duplicate full-history round trips. Moved the
  existing Square upgrade test into the migration stage by correcting its name.
- Browser tests share a loopback-only Chromium server but retain per-test clients,
  isolated contexts/cookies, network restrictions, screenshots and traces. Python
  and Node Playwright versions are checked; browser teardown is bounded and tested.
  No test database concurrency or asynchronous-Django safety bypass was added.
- Targeted verification: 63 backend/migration tests and 18 browser/runtime checks
  passed. Browser evidence: `test-results/us-timezones-browser.xml` and
  `test-results/us-timezones-browser/`. Manually inspected new-location screenshots
  at 1440x900, 390x844, 768x1024 and 1024x768. SBMC/French settings navigation
  checks passed at desktop/phone widths. Physical devices remain unverified.
- Baseline `/private/tmp/pontora-regression-20261201-settings-panels/` passed all
  stages, exit 0, unchanged source, in 28m51s (application 15m27s, migrations
  9m56s, browser about 3m16s). Baseline fingerprint:
  `c5d6c4dd3f93741a4b613fa1018a6c8bcdd8f7800aa50d4862e6c0a20d877e82`.
- New timed full regression requested, detached, at
  `/private/tmp/pontora-regression-20261201-us-zones-runtime/`; results and speed
  comparison remain pending until checked. Logs retain exact source fingerprint,
  revision and per-stage timestamps. No push or deployment requested.

### December 1: Settings Contrast and Square Account Panels (Local Review)

- Darkened shared settings muted text, including navigation, with scoped theme
  colors. Whole-page accessibility checks now pass for booking locations and
  integrations; school navigation checks pass for SBMC and French-class settings.
- Square Add and Manage now expand full-width below their headers. Added clear
  Close/Cancel controls, focus restoration, account identity marks, a direct
  Connect action for disconnected accounts, and a separate disconnect area.
  Removed obsolete spacing rules that conflicted with the new layout.
- Existing server forms, account IDs/revisions, authorization, OAuth, mapping,
  retries and payment services are unchanged. Account names remain required,
  unlike the optional label in the reference image, to preserve current validation.
  No provider calls, charges, connections or disconnections were performed manually.
- Targeted verification: 174 backend tests, 12 Chromium browser cases and two
  JavaScript tests passed (exit 0). Browser evidence covers 1440x900, 390x844,
  768x1024 and 1024x768; SBMC/French settings navigation also checked at desktop
  and phone widths. Manually inspected screenshots and local Plushie Chrome
  expansion/closing. Physical-device keyboards and live Square OAuth remain
  unverified. Evidence: `test-results/payment-settings-targeted.xml` and
  `test-results/payment-settings-browser/`. Final spacing cleanup was covered by
  the final browser rerun; backend behavior did not change.
- Full regression requested next, detached, with durable per-stage logs,
  source fingerprint, revision and bounded macOS sleep prevention in
  `/private/tmp/pontora-regression-20261201-settings-panels/`.
  Checked December 1: all stages passed, exit 0, unchanged source, in 28m51s.
  This baseline does not cover the subsequent US-zone/runtime changes above.
  No push or deployment.

### December 1: Inline Location and Room Editors (Local Review)

- Add location opens above the list; Edit location replaces its header while
  retaining the room list; Edit room replaces that row. Reuses existing forms,
  setup writer, authorization, stock initialization, audit trail and revision
  protection. Errors stay inline. No migrations or changes to SBMC enrollment,
  payment logic, tax policy or room-capacity rules.
- Preserved the actual time-zone rule: locked after scheduling records exist,
  not immediately upon location creation. Existing standalone URLs remain valid.
- Targeted backend suite: 131 passed, exit 0. Four Chromium touch-emulated
  browser workflows passed, exit 0, at 1440x900, 390x844, 768x1024 and 1024x768.
  Added regression coverage for create/save/cancel/reload, invalid input,
  focus, touch targets, field/column alignment, overflow, stale writes and
  cross-school/location authorization. Existing CI browser discovery includes
  the new marked tests. No full regression was started.
- Manually inspected editor screenshots across those sizes and opened all three
  editors in the existing local Plushie Chrome preview. No preview records were
  changed. Physical-device/virtual-keyboard and other-school manual checks remain
  pending. Existing shared navigation muted-text contrast fails whole-page axe;
  new form-scoped accessibility checks pass. That broader contrast issue is not
  changed by this work.
- Evidence: `test-results/location-inline-targeted.xml` and
  `test-results/location-inline-browser/` (XML, screenshots, browser traces).
  Base revision `cafe436c238111b6c682480447284c22603308e9`; final targeted-source
  fingerprint `38912bfad35f25db76725b145347fb892562d1207519407521d512a0619adf89`
  is SHA-256 of ordered `shasum -a 256` output for views.py, locations.html,
  location_inline_form.html, location-editors.css, test_location_inline.py,
  test_location_inline_browser.py, test_location_access.py,
  test_settings_layout.py, test_setup.py and test_location_tax_defaults.py.
  Backend rerun includes the final permission-test additions; browser run used
  the same application and browser-test source. Not pushed or deployed.

### November 30: Hosted Plushie Demo Review Data

- Through the authenticated demo UI, added six missing system templates:
  party/workshop appointment reminders, payment/refund confirmations, and
  reservation update/cancellation. Compared each editor's name, subject, heading
  and HTML body with local before saving; all matched. Existing templates and
  notification preferences were preserved.
- Copied the three missing local saved messages: Sample - Before your visit,
  Sample - After your visit, and Preview check - visit details. Preserved rich
  message content through HTML paste and verified save confirmations.
- Added three unpublished Pasadena workshop sessions on December 2, 3 and 4,
  2026, 10 AM-noon PST, eight seats each, Workshop studio. Verified after reload:
  five calendar events total, including the two pre-existing booked events.
  New samples have no reservations, charges or outgoing emails; draft visibility
  keeps them off public booking pages. No production or SBMC changes.
- Data-only operation through existing forms; no application code, migrations,
  regression run or deployment. Manual verification used desktop Chrome.

### November 30: CI Email History Browser Synchronization

- Run `46552836128` installed Chromium successfully; application and migration
  jobs passed. Browser trace showed the test opening the old email row while the
  Failed filter request was pending. List replacement then collapsed that row.
  The detail response contained Resend; this was not a delivery-permission failure.
- The browser test now waits for the selected filter and completion of list
  loading before opening the message. An intentionally delayed real filter
  response exercises this ordering on all four viewport sizes. No application
  behavior or assertions were removed.
- All 45 browser tests passed, exit 0, on unchanged fingerprint
  `6e04055a2fc9e896f00a8fc3d5a4770f06b9c837f505e6bc13fcff1430199389`
  based on `ba34f35`. Evidence, traces and JUnit results:
  `test-results/ci-filter-race-verified/`. Only this record changed afterward.
  Desktop Chromium emulation covered 1440x900, 390x844, 768x1024 and 1024x768;
  this does not establish physical Android compatibility.
- GitHub full CI and demo deployment remain pending for the correction.
  Production remains untouched.

### November 30: CI Browser Runner Compatibility Fix

- Main CI run `46546897504` failed during browser installation, before browser
  tests ran: `ubuntu-latest` selected Ubuntu 26.04, unsupported by pinned
  Playwright 1.57.0. The missing browser artifact was a downstream consequence.
- Pin the Python test runners to supported Ubuntu 24.04 and add a workflow
  contract test. Application code, dependencies and coverage gates are unchanged.
- The preceding full local regression passed; Linux runner verification requires
  the corrected GitHub CI run. Demo deployment remains CI-gated; no production
  promotion is authorized.
- All five targeted workflow tests and `git diff --check` passed. The failed
  GitHub run's application and migration partitions both passed. No application
  changes or test-gate bypasses are included in this workflow-only correction.

### November 30: Regression Follow-Up and Approved Demo Release

- `regression-20261130-notifications-shared-time` completed with unchanged source:
  6,700 application tests passed, one failed; 31 migration and 45 browser tests
  passed. JavaScript, migration drift and coverage gates passed.
- The sole failure expected the removed booking-template Active control to hide
  a saved message. Updated the integration contract to verify omitted Active and
  legacy inactive records stay selectable, while confirmed deletion removes the
  record and composer option. No application behavior changed.
- All 41 targeted template-source/preference tests passed with unchanged source
  in `test-results/regression-template-source-fix-20261130/`.
- Owner requested a replacement detached full run:
  `test-results/regression-20261130-notifications-shared-time-rerun/`.
  Completed successfully at November 30, 4:25 PM PST: 6,701 application,
  31 migration, 45 Chromium browser and 261 JavaScript tests passed. Migration
  drift, JavaScript coverage and established Python coverage gates passed.
- The run and pre-release working tree both matched fingerprint
  `f9b1c0e4e04adedc2dbcbfcab2f6100256d23615814cfdeb81f25d0040d4cfed`
  on base revision `269d1c1bd5e662957bee0a04a20bd04a3e90b4d4`.
  Only this release-record update follows verification.
- Owner approved pushing this tested batch, including the French-class demo
  changes, to main. Earlier local/unpushed entries below describe their status
  at implementation time and are included in this release batch. Demo deployment
  remains gated by GitHub CI; production promotion/activation is not authorized.
  Physical Android and real-inbox checks remain unverified.

### November 30: Shared Recurring Start Time (Local, Unpushed)

- New-session recurring mode uses one required start time for every selected
  weekday, retaining the existing recurrence writer and legacy POST compatibility.
  Existing mixed-time series and enrollment scheduling are unchanged.
- Seats default to one. Starts/ends/duration/seats share an aligned row on larger
  screens and reflow on phones; interval wording is week/weeks. Asset versions
  refreshed. Price adjustment remains the previously requested pricing feature;
  its audit field is now labeled Internal adjustment note. The existing shared
  customer composer remains separate and appears when reservation values change.
- Targeted checks: 102 application, 10 JavaScript and four Chromium layout tests
  passed. Evidence: `test-results/shared-session-time-targeted-verified/`,
  `shared-session-time-js/` and `shared-session-time-browser-verified/`.
  Browser sizes: 1440x900, 390x844, 768x1024 and 1024x768; manually inspected the
  existing local calendar dialog without creating sessions. The final browser
  pass checks visible date-picker alignment, not hidden underlying inputs.
  Only asset cache version and this log changed afterward. Physical Android
  remains unverified. No full regression or push performed.

### November 30: Booking Notification Preferences and Saved Messages (Local, Unpushed)

- Booking notifications now list each system event under Automatic, with separate
  preferences and scoped pencil links to the existing template editor. Saved
  messages contains staff-created reusable booking templates, including those
  previously hidden by the old Active flag. Booking editors no longer expose
  Active. Enrollment/SBMC template activation and editing retain their controls.
- Automatic preferences gate capture and queued delivery. Staff edit/cancel
  preferences only set form defaults; explicit per-action opt-in remains allowed.
  Payment requests retain their explicit Send action, with an editor link but no
  redundant switch. No new automatic payment-request behavior was introduced.
- Scheduling migration 0067 adds per-event preferences. Empty preferences preserve
  legacy defaults; explicit preferences are authoritative after settings are saved.
  Legacy grouped columns are derived compatibility summaries. Financial activation
  timestamps continue to prevent historical backfill. No production activation.
- Staff-created saved messages have bottom-left Delete with inline Keep/Delete
  confirmation. System templates cannot be deleted. Deleted message templates do
  not change captured email snapshots. All actions retain school/role scoping.
- Failed Recent emails have Resend through the existing fenced outbox, snapshot,
  eligibility and transport guards. Unknown outcomes and sent/in-flight emails
  cannot be resent. Duplicate requests queue once; network uncertainty requires
  refreshing details before another action. Retry limits remain unchanged.
- Targeted verification passed: 540 application tests, four migration tests,
  31 browser tests, and all 261 JavaScript tests. The browser pass caught and fixed
  a Resend form-action collision; local visual review caught a destructive-button
  specificity override. Final CSS/asset changes were rechecked with all six new
  settings/enrollment browser cases, including explicit red Delete assertions.
  Model/migration drift and diff checks passed. Existing duplicate Jazzmin tag
  warnings remain unrelated to this change.
- Durable logs, revision/fingerprints and exit status are under
  `test-results/notification-preferences-20261130-{verified,migrations,browser-complete,browser-style,js-final}/`.
  Application/migration/browser-complete source fingerprint:
  `aca5dd8826f526f714ed0c764c9b556b9876f75a225dbce4f9f17b5c893d709f`.
  Final CSS/browser assertions and JavaScript source fingerprint:
  `b0afcdf153c85f87bfa63069de90427377dae466edc0d0fbede79cd63f0ee0e5`.
  Each passing run recorded unchanged source. Only this result documentation
  changed after final verification; the earlier failed setup-only browser command
  omitted the required fixture plugin and was rerun with `-p testing.browser`.
- Chromium checks covered 1440x900, 390x844, 768x1024 and 1024x768, including touch
  controls, persistence, permissions, preview navigation, delete/Keep and Resend.
  Manually inspected screenshots and the existing signed-in Chrome local preview;
  the previously hidden saved template now appears. Applied migration 0067 only
  to the existing preview database and restarted its existing port 8002 server.
  No local customer messages were deleted or sent, and saved preferences were not
  changed during the manual check. Physical Android, virtual keyboard and real
  inbox delivery remain separate acceptance checks.
- The preceding full regression passed, but does not certify these changes.
  No new full regression, push or deployment was requested for this iteration.

### November 30: Shared Staff Notification Composer (Local, Unpushed)

- Reuses the existing booking template/token renderer, school branding, preview
  partial, permission checks, cancellation/refund services and fenced outbox.
  One form partial/controller now serves session edits/cancellations (including
  recurring changes) and individual workshop/party reservation edits/cancellations,
  both standalone and in calendar dialogs. No new delivery pipeline or settings.
- Defaults to the matching event template. Compatible, active school-owned generic
  booking templates are selectable; templates for unrelated triggers are excluded.
  Saved wording is read-only. Custom mode sends literal staff text inside existing
  branding/signoff only, without automatic greetings, headings, facts or links.
  The event subject is retained. Empty custom messages block notification submission.
  Older callers that omit the selector retain their existing message contract.
- Preview starts collapsed and has a compact recipient selector. Proposed booking
  changes are previewed without writing contacts, reservations, money or outbox rows.
  Preview and captured delivery use the same renderer. Stale responses are discarded;
  typing does not resize the preview. Calendar forms retain their actual action URL.
- Booking creation, payment requests and payment/refund receipts explicitly remain
  outside this composer batch. Automated triggers, enrollment/SBMC preferences and
  branding capability defaults are unchanged. No migration or activation required.
- Preceding full regression passed as recorded below; it does not certify this batch.
  Targeted verification passed: 521 application tests, 25 browser tests and 258
  JavaScript tests; JavaScript coverage gates and diff checks passed. Backend
  evidence is `test-results/staff-composer-20261130-targeted/verified/`; subsequent
  changes were limited to component CSS and browser screenshot/assertion code.
  Final UI/JavaScript rerun: `test-results/staff-composer-20261130-targeted/final-ui/`,
  exit 0 with unchanged fingerprint
  `f83f84c9ff4afda3c95651786c874343694eecd99d5c92ff8b99bc4b72553bff`.
- Visually reviewed Chromium viewport screenshots at desktop 1440x900, phone
  390x844 and tablet 768x1024/1024x768, plus calendar dialogs at phone/tablet widths.
  Checks exercise recipient/template changes, custom text, no scroll jumps,
  recurring scope, touch controls, accessibility and preview/delivery parity.
  Pixel assertions verify the branded header actually paints; viewport/frame
  captures avoid Chromium's blank sandbox-frame full-page screenshot artifact.
  Physical Android, virtual keyboard and actual inbox delivery remain separate
  acceptance checks. Only this result documentation changed after the final run.
- No full regression started for this iteration. Nothing pushed, deployed or
  activated; the normal local preview database and credentials were not changed.

### November 30: Regression Gap Hardening (Local, Unpushed)

- Checked the preceding `regression-20261130-email-triggers`: passed with unchanged
  source, 6,591 application tests, 30 migration tests and all required gates.
  No preceding regression failures required repair.
- Fixed the shared booking header's narrow-screen location-selector overlap by
  correcting CSS specificity and reserving space below the header. Selector
  remains usable at 44px height; navigation opens below it. No customer-specific
  selectors or settings changes. Also fixed notification save-status contrast
  found by the new accessibility check.
- Added required real-browser testing to CI and the local full runner, using the
  existing isolated pytest database. Added exact saved-outcome/client workflow,
  party financial-notice, customer-form-to-reminder, batch-boundary and reversal
  checks. Hardened legacy E2E environment validation and saved-record assertions.
- All thirteen audit areas and their remaining boundaries are tracked in
  [Regression Gap Coverage](test-gap-coverage.md). This is not a claim that every
  possible client journey or all application accessibility checks are complete.
- Final targeted verification: 108 Python checks, including 18 real-browser
  cases, and all 256 JavaScript checks passed. JavaScript coverage gates passed;
  source fingerprint remained unchanged. Logs and complete targeted coverage
  are under `test-results/test-gaps-20261130-targeted/`. New harness/report helper
  coverage is 100%; this is not a whole-application coverage claim.
  Final combined targeted rerun and the new full-run result are recorded under
  `test-results/test-gaps-20261130-targeted/` and
  `test-results/regression-20261130-test-gaps/` respectively.
- Inspected Chromium screenshots at 1440x900, 390x844, 768x1024 and 1024x768.
  Automated checks exercise touch navigation, saved location preference, all six
  settings page widths and no horizontal overflow. Evidence:
  `test-results/browser/location-header-*.png` and per-test traces.
- Whole-core coverage is now measured and published; the established per-module
  90% gate remains. Newly measured legacy core modules are reported honestly,
  not silently certified at 90%. Actual Android/keyboard/printing, real inboxes,
  hosted workers and provider payments still require separate acceptance.
- Full regression verified passed: 6,633 application tests, 30 migration tests,
  18 real-browser tests and 256 JavaScript tests; no failures. Migration drift,
  JavaScript coverage and established per-module 90% gates passed. Expanded
  core/scheduling/testing combined statement/branch coverage is 89.99%; newly
  measured legacy core modules are not subject to the established gate yet.
  Completed November 30 at 20:20:51 UTC in 25m30s, exit 0, unchanged fingerprint
  `6008b7f3dcecaddca2bae7d4506ded545834f832462c3960365415fe07b7c7f3`,
  base revision `269d1c1bd5e662957bee0a04a20bd04a3e90b4d4`. Evidence:
  `test-results/regression-20261130-test-gaps/status.json`. Only result
  documentation updated after the run. Nothing pushed, deployed, activated or
  changed in the normal preview database.

### November 30: Conditional Selections and Financial Emails (Local, Unpushed)

- Workshop appointment reminders reuse the existing 24-hour trigger and now add
  the design-selection request/link only while selections are incomplete and
  editable. Both transports recheck just before sending and retain the actual
  sent contents in Recent emails. Completed/prepared bookings omit this block;
  party guest-list deadline reminders remain separate. No new reminder toggle.
- Guest communication adds Payment confirmations and Refund confirmations using
  the existing shared switch rows, save behavior, access checks and audit trail.
  Both default off. Activation timestamps prevent historical backfill and stop
  old queued receipts after disable/re-enable. Existing SBMC/enrollment defaults,
  Stripe/subscription behavior and authored templates are unchanged.
- Financial notices reuse the payment ledger, existing refund request audits,
  maintenance command, booking templates, school branding, preview/test-email
  renderer and fenced outbox. Additional payments exclude the initial payment.
  Split refunds wait for terminal outcomes, send one notice per request, and
  report only verified returned money with explicit partial-failure wording.
  No new charge/refund transport or money mutation is introduced. New settings
  apply to booking events, not enrollment receipts or subscriptions.
- Migrations: core 0078 (template choices) and scheduling 0066 (two disabled
  preferences plus activation timestamps), applied to the existing local preview.
  Financial templates seed on explicit activation, never on GET; existing custom
  wording survives. Disabling either template prevents queued delivery too.
- Final targeted suite: 407 tests passed, exit 0 and unchanged source fingerprint;
  no migration drift. Evidence: `test-results/email-triggers-20261130-targeted/`.
  Includes successful/partial/pending split refunds, immutable totals, concurrent
  captures, retries/uncertainty, no backfill, school/environment gates, migration
  defaults, template preview/test delivery, shared settings and prior money flows.
- Manual Chrome: desktop 1837x996; phone 390x844; tablet 767x1024 and 1024x767
  (zoom rounding). New switches, persistence, dirty-state Save, template previews
  and local test capture verified. New switches restored off; original confirmation
  preferences retained. No real email, charge or refund sent. Screenshot:
  `test-results/email-triggers-20261130-targeted/settings-desktop.png`.
  Existing narrow-screen header location-selector/logo overlap was observed and
  remains a separate shared-header follow-up; new notification controls have no
  horizontal overflow and use approximately 48x44px switch targets. Physical
  Android, virtual keyboard, fresh SBMC browser and hosted inbox checks pending.
- Owner-requested full regression launched detached after final checks at
  `test-results/regression-20261130-email-triggers/`; results remain pending until
  explicitly checked. Nothing pushed, deployed or enabled in production.

### November 30: Short Cancellation Actions and Regression Fixes (Local, Unpushed)

- Waited for `regression-20261129-individual-cancellation` to finish before
  editing. Source fingerprint unchanged: 6,561 application tests passed, 3 skipped,
  one failed; all 29 migration tests and 254 JavaScript tests passed. Overall
  coverage 97.82%; every-module coverage gate passed. The run is failed, not a
  release pass.
- The failed school-journey test had two obsolete expectations: the shared school
  header includes one date, and reports use the accessible `dash-table-scroll`
  region instead of the retired school-only wrapper. Updated those assertions to
  verify the reused components; did not alter school navigation/report behavior.
- Final cancellation actions now read only "Cancel session" and "Cancel
  reservation" in standalone pages and calendar modals. Removed dynamic label
  spans, recipient-count button attributes and the JavaScript label switcher.
  Email preference/recipient count remain visible in the form; sending, collapsed
  previews, replacement messages and refund handling are unchanged.
- Targeted rerun: 393 Python and 5 JavaScript tests passed, exit 0, unchanged source.
  Evidence: `test-results/cancellation-labels-20261130-final/`. Earlier targeted
  run exposed the second obsolete assertion after the first was corrected.
- Manual Chrome checks: session modal with email on/off, individual standalone
  cancellation with email on/off; desktop, phone 390x844 and tablet 767x1024 /
  1024x767. Short labels remain stable and controls stay reachable. Screenshots:
  `test-results/cancellation-labels-20261130/`. No bookings canceled or emails sent.
  Physical Android/virtual keyboard remain pending.
- No new full regression started for this iterative change. A fresh exact-revision
  full pass is still required before release. No push or deployment.

### November 29: Individual Reservation Cancellation Emails (Local, Unpushed)

- Individual workshop and party cancellation now reuse the session cancellation
  controls, collapsed preview, optional replacement message, private internal note,
  shared renderer/outbox and existing cancellation/refund service. The calendar
  modal and standalone form share the implementation; standalone uses the existing
  white editor surface. Canceling one booking does not cancel its session or peers.
- Email remains explicitly opt-in. Signed reservation/payment revisions prevent
  stale submissions; repeated submissions retain the original notification choice
  and do not duplicate refunds or notices. Delivery rechecks recipient, scope,
  cancellation state and notification eligibility. Refund completion does not
  invalidate the already-requested notice. No new SBMC settings or activation.
- Added the generic `booking_canceled` event to the existing template defaults.
  Core migration 0077 changes choices only; applied locally. Existing template
  seeding remains explicit through branding activation, with the existing default
  renderer used when no stored cancellation template exists. No authored template
  was overwritten and no template/settings writes occur during preview.
- Targeted verification: 265 Python and 5 JavaScript tests passed, exit 0, unchanged
  tested source. Logs/revision/file fingerprints:
  `test-results/individual-cancellation-20261129-release/`. Covers workshop/party,
  preview/captured-body equality, actual worker dispatch through a fake transport,
  branding on/off, privacy, opt-out, invalid/stale input, refund completion/retries,
  shared email compatibility and existing session/payment protections. An unused
  import was removed afterward; full regression verifies that final cleanup.
- Manual Chrome: standalone plus dashboard modal; default collapsed preview,
  replacement/default text, correct greeting, toggle/final label, keep action and
  stable scroll/height while editing. Desktop, phone 390x844, tablet 767x1024 and
  1024x767 CSS pixels (zoom rounding); no form overflow and approximately 44px
  primary tap targets. Screenshots are in the evidence directory. Owner samples
  remain confirmed; no external emails or refund requests were sent. Physical
  Android/virtual keyboard and fresh SBMC browser checks remain pending.
- Previous full regression `regression-20261129-cancellation-confirm` was canceled
  at the owner's request before editing, not passed. Interrupted test fixtures
  were cleared by recreating only the existing disposable test database. A final
  targeted pass supersedes initial fixture/setup and template-count failures.
- Owner-authorized replacement full run:
  `test-results/regression-20261129-individual-cancellation/`. Completed with one
  stale shared-UI test failure; see November 30 fixes and verification above.
  No push/deployment or production activation.

### November 29: Direct Session Cancellation (Local, Unpushed)

- Removed the extra single-session review submission. Final destructive action
  reads "Cancel session" or "Cancel session and email N customers" according to
  the toggle. Booking/payment details and refund consequences are shown before
  submission. Preview remains optional and collapsed initially.
- Reused the same atomic cancellation service and signed revision checks under
  payment locks. Stale bookings/payment/capacity, permissions, pending payments,
  refund eligibility and idempotency remain enforced. Bulk schedule callers retain
  their existing explicit review protocol; edit-session behavior is unchanged.
- Targeted tests: 129 Python and 5 JavaScript passed. Evidence and fingerprints:
  `test-results/cancellation-one-step-20261129-final/`. An initial stale two-step
  markup assertion failed and was updated to inspect the final GET screen.
  A subsequent script cache-version change was manually verified in Chrome.
- Manual Chrome: email toggle changes final label; destructive action and keep
  action visible on desktop, phone 390x844, tablet 767x1024 and 1024x767.
  Did not cancel the owner's sample. Physical Android remains pending.
- Owner requested full regression after this change. Detached run evidence:
  `test-results/regression-20261129-cancellation-confirm/`. Canceled at the owner's
  request for individual cancellation work; superseded by the run above. No push/deploy.

### November 29: Cancellation Preview Polish (Local, Unpushed)

- Always show affected bookings; removed the disclosure and redundant internal
  note qualifier. Reduced the disabled email panel to a compact toggle row.
- Preview keeps its previous content while fetching, uses a stable 420px frame
  with internal scrolling, and invalidates stale requests immediately on new
  input. Internal notes no longer trigger email refreshes. Recipient selection
  is preview-only and no longer participates in cancellation review signatures.
- Corrected only the two local sample purchaser names to Alex Test and Morgan
  Test. Their previous shared "Cancellation Test" prefix caused the existing
  first-name renderer to greet both as "Cancellation". No shared naming rule,
  SBMC configuration or stored email template changed.
- 95 Python and 4 JavaScript tests passed; durable logs and source fingerprint:
  `test-results/cancellation-polish-20261129/`. Source unchanged during Python
  run. Added recipient greeting and no-stale-response regression assertions.
- Chrome manual: Alex/Morgan greetings, message replacement, expanded bookings,
  compact off state and no scroll/height change while updating the message.
  Desktop, 390x844, 767x1024 and 1024x767 CSS pixels checked; no form overflow.
  Physical Android and virtual keyboard remain pending. No cancellation or send.

### November 29: Session Cancellation Email Preview (Local, Unpushed)

- Owner approved replacement semantics: a nonblank customer message replaces
  the cancellation template body, retaining greeting, generated session facts,
  refund-request information, subject/heading and configured branding/sign-off.
  Blank messages keep the existing template. Staff text is escaped and is not
  interpreted as template tokens. Other event types still append their notes.
- Reused session notification content for both preview and outbox capture,
  the shared sandboxed preview component and branding renderer. Preview is
  collapsed initially, with a booking selector; internal notes are never emailed.
  The calendar modal and standalone route share the cancellation form.
- Retained explicit email opt-in, refund choices, signed review, authorization,
  stale-data protection and idempotency. No automatic refunds or email activation.
  Individual reservation cancellation remains a separate pending entry point.
- Targeted verification: 95 tests passed, exit 0, source unchanged. Evidence and
  revision/file fingerprints: `test-results/cancellation-preview-20261129/`.
  Covers preview/delivery equality, two-booking capture, escaping, unchanged
  authored templates, private notes, invalid recipients, existing refund/retry/
  concurrency protections and shared enrollment/booking email compatibility.
- Manual Chrome: standalone and calendar modal, collapsed initial state,
  custom message updates, recipient selection, email toggle and review step.
  Desktop plus 390x844, 767x1024 and 1024x767 CSS-pixel checks (browser zoom
  caused one-pixel rounding in the tablet overrides). No form overflow.
  Sample session 276 was not canceled and no customer email was sent.
  Physical Android, virtual keyboard and fresh SBMC browser checks remain pending;
  shared email compatibility tests passed and SBMC configuration was not changed.
  The existing small-screen global header overlap remains outside this form change.
- No full regression or deployment requested for this change. Earlier release
  CI success does not verify these newer edits.

### November 29: Teacher Inline Layout and Agenda (Local, Unpushed)

- Reused the existing teacher form and inline editor. Removed the standalone
  editor's nested white panel only when embedded; tightened spacing and sized
  the Actions column to its controls. Action buttons stay on one line inside
  the mobile table's horizontal scroll area.
- Removed repeated timezone identifiers from Coming up rows, retaining local
  timezone conversion. No school defaults or booking behavior changed.
- Targeted tests: 178 passed in 14.47s, exit 0, unchanged source fingerprint;
  evidence: `test-results/workshop-adjustments-1796012524/`.
- Browser add/edit/cancel, required-field validation and layout checks passed at
  1440x1000, 390x844, 768x1024 and 1024x768. No document overflow or JavaScript
  errors. Responsive emulation only; physical Android remains unverified.
- Recorded the owner's targeted-tests-only default in AGENTS.md. No full
  regression, push or deployment performed.

### November 29: Brigitte Staff Scheduling (Local, Unpushed)

- Enabled staff lessons, recurring lessons, teacher availability and student/
  contact management through scoped configuration. Public self-booking remains
  off; no new payment or lesson-email behavior. SBMC/Plushie defaults unchanged.
- Scheduling and enrollment reuse one admin header. Lesson forms reuse existing
  creation/change services and the shared controls; sole choices default safely.
  Fixed Programs fallback when a configured scheduling profile is disabled.
- Renamed 11 identified local manual-QA records to realistic sample names. Seed
  configuration already uses clean names; production provisioning has no sample
  customers. Existing records and other schools were preserved.
- Targeted checks: 450 passed in 64.42s, exit 0, stable source fingerprint at
  `test-results/workshop-adjustments-1796011266/`. Subsequent spacing/cache/header
  preservation changes passed the same 450 tests in 65.15s at
  `test-results/workshop-adjustments-1796011704/`. The final teacher-table wrapping
  correction passed 167 focused tests in 22.45s, exit 0, unchanged source at
  `test-results/workshop-adjustments-1796011796/`.
- Browser create contact/student/lesson, reschedule and cancel passed. Schedule,
  calendar, teacher, student and lesson screens checked in Chrome at 1440x1000,
  390x844, 768x1024 and 1024x768; no document overflow or JavaScript errors.
  Physical Android and hosted checks remain pending. No push or full regression.

### November 29: Shared Admin Layout Audit (Local, Unpushed)

- Fixed Reports table overflow on phones using the existing scroll wrapper;
  submission and lead contact fields now stack on phones. Added consistent back
  links to new lead/submission and edit submission forms. Primary shared actions
  retain 44px minimum tap targets at tablet/phone widths.
- Fixed the legacy email-template editor and link popover overflowing on phones.
  These are shared layout corrections, not Brigitte-only branches. Enrollment
  workflows, school capabilities and outgoing email behavior remain unchanged.
- Reviewed Dashboard, Leads/list/detail, Submissions/list/detail, Reports,
  General/Email/Team/Billing/Forms settings and related create/edit forms in
  Chrome. Responsive checks covered 1440x900, 390x844, 768x1024 and 1024x768;
  checked search, back navigation and link popover interactions. This is desktop
  emulation, not physical Android or virtual-keyboard verification.
- Targeted admin, reports, settings, lead and email tests: 129 passed, exit 0,
  in 17.94s. Evidence/revision/fingerprint:
  `test-results/workshop-adjustments-1796009129/`. An initial new Reports test
  failed because its fixture had no linked program; corrected the fixture and
  reran all selected tests successfully. No full regression or deployment.

### November 29: Leads Action Column (Local, Unpushed)

- Shared Leads table action column fits its content; converted-lead actions
  stack instead of widening every row. No workflow or data changes.
- Targeted admin/layout tests: 79 passed, exit 0. Evidence and source fingerprint:
  `test-results/workshop-adjustments-1796008396/`.
- Chrome responsive layout checks: 1440x900, 390x844, 768x1024 and 1024x768;
  no page overflow, existing internal mobile table scrolling retained.
  Physical-device checks not performed. Full release regression pending.

### November 29: Brigitte Standard Admin Alignment (Local, Unpushed)

- Brigitte uses SBMC's standard enrollment admin, with scheduling disabled and
  default enrollment capabilities restored. Public forms are unchanged. Local
  records/passwords retained; other school records/settings were not changed.
- Generic seed supports `demo_seed.include_scheduling: false` and reuses
  provisioning feature flags rather than imposing disabled capabilities.
- Shared dashboard grid children now allow internal table scrolling on phones;
  desktop SBMC dashboard/detail manually compared without layout changes.
- Targeted checks: **58 passed in 7.73s**, exit 0, stable fingerprint
  `3212348f8ecaa59e8916cd5e3c2a8e1cd0247b01a54ea4049c53eaeccdce0b78`,
  base `269d1c1bd5e662957bee0a04a20bd04a3e90b4d4` plus working tree.
  Evidence: `test-results/workshop-adjustments-1796007781/`.
- Chrome UI review: desktop 1440x900 across admin pages/settings; phone 390x844
  dashboard, submission detail and Forms settings; submission detail at tablet
  768x1024 and 1024x768. Physical-device/keyboard checks remain pending.
- Earlier full regression does not cover this follow-up. No new full run,
  push or deployment. Hosted Brigitte provisioning/verification still required.

### November 29: Approved Main Release Batch

- Owner approved pushing the accumulated settings, scheduling, notification and
  Learn French with Brigitte demo changes to main. This authorizes demo CI and
  automatic deployment only; production remains unapproved and untouched.
- Pre-push comparison found the final French-demo inquiry-link cleanup and its
  test changed after the passing settings-fixed regression. A new exact-batch
  full run completed: `test-results/regression-20261129-main-release/`.
- Release verification **passed** November 29 at 6:42 PM PST: 6,525 application
  tests, 29 migration tests and 249 JavaScript tests passed, with three Python
  tests skipped and zero failures. Combined Python coverage was 97.83%; all
  coverage gates and migration-drift checks passed. Exit 0, unchanged source
  fingerprint `7a8e387587eba6dadd20c508f7dbfc4f26fa020302466f1bed4b74f29a4cfedb`
  on base revision `a2e55069394254a2681644663cad79bde716593f` plus this release's
  working tree. Rechecked that fingerprint before updating result documentation.
- This entry accompanies the approved release commit. GitHub CI, automatic demo
  deployment and hosted verification remain pending; no production promotion.
  Only release/handoff documentation changed after the final passing run.
- Keep the unrelated dirty nested `.claude/worktrees/agent-abf3c7a32bb0dfb62`
  worktree out of the release. No credentials, local test artifacts or database
  copies are to be published.
- French-demo code deployment does not provision its hosted school or sample
  records. Hosted setup and inbox checks remain separate, as documented in
  `docs/learn-french-with-brigitte-demo.md`.

### November 29: Full-Regression Corrections (Local)

- The settings-batch run completed on unchanged source: application 6,517 passed,
  seven failed and three skipped; all 29 migration and 249 JavaScript tests passed.
  Combined Python coverage was 97.83%; aggregate and per-module gates passed.
  Evidence: `test-results/regression-20261129-settings-batch/`.
- Four failures exposed an over-broad removal: the existing Workshops/Parties
  customer entry page is separate from unsupported Other integrations. Restored
  its original routes, view, template and styles without changing its configured
  destination or adding customer-specific behavior. Unsupported provider adapters
  and their admin editing/projection routes remain retired. Added a test from the
  staff Customer demo link through both supported booking entries.
- Restored the Payment request browser title while retaining the shared saved
  email preview. Updated two obsolete layout assertions to verify the named Team
  section and workspace-wide Square mapping scope, not removed cosmetic markup.
- Final correction checks: **246 Python + 42 JavaScript passed**, plus system,
  migration-drift and whitespace checks. Evidence:
  `test-results/regression-corrections-20261129-final/`; source unchanged,
  fingerprint `69e12bbc5cd8def460441db28955ef56c1535e8c56a1c274fa25bf54f3823def`.
  The preceding broader run passed all seven original failures (1,282 passed),
  but a new test needed its relative redirect followed explicitly over HTTPS;
  corrected the test without changing the hosted-demo security guard.
- Manual isolated-browser checks on the existing local preview: customer entry,
  workshop booking and party booking links work. Checked 1440x900, 768x1024,
  1024x768 and 390x844 CSS viewports with loaded images, no document overflow
  and 44px entry links. Evidence:
  `test-results/regression-corrections-20261129-ui/`. Physical Android and virtual
  keyboard checks remain pending. No bookings, emails or payments submitted.
- Fresh full-suite verification: `test-results/regression-20261129-settings-fixed/`.
  **Passed** at November 29, 6:01 PM PST: 6,525 application tests, 29 migration
  tests and 249 JavaScript tests passed; three Python tests skipped, zero failures.
  Combined Python coverage 97.83%; aggregate, per-module and JavaScript coverage
  gates and migration-drift check passed. Exit code 0, source unchanged throughout:
  revision `a2e55069394254a2681644663cad79bde716593f`, fingerprint
  `8f3374f0f2e90cd16ba98432a47b3498066eaf56e125859ae237b43242225ca8`.
  Current working-tree fingerprint matched before recording this result; only
  this documentation changed afterward. No push or deployment; SBMC settings,
  payment processing and email delivery logic unchanged by these corrections.

### November 29: Full Settings-Batch Regression Requested

- Owner requested the full regression after the settings alignment batch.
- Run directory: `test-results/regression-20261129-settings-batch/`. Its
  `status.json` is authoritative for startup, PID, current step, completion,
  exit codes, revision and before/after working-tree fingerprints.
- Reuses the existing full-suite runner and local test database, sequentially:
  migration drift, application tests, migration tests, all JavaScript tests,
  combined Python coverage and per-module gates. Coverage thresholds match CI.
- Bounded idle-sleep prevention follows the detached runner (maximum two hours).
  No overlapping database test run or source edits while this run is active.
- Completed with seven application failures; fixes and new run recorded above.
  The preceding November 29 full run was canceled, not passed.
  No push, demo deployment or production promotion authorized by this request.

### November 29: Settings Alignment and Integration Retirement (Local)

- Locations, Team Access and Integrations now use the common Settings shell,
  spacing, fields, full-width groups and tables. Locations show their scoped rooms
  and offer Add room with the location preselected without changing the global
  location filter. Counts use prefetched rooms, not per-row queries.
- The existing shared team panel now supports compact booking rows with member
  dialogs. Both booking and enrollment reuse the same extracted form partials,
  validation, services and permissions. SBMC keeps its existing inline controls;
  booking roles require explicit Save. No new invitation or permission workflow.
- Email templates can hide/show the existing preview without losing unsaved
  edits. No changes to rendering, test delivery or event delivery in this batch.
- Removed unsupported Other integrations UI, routes, forms, provider registry
  and mapping payload builder. The separate customer booking-entry page was
  restored during the full-regression corrections above. Retained historical
  IntegrationConnection records/table/migrations and the credential vault used
  by Square. No destructive migration or external connection changes.
- Square accounts, mappings and terminals retain existing POST actions, revisions,
  CSRF, permissions and services. Mockup-only business-verification warnings were
  not added: "Verification due" describes connection-check freshness, not proven
  Square business verification. No invented locations, device states or data.
- Initial targeted run: 1,151 Python passed, six presentation assertions failed
  (five Square status badges and the active-provider label). Restored those
  semantics, then reran all targets. Final result: **1,157 Python + 42 JavaScript
  passed**, plus system, migration-drift and whitespace checks. Logs, exit status,
  revision and manifests: `test-results/settings-review-20261129-final/`.
  Source unchanged throughout; fingerprint
  `5503dc2020073fcb94a55a8a18d3c0e00bbc850b09e039fc352fe19b462c7375`.
  Initial logs: `test-results/settings-review-20261129-first/`. Only this result
  documentation was changed after the passing run.
- Manual local Chrome plus isolated in-app browser: all six Settings pages checked
  at exact 1440x900, 768x1024, 1024x768 and 390x844 CSS viewports. Equal content
  widths, no document overflow, 44px principal controls; phone tables scroll in
  their own region. Checked preview draft preservation, phone hide/show, team
  dialog open/close/focus return, location-picker Escape, Add member dialog and
  location-prefilled Add room. Fixed phone Capacity heading wrapping during review.
  SBMC Email/SMTP reveal and Team retained their existing presentation. Screenshots
  and measurements: `test-results/settings-review-20261129-ui/`.
- No settings/accounts/permissions saved or external emails/payments performed.
  Square connection actions are unavailable in this local configuration; their
  service/view paths are covered by targeted tests, not a live-provider UI claim.
  Physical Android, virtual keyboard and live Square checks remain pending.
- Remaining optional consistency work: Branding form/preview spacing and the
  location/room edit-form action layout. Delivery intentionally reuses SBMC's
  selector. No full-regression pass, push or deployment claimed; preceding full
  regression was canceled and this batch still needs a release run.

#### Jasmine: Current Pending Work

This supersedes older pending-item lists below. Implemented locally: multi-weekday
sessions with weekday times, calendar reservation rescheduling, optional update
notifications, workshop price adjustments, shared email settings/branding
capability/test previews, individual reservation cancellation emails with optional
replacement message and collapsed preview, and fixed 24-hour workshop/party reminders with queue
suppression when templates are disabled. These are not production activation claims.

The three remaining email items are now implemented locally (November 30):
conditional workshop selection content within the 24-hour reminder, opt-in
additional-payment confirmations, and opt-in completed/grouped-refund notices.
No separate incomplete-selection email is sent. Hosted acceptance and deliberate
activation are still required; these are not production-complete claims.

Go-live dependencies: Wix upcoming-booking export/import; labeled variant photos;
business-approved location tax rates; sender/domain authentication; live Square
account/location/terminal checks and authorized charge/refund reconciliation;
physical-tablet/Studio Prep acceptance; exact-revision full regression, demo review,
backup/rollback and maintenance-worker checks; explicit production approval.

### November 29: Brigitte Public Navigation Cleanup (Local)

- Form copy uses neutral registration/inquiry wording instead of owner-name
  instructions. This is drafted demo copy, not quoted website text.
- Removed the raw embedded inquiry link from the demo overview; the normal
  inquiry form and website-integration previews remain available.
- Disabled the redundant public school hub and form navigation using the scoped
  `public_page_enabled` setting; existing school defaults remain enabled.
- Kept registration/inquiry routes, made integration option cards more visible,
  and shortened the bottom inquiry section. No schema or customer data changes.
- Targeted navigation/configuration/form checks passed (132 tests). Local Chrome
  reviewed at 1440x900 and 390x844: tinted options, concise inquiry section,
  registration without the redundant links, and no horizontal overflow.
  Final rerun after the stylesheet cache-version bump: 132 passed in 13.49s,
  `test-results/workshop-adjustments-1795994861/`, unchanged source fingerprint
  `7f5e4ab6a8ebee5372f3aecadc0a2299b676990e9e84f25d005b302e7c16792c`.
  Whitespace checks passed; only documentation updated afterward. No full-suite
  pass is claimed. Not pushed and not approved for production.

### November 29: Communication Cleanup and Billing Alignment (Local)

- Recent-email previews now fit saved content and reflow with viewport width;
  the shared iframe retains its empty sandbox. An inert, allowlisted measurement
  copy is removed immediately after sizing. Removed delivery diagnostics and
  queue/suppress forms from the read-only history presentation. Existing protected
  standalone operations and confirmation/CSRF checks remain for other callers.
- Removed the inactive-delivery banner and successful batch-count text. Actual
  message status, load errors and retry remain visible. Guide picker says Replace;
  existing file selection/explicit submit, 20-row pagination and filters unchanged.
- Booking Billing now inherits the shared Settings heading/navigation/content
  shell while reusing the original billing templates and services. Removed its
  redundant Back to settings and second page heading. Enrollment/SBMC retains its
  existing billing shell; prices, permissions, trial state, portal/checkout URLs,
  payment warnings and Stripe behavior are unchanged. No database migration.
- Verified consistent 1200px desktop content width across Guest communication,
  Email settings, Location & rooms, Team Access, Integrations and Billing. Next UI
  alignment candidates: Integrations first, then Location & rooms. Team already
  reuses enrollment controls and needs a joint dense-control/touch-sizing review.
- Final targeted checks: **760 Python + 19 JavaScript passed**, plus system check,
  migration drift and whitespace checks. Logs/status/revision/fingerprint:
  `test-results/settings-cleanup-20261129-final/`, source unchanged during run,
  fingerprint `9024299b0a2b9ebed559170a1458474453573fda73c6bb67e740f4803768a43c`.
  First run had one stale layout test expecting the old detail URL; updated it to
  assert the read-only URL and absence of delivery controls, then reran all targets.
  Includes billing roles, checkout/portal guards, trial migrations, payment retries,
  email isolation, preview sanitization, history filters/paging and shared settings.
- Manual local Chrome: desktop 1470px, 768x1024 portrait, 1024x768 landscape and
  390x844 phone. Verified saved preview/metadata, Enter/Space expansion, filters,
  20-to-40 loading without count text, 44px filter targets, reflow and no horizontal
  overflow. Short-email frame measured 286px desktop and 310px phone, matching body
  height plus 2px rather than the old fixed 480px. Billing checked at all four sizes.
  SBMC checked separately in the in-app browser: existing email-delivery selector,
  SMTP reveal, Billing tab and billing page retained; no booking CSS on that page.
  Screenshots: `test-results/settings-cleanup-20261129-ui/`.
- No settings saved, customer email changed, external delivery or payment action
  performed. Physical Android/virtual keyboard and manual guide upload remain
  unverified. The preceding full regression remains canceled, not passing evidence.
  No new full suite, push, demo update or production deployment. Only documentation
  was updated after the final targeted run.

### November 29: Guest Communication Layout and Email Batches (Local)

- Supersedes the preceding history layout: recent email summaries are visible;
  each saved message remains collapsed until opened inline. Uses shared settings
  switches, typography, native disclosures, protected message actions and the
  sandboxed snapshot preview. Desktop details place metadata beside the email;
  phone/tablet portrait layouts stack it. No delivery-reason panel or new resend
  workflow was added. SBMC/enrollment preferences and outgoing messages unchanged.
- Appointment reminders are now fixed at 24 hours for both workshops and parties.
  The timing input and configurable model field are removed by scheduling migration
  `0065_remove_appointment_reminder_hours`; existing opt-in flags are preserved.
  Applied only to the existing local preview database. Old timing POST values are
  ignored, and pending reminders still recheck timing/template state before delivery.
- Notification rows include concise trigger descriptions, an explicit template
  review link and a save button enabled only for changed values. Design guide shows
  the current filename/date, View/Replace controls and existing upload history.
  File replacement still requires selection followed by explicit submission.
- History filters All/Sent/Not sent/Failed use the same school/environment/role
  checks as settings. Failed includes unknown outcomes; simulated mail is never
  labeled sent. Stable ID cursors fetch 20 rows plus one lookahead without body
  snapshots or per-row queries. Load more appends rows and disappears at the end;
  failed requests preserve the current list and retry link. No-JS links still work.
- Final targeted result: **298 Python + 17 JavaScript passed**, system check,
  migration drift and whitespace checks passed. Unchanged-source evidence, logs,
  revision and fingerprint: `test-results/communication-layout-20261129-final/`.
  Covers timing boundaries, migration/opt-in preservation, disabled templates,
  pagination during new arrivals, filters, permissions, query count, guide validation,
  preview snapshots, shared enrollment settings and guarded message actions.
  Initial run had one obsolete layout assertion expecting the removed hours field;
  the test now explicitly enables guide storage when asserting shared field reuse.
- Manual Chrome CSS viewports: desktop 1960px and 1471x900, tablet 768x1024 and
  1024x768, phone 391x844 (accounting for the browser's existing zoom). Verified
  20 -> 40 -> 52 unique messages, final Load more removal, all filters, keyboard
  disclosure activation, saved preview/metadata, template review link and 44px
  targets with no horizontal overflow. Workshop notifications were toggled off,
  saved, and restored on locally; party on/reminder off preferences preserved.
  No external mail or customer message modifications. Screenshots:
  `test-results/communication-layout-20261129-ui/`; `desktop-final.png` is the
  normal-viewport capture (clipped emulation captures can contain browser artifacts).
- Browser file picker opens, but selecting a test file was blocked by Chrome
  extension file-URL permission. Manual upload/replacement and physical Android
  remain unverified; backend upload/validation/version tests pass. No extra browser
  permissions granted. No new full suite, push, demo change or production deployment.

### November 29: Inline Recent Email History (Local)

- Recent emails starts collapsed. Each message expands in place to show the saved
  email preview and existing delivery history/actions. Reuses the protected message
  detail endpoint, confirmation/CSRF handling, status labels and sandboxed preview;
  no duplicate rendering or delivery service. Existing detail URLs remain for other
  callers/bookmarks and the no-JavaScript fallback.
- Disclosure comparison: inspected enrollment deactivated templates/full-application
  details, booking audit/message disclosures, upload history and delivery details.
  Reused the existing `email-default` native details/summary pattern and settings
  typography; no global restyling or SBMC behavior changes. Removed redundant inline
  preview headings and kept 44px minimum targets with wrapping metadata on phones.
- Email bodies/attempts are loaded only when a message is expanded. The initial
  latest-20 list defers body/layout/document fields; a query-count test confirms
  list growth does not add per-row queries. Failed loads have a read-only retry;
  uncertain action responses block resubmission until current status is reloaded.
- Final checks: 293 Python tests, 13 JavaScript tests, Django system and whitespace
  checks passed against unchanged source. Logs, revision and tree fingerprint:
  `test-results/inline-email-history-20261129-final/`. Existing preview/snapshot,
  permissions, cross-school, CSRF and shared enrollment settings tests included.
- Manual local Chrome: desktop 1470px wide, 768x1024, 1024x768 and 390x844; native
  pointer/Space/Enter collapse, upload-history comparison, lazy previews, multiple
  open messages with unique confirmation IDs, delivery expansion and no overflow.
  Used one disposable local draft to verify required confirmation and inline
  suppression/status refresh; zero delivery attempts, draft removed afterward.
  Existing customer messages were not changed. Evidence:
  `test-results/inline-email-history-20261129-ui/`. Physical Android remains
  unverified. No full regression, push or deployment in this change.

### November 29: Brigitte Form Provisioning and Email Activation (Local)

- Generic `provision_configured_school` supports clean demo/production form setup
  after schema migrations. Transactional dry-run, deployment/account isolation,
  strong hosted initial passwords, explicit production plan, preserved existing
  records, and no synthetic customers or scheduling fixtures. No hosted setup run.
- Inquiry and registration confirmations enabled in Brigitte YAML; explicit
  local email activation and staff recipients set. Existing Pontora delivery is
  reused. Inquiry sending now honors the same email capability as registration;
  enabled SBMC defaults are unchanged. Local backend captures mail only.
- 61 targeted tests passed in 10.23s with stable source fingerprint:
  `test-results/workshop-adjustments-1795989898/`. Chrome desktop submitted both
  forms successfully and exercised registration validation. No external email.
- Playbook/handoff now document separate schema migration, provisioning and
  hosted inbox checks. Desktop/mobile required for all demos; tablet additionally
  for known tablet workflows such as Plushie. Private self-booking excluded.
- Pending: owner review, staff mobile checks, final release full suite, approved
  push, hosted provisioning and inbox verification. Nothing pushed or deployed.

### November 29: Reminder Template Disable Guard (Local)

- Party/workshop appointment reminders now recheck their school-scoped template's
  active state before local or external delivery. Disabled templates suppress
  queued/retry messages, block new capture/draft activation and reject manual
  requeue. Already handed-off/in-flight emails cannot be recalled. Existing
  missing-template default seeding and custom wording preservation are unchanged.
- Reused the template editor's Active checkbox for the two appointment reminders
  instead of forcing them active on save. Guest communication links directly to
  the first existing reminder in the same template workspace; both remain in its
  list when disabled. No new page, preference, migration or SBMC enrollment change.
- Targeted checks: 290 Python and 6 JavaScript tests passed; Django system and
  whitespace checks passed. Revision and stable working-tree fingerprint/logs:
  `test-results/reminder-template-gating-20261129-final/`. Fixed the existing
  reminder worker test's import-order-dependent mock; initial new-test failures
  were overlapping booking fixtures and an incorrect local-simulator assertion.
- Manual local Chrome at 1470x797, 768x1024, 1024x768 and 390x844: review navigation,
  both reminder editors, pointer/keyboard Active control, preview after toggling,
  44px targets and no horizontal overflow. Unsaved edits were discarded; no live
  email or saved preference changed. Screenshots:
  `test-results/reminder-template-gating-20261129-ui/`. Physical Android checks
  remain pending. No full regression, push or deployment in this change.

### November 29: Brigitte Customer Demo Responsive QA (Local)

- Checked all customer integration previews and standalone/embedded inquiry and
  registration flows in Chrome at 390x844, 768x1024 and 1024x768, including
  validation and synthetic successful submissions. Fixed small form controls,
  duplicate select arrows, lost embed mode on POST, and disabled-portal links.
- 79 targeted Python tests passed with a stable source fingerprint in
  `test-results/workshop-adjustments-1795988691/`; three JavaScript tests passed.
  Evidence and scope are in `docs/learn-french-with-brigitte-demo.md`.
- Local only. Staff-portal mobile checks and physical-device/keyboard verification
  remain separate; the earlier canceled full regression is not a release pass.

### November 29: Settings Alignment Follow-Up (Local)

- Corrected excess email-workspace inset/section spacing. Subnavigation now sits
  outside the white content band. The existing shared delivery form groups its
  service selector/save action in the workspace, and TLS/connection testing stay
  together. Legacy SBMC delivery layout is unchanged: compared 15px heading,
  24px padding, 16px selector margins and 262.5px section height before/after.
- Reminder hours now belong to the reminder switch row; shared compact rows,
  action/status footer and file/action layout replace the separate lines.
  Guide updated date stays beside the heading, file selection beside its action.
  No model, preference, permission or sending behavior changed.
- Targeted checks passed: 203 Python tests, 6 JavaScript tests, Django system and
  whitespace checks. Evidence: `test-results/settings-alignment-20261129-final/`.
  Application/test source stayed unchanged during the run; concurrent edits
  affected only this tracker and the Brigitte handoff document. Includes grouped
  control/error rendering, existing
  notification persistence, delivery validation, preview and isolation tests.
  Initial new layout tests assumed upload storage was enabled; corrected the
  tests to explicitly cover both enabled and disabled upload configurations.
- Manual local Chrome: desktop, 768x1024 and 1024x768 keep reminder timing inline;
  390x844 intentionally wraps related controls without overflow. Keyboard toggle,
  invalid zero hours, preserved disabled value and guide/delivery layout checked.
  No saved preferences changed, SMTP request or external email sent. Screenshots:
  `test-results/settings-alignment-20261129-ui/`. Physical Android/virtual keyboard
  checks and the release-batch full suite remain pending; nothing pushed.

### November 29: Shared Settings Layout (Local, Targeted Checks Passed)

- Reuse audit: compared SBMC/enrollment settings, capability-enabled enrollment
  email settings, booking email settings and guest communication. Added one
  inherited settings shell and common stylesheet based on existing dashboard
  tokens, plus shared bound-field and switch partials. Existing POST actions,
  forms, validation, permissions, feature availability and sending services stay
  unchanged; no school-specific logic, new preference or migration in this step.
- First batch covers enrollment settings and email workspace, booking email
  settings/editor, guest communication and message details. Teacher tabs load
  the shared styles too. Other booking settings bodies remain incremental work;
  the implementation contract is in `docs/shared-settings-ui.md`.
- Expanded targeted run: 623 Python and 6 JavaScript tests passed, including
  teacher/navigation callers. Django and whitespace checks passed; the existing
  duplicate Jazzmin tag warning remains. Evidence is recorded in
  `test-results/shared-settings-20261129-final/`. Unrelated Brigitte files changed
  during that run, so it is not an exact-tree release pass. Follow-up stability
  verification in `test-results/shared-settings-20261129-stable/` also passed
  623 Python and 6 JavaScript tests. Per-file fingerprints show that only
  `core/tests/test_configured_school_demo.py` changed during the repeat; the
  affected settings implementation and tests stayed unchanged. This is targeted
  verification, not a full-suite or frozen-tree release pass.
- Manual local checks: desktop 1440x900, phone 390x844, tablet 768x1024 and
  1024x768. SBMC General/Email/Team/Billing/Forms, delivery selector and unsaved
  SMTP fields; booking reminders/invalid hours, message history/details, branding
  color previews, all three links in rich-text/branded previews, Insert field and
  locally captured Send test. No SBMC settings saved or external mail sent.
  Branding preference restored off, reminders restored off/24 hours. Evidence:
  `test-results/shared-settings-20261129-ui/`.
- Physical Android, virtual keyboard and printing remain unverified. The opt-in
  enrollment email shell is covered by automated tests; manual access to that
  capability-enabled enrollment workspace was unavailable in the preview data.
  Full regression remains pending for the final batch. Nothing pushed/deployed.

### November 29: Brigitte Local Demo Awaiting Owner Review

- Navigation follow-up: real-site Home link, bottom inquiry/embedded-inquiry
  actions and removal of the redundant standalone link. Shared configured demo
  UI with school content in YAML; demo playbook updated. 37 Python and three JS
  checks passed; evidence `test-results/workshop-adjustments-1795987479/` has an
  unchanged run fingerprint. Chrome desktop links/layout verified. New section's
  phone/tablet check remains pending because the browser viewport override did
  not apply; earlier responsive checks do not cover this follow-up. Local only.

- Latest visual correction: official site hero photograph, lighter homepage
  heading, normal form typography, red actions and navy links. Scoped school
  branding plus optional configured-demo hero; no enrollment/booking service
  changes. 37 targeted Python and three JavaScript tests passed. Python evidence:
  `test-results/workshop-adjustments-1795986700/` (unchanged fingerprint).
  Chrome desktop, phone, tablet portrait/landscape checked; physical Android
  remains pending. Earlier yellow-button styling is superseded. Local only.

- Presentation follow-up: compact four-preview overview, configured course
  imagery, responsive embedded forms and popup, and same-origin local form URLs.
  Registration submission and confirmation resize verified in Chrome. 36 targeted
  Python tests passed with unchanged fingerprint in
  `test-results/workshop-adjustments-1795983422/`; three resize/popup JavaScript
  checks passed. Desktop, tablet portrait/landscape and phone emulation checked;
  physical Android remains pending. Final school-only button contrast CSS checked
  separately. No deployment or full-regression claim for this follow-up.

- Local only: Learn French with Brigitte inquiry, registration, existing admin
  workflows, sample programs/records and staff scheduling. No push or hosted seed.
- Shared configuration-driven integration previews and guarded local seed;
  handoff in `docs/learn-french-with-brigitte-demo.md`.
- Explicit `scheduling.workflows.lesson_self_booking: false` hides and blocks
  customer private-lesson booking for this school. Existing configurations retain
  their defaults, including SBMC and Plushie. Payments and delivery remain off.
- 240 targeted tests passed: `test-results/workshop-adjustments-1795979054/`.
  Manual Chrome checks covered public submission, admin workflow, scheduling,
  availability editing and integration dialog; desktop, tablet portrait/landscape
  emulation and phone layouts. Physical Android remains unverified.
- School-only inquiry-button contrast CSS was adjusted and browser-verified after
  that run. No full-suite pass is claimed for this new local work. Publishing
  requires owner approval, final release checks and a hosted demo seed procedure.

### November 29: Full Regression Requested

- Full-suite run for the current local release batch, including configurable
  appointment reminders. Canceled at the owner's request before the November 29
  guest communication cleanup; this incomplete run is not release evidence. Evidence is saved under
  `test-results/regression-20261129/` with stage logs, exit status, revision and
  before/after source fingerprints. Uses the existing test database sequentially
  and bounded idle-sleep prevention. No push or production deployment authorized.
- Next unfinished trigger: workshop incomplete-design reminders (party
  guest-selection reminders already exist). Additional-payment and completed-refund
  notices follow. Individual cancellation-email UX remains explicitly deferred.

### November 29: Guest Communication Cleanup (Local, Targeted Checks Passed)

- Reuse record: compared enrollment/SBMC `school_admin/settings.html`, the shared
  email workspace/delivery form and booking guest communication. Reused existing
  dashboard type/spacing, email-settings sections, switches, form fields, status
  styles and sandboxed email preview. Booking-only notification triggers and design
  guides stay on their existing route; no duplicate enrollment settings or new
  preferences, permissions, transport or delivery behavior.
- Notification timing is disabled while reminders are off and preserves its saved
  value. Guide versions and technical message delivery details use disclosures.
  Recent emails retain scoped history; message previews render the saved branding
  snapshot (not current settings) through the same renderer as delivery. Legacy
  plain and rich-text messages remain readable; private-link restrictions remain.
- Targeted checks passed: 228 Python cases across message views/outbox, guides,
  appointment reminders, party notifications, booking templates, visit privacy
  and the shared email workspace; 6 JavaScript cases; Django system check and
  whitespace check. Final run evidence is in
  `test-results/guest-communication-20261129-final-review/`, with unchanged source
  fingerprint during the run. Earlier interrupted-database and test-harness
  failures were fixed; earlier runs are not final verification evidence.
  Django check exits successfully with the pre-existing duplicate `jazzmin`
  template-tag warning (`templates.W003`); it is not a warning-free check.
- Manual Chrome checks at 1440x900, 390x844, 768x1024 and 1024x768 CSS pixels:
  save 36 hours, invalid/required hours, disable while preserving timing,
  keyboard switches, guide-history disclosure, stacked phone email history,
  branded/rich-text/legacy previews, all three action styles, review-before-suppress
  and status updates. Preview formatting initially exposed an inline-style CSP
  restriction; the exception is scoped to email-detail pages, with the existing
  empty iframe sandbox and script restrictions retained and tested.
- SBMC reviewed locally in the in-app browser at desktop, phone and both tablet
  sizes: General, Email, Team and Forms, the shared delivery selector and SMTP
  fields, legacy template editor and token insertion. No SBMC settings/template
  were saved or branding enabled. Only the authorized local `sbmc-smoke` password
  was reset. Hosted credentials and environments were not touched.
- Local reminder settings restored (off, 24 hours; confirmation switches retained).
  Both disposable UI-review messages removed; no external mail sent. Screenshots
  and manual scope are in `test-results/guest-communication-20261129-ui/`.
  Physical Android Chrome, virtual-keyboard and device printing checks remain
  pending. Full regression must be rerun for the final batch. Nothing pushed.

### November 28: Configurable Appointment Reminders (Local, Not Released)

- Settings > Guest communication now has an opt-in appointment-reminder control
  and Hours before (1-168, default 24). One school-scoped setting covers workshops
  and parties; 36 hours requires no template/code change. Existing schools,
  including SBMC, remain off. Confirmation settings are independent.
- Reused the existing booking templates, renderer, school mail connection, outbox,
  claim/retry handling and scheduled `process_party_notifications` maintenance.
  Enabling reminders seeds editable Party appointment reminder and Workshop
  appointment reminder templates without overwriting custom wording. They include
  booking details and the actual remaining balance; branding is the existing preference.
- Only confirmed future bookings qualify. Bookings created inside the reminder
  window receive their confirmation only. The next maintenance pass captures due
  reminders; this is not an exact-to-the-second timer. Canceled/rescheduled/stale
  notices are revalidated before delivery. Accepted or uncertain sends are not
  repeated for the same reservation/start time; a new start time can get a new
  reminder. Existing demo creation-cutoff and environment delivery gates apply.
- Targeted tests: 156 passed, including 37 new reminder cases covering timing,
  settings/permissions, migration defaults, money, retries, concurrency, isolation,
  and branded/unbranded rendering. New reminder module: 100% line and branch
  coverage. Evidence: `test-results/workshop-adjustments-1795936967/status.json`
  and `test-results/appointment-reminder-coverage.json`; source fingerprint stayed
  `e7e80dbe7b2abeee800d933aaf7054c7323e54763b2193118501ccbd45e4365c`.
  Migration drift and whitespace checks passed.
- Chromium checks: settings enable/save/reload/disable, 24/36-hour persistence,
  template selection/preview, and locally captured Send test. Layout checked at
  1440x900, 768x1024, 1024x768 and 390x844, including overflow and 44px controls.
  Actual Android hardware and hosted queue-to-inbox delivery remain unverified.
  Local reminder setting restored to off/24 after verification.
- No push, production activation or new full regression. The prior November 27
  full-suite result below predates this feature. Individual cancellation-email UX
  remains deferred by the owner; incomplete-design and payment/refund notices remain
  separate tasks, not covered by appointment reminders.

### November 27: Release-Batch Regression

- Full regression requested after workshop adjustments. Results and progress are
  recorded in `test-results/regression-20261127/status.json`, with per-stage logs,
  revision and before/after working-tree fingerprints. Verified passed: 6,413
  application tests (3 skipped), 27 migration tests and 227 JavaScript tests;
  coverage gates passed (Python 97.81%). Duration: 22m02s. Source fingerprint
  `5dd99a2d9d7721235b44117749116c7b16859cf4116b14a3d046a5d6e8bd8ced`
  was unchanged during the run. This result does not cover the November 28 reminders.
- Remaining engineering priorities: individual cancellation notifications; timed
  appointment/design reminders; additional-payment and completed-refund notices;
  remaining session-move notification enhancements. See the trigger audit below.
- Recurrence with per-weekday times, reservation day-picker/rescheduling, individual
  update notifications and workshop price adjustments are implemented locally,
  not yet verified as a deployed release. Hosted email delivery, SBMC checks and
  physical-tablet acceptance remain separate release gates.
- Launch dependencies remain Wix import/reconciliation, supplied variant photos,
  authenticated email sender, approved tax configuration and live Square validation.
- No production deployment authorized.

### November 27: Workshop Price Adjustments (Local, Not Released)

- Extended the existing reservation edit form and locked amendment service, not a
  separate workshop billing flow. Both calendar and reservation-page editors now
  expose the existing party-style before-tax adjustment and optional internal note.
- Each save applies the entered amount once to the booking, not per participant.
  Later seat changes retain that fixed adjustment and the saved per-person price,
  tax rate and deposit basis. Changed location/workshop defaults do not reprice
  historical bookings. Legacy bookings without reliable quote evidence still allow
  contact/time edits but cannot have their amount guessed.
- Live quote shows base subtotal, adjustment, tax, net payments and balance. Invalid
  amounts block Save. Existing signed financial review, payment locks, permissions,
  stale-edit checks and audit records are reused. Prior payments/refunds are untouched;
  lowering the total below net paid shows an excess, never an automatic refund.
- Price-only edits reuse `booking_updated`, including staff opt-out and optional
  customer note. The internal adjustment note is not included in customer email.
- Targeted verification: 52 pricing/update tests plus 217 related party, document,
  confirmation and session-notification tests passed; 11 browser-script tests passed.
  Durable results: `test-results/workshop-adjustments-1795847310/` and
  `test-results/workshop-adjustments-1795847415/` (logs + exit/revision/fingerprint).
  Both runs tested fingerprint
  `8741fa41223ae7df930ee0c502956271ac662f8faf6d292390193f71e269c88b` without
  concurrent source changes. This documentation update followed those runs.
- Chromium browser checks passed for standalone and calendar popup at 1440x900,
  768x1024, 1024x768 and 390x844: adjustment/revert, invalid quote, notification
  visibility, Save state, touch-sized inputs/actions and horizontal overflow.
  Reviewed rendered phone/tablet screenshots. No customer record saved or external
  email sent during browser checks. Physical Android/keyboard remains pending.
- No schema, capability-default, enrollment or SBMC workflow change. No push,
  hosted verification or full regression for this batch; all remain release gates.

#### Email-Trigger Checklist: November 27 Code Audit

This supersedes the broad November 20 email assessment below. "Covered" means
existing code and the focused automated checks above, not verified hosted inbox
delivery. A template/preview or downloadable receipt is not a sending trigger.

| Requested email | Current trigger and evidence | Status / remaining work |
| --- | --- | --- |
| Workshop confirmation | `staff_workshops.create` captures via `workshop_notifications.capture`; the maintenance sweep captures other eligible confirmed future bookings. | Covered; hosted queue-to-inbox check required. |
| Party confirmation after deposit | `party_notifications.capture_for_reservation` requires confirmed future party plus `payment_requests.deposit_received`; maintenance captures and delivers. | Covered; no confirmation for an unpaid/unapproved party. |
| 24-hour workshop reminder | `appointment_reminders.capture` uses the existing maintenance/outbox; school setting defaults to 24 hours and can be changed. | Covered locally November 28; off until enabled, hosted delivery pending. |
| 24-hour party reminder / day-of balance information | Same appointment reminder trigger, separate from the guest-selection deadline reminder; editable template includes actual remaining balance. | Covered locally November 28; hosted delivery and any client-specific payment wording pending. |
| Incomplete design selections | Party deadline reminder remains separate. Workshop appointment reminders conditionally add selections content and recheck immediately before transport. | Implemented locally November 30; hosted acceptance pending. |
| Individual reservation modification/reschedule with optional note | `booking_edits.save` calls `booking_update_notifications.capture` only after a meaningful committed change. Staff choose whether to notify; note appends to the template. | Covered locally for parties/workshops; no replacement-body/note-only sending in this control. |
| Updated party package/count or workshop price/balance | Same `booking_updated` path, after financial review. Includes revised total/balance; no email merely for quote/preview. | Covered locally, including new workshop price-only tests. |
| Individual reservation cancellation with optional note | `views_reservations.reservation_cancel` calls `cancellation.cancel`; neither captures a customer cancellation notice. | Missing staff notification choice, optional customer note and event capture for both booking kinds. Internal reason is not a customer message. |
| Entire session moved | `session_changes.save` uses `session_notifications.capture`; bookings move together, money unchanged, staff opt-out supported. | Covered; optional personal note is not exposed for session edits, only cancellation. |
| Recurring sessions moved | `workshop_schedule.save` reuses the single-session path and transactional review; stale/conflicting batches roll back. | Covered per affected reservation; no grouped multi-date email per customer and no personal-note input for moves. Do not promise either. |
| Entire session canceled | `session_changes.save` captures cancellation only on explicit email opt-in, with optional customer message; bulk cancellation reuses it. | Covered; refund-request text does not claim refund completion. |
| Additional payment confirmation | Existing maintenance/outbox captures new additional payment ledger evidence once, excluding initial payment and old transactions. | Implemented locally November 30; opt-in, hosted acceptance pending. |
| Completed refund confirmation | Existing maintenance/outbox waits for grouped refund outcomes, reporting only verified returned money and partial failures accurately. | Implemented locally November 30; opt-in, hosted acceptance pending. |
| Staff-issued payment request or custom message | Existing `payment_requests` and `reservation_email.send` use the shared outbox/rendering; statement/receipt attachments supported. | Covered as explicit staff actions, not substitutes for missing automatic notifications. |

Release gates for this checklist:
- Implement missing cancellation/reminder/payment/refund triggers before claiming
  Jasmine's email requirements complete; deliberate deferrals require approval.
- Reuse school-scoped capabilities, existing outbox, templates, renderer and delivery
  worker. Do not change SBMC defaults or create customer-name branches.
- Exercise branded/unbranded renderers with actual event context, links and attachments;
  verify opt-out, retries, canceled/stale records, timezones and environment isolation.
- Verify scheduled maintenance and actual sender authentication in demo/production
  separately. Local captured-mail tests do not prove external delivery.
- Do not replay emails for imported Wix or copied demo bookings. Keep production
  live-payment recovery, exact-release regression and SBMC verification on the
  promotion checklist. Production remains unapproved.

### November 23: Reservation Notification Panel (Local, Not Released)

- Both reservation editors group the existing toggle and optional
  personal note into one bordered panel below the change summary. Save reads
  Save and notify only for a changed reservation with notification enabled.
  Existing non-JavaScript review confirmation remains intact.
- Personal notes remain blank by default and are included alongside the standard
  update email, not substituted for the template. No delivery policies changed.
- Removed the recipient helper sentence and matched notification labels and note
  typography to the existing form controls. Jasmine's November 20 email, points
  3 and 7, requests an optional personal note alongside updated reservation
  details, not a replacement email. Note-only sending has not been added.
- Targeted run: 42 passed at `/private/tmp/pontora-email-targeted-20261123-220111/`,
  fingerprint `907255050ad32bac16b89b88f32625f8bb252998c5baf13ab6f6140ee9fa243e`.
  Ten JavaScript tests passed, including opt-out and save-label updates.
  Removal of an ineffective CSS font-size declaration followed the Python run;
  browser checks below verified the final shared 13px controls.
- Chromium checks covered both editors at 1440x900, 768x1024, 1024x768 and
  390x844, including opt-out, retained notes, typography and no overflow.
  No actual email sent in browser checks. Physical Android remains pending.
- Not pushed; full-batch regression still required before release.

### November 23: Reservation Editor Surface Consistency (Local, Not Released)

- Follow-up: restored calendar-left/session-times-right layout. Both reservation
  editor surfaces now use the session detail dialog's 680px maximum, replacing
  the rejected 860px width. Compact row spacing preserves single-line time labels
  without shrinking typography or calendar tap targets. Phones stack below 700px.
  Ten targeted JavaScript tests passed again; standalone and popup Chromium
  checks passed at 1440x900, 390x844, 768x1024 and 1024x768. Reviewed tablet
  portrait and desktop popup screenshots for unwrapped session times. This CSS
  follow-up postdates the Python run below; no new full regression was run.
- Standalone Edit Reservation now uses the existing white form surface and
  matches the calendar popup's width, labels, control heights and action alignment.
  Standalone staff reservation and party forms also reuse the form surface.
- Session choices adapt to available form width, reserve equal room for capacity
  labels, and keep AM/PM with the time. No booking or payment rules changed.
- Targeted Python checks: 73 passed in 12.28 seconds; durable evidence at
  `/private/tmp/pontora-email-targeted-20261123-210324/`, revision
  `a2e55069394254a2681644663cad79bde716593f`, unchanged source fingerprint
  `ebdcf8127926de5aab401fcc0d97648b97de413ac715f20b72d24de5ba4fdf4b`.
  Ten targeted JavaScript tests passed.
- Chromium checks passed for standalone and popup editors at 1440x900, 390x844,
  768x1024 and 1024x768: white surface, shared content, time labels, no horizontal
  overflow or browser errors. Reviewed rendered desktop and phone screenshots.
  Physical Android checks and final full-batch regression remain pending.
- No push or production deployment.

### November 23: Individual Reservation Update Notifications (Local, Not Released)

- Workshop and party edits reuse the reservation editor, notification toggle,
  school email templates and delivery outbox. A change summary reveals an
  enabled-by-default Notify customer option and optional personal note. Reverting
  changes hides the controls; opting out hides the note without losing its text.
- Successful meaningful edits capture one update, with current booking details
  and balance. Invalid edits, pricing previews, unchanged saves and retries do
  not capture extra messages. Opted-out changes mark the confirmation signature
  so maintenance does not later send a replacement confirmation. Existing delivery
  eligibility, demo safety and school notification settings remain authoritative.
- Adds the generic Reservation update template through the existing non-destructive
  seed routine, plus core migration 0075 (template event choice only). Seeded locally
  for Plushie; deployment must run the existing template seed path for enabled
  schools. No enrollment/SBMC email settings were activated or modified.
- Targeted Python run: 127 passed in 15 seconds at
  `/private/tmp/pontora-email-targeted-20261123-201329/` (before final preview/CSS
  refinements). Final run: 127 passed at
  `/private/tmp/pontora-email-targeted-20261123-201608/`, unchanged source fingerprint
  `5b95232acf31d9c09cb151dd5d088987650880bb854dca843a0013583c5af6f5`.
  Nine targeted JavaScript tests passed; diff whitespace checks passed.
- Chromium UI checks: desktop 1440x900, phone 390x844, tablet 768x1024 and
  1024x768, both direct editor and calendar-editor modal. Checked change summary,
  toggle/note visibility, reverting, retained inputs and horizontal overflow.
  Browser verification caught and fixed an existing shared CSS rule hiding the
  note. Saved and reopened a synthetic workshop move, then restored with opt-out;
  one local draft update captured, no outbound mail (locmem backend).
- Physical Android, hosted delivery and final full-batch regression remain pending.
  No push or production deployment.

### November 23: Reservation Day Picker (Local, Not Released)

- Calendar and Reservations reuse the existing reservation form with an inline
  month calendar and session times for the chosen day, replacing week paging.
  Browsing dates preserves the selected reservation and customer inputs. Full
  sessions and sessions too small for the group remain disabled. Existing pricing,
  authorization, capacity checks and save services are unchanged.
- Reused Flatpickr and the existing booking-calendar styles. Targeted checks:
  64 Python tests and 7 JavaScript tests passed; final Python evidence:
  `/private/tmp/pontora-email-targeted-20261123-171751/`, unchanged fingerprint
  `6dd68dc91fc9329bd6b35d0d969e1a8b40b5a5fdd9f80f7be90c5a2abca32751`.
  An earlier attempt was blocked by local database connection permissions;
  the successful rerun used the existing local test database.
- Chromium checks covered desktop 1440x900, phone 390x844, tablet portrait
  768x1024 and landscape 1024x768. Verified month/day navigation, retained inputs,
  no horizontal overflow and no browser errors. Through the tablet calendar-editor
  modal, moved a synthetic review reservation, reopened to verify persistence,
  then restored and verified its original session. Local mail backend only.
- Physical Android checks remain pending. No full regression for this new picker,
  push or deployment. The full-suite pass below predates these changes.

- November 22 migration regression repair: the final-spacing run passed 6,393
  application tests but failed five migration tests (22 passed). The tests mixed
  historical scheduling models with a different core schema after rollback.
  Reloaded the applied migration state and used historical School models while
  rolled back; preservation assertions remain unchanged. All 16 targeted tests
  passed in 409.55s, including all five failures. Evidence:
  `/private/tmp/pontora-email-targeted-20261122-223625/` (unchanged fingerprint).
  Full rerun: `/private/tmp/pontora-regression-20261122-migration-repair/`.
  Full rerun passed with unchanged source: 6,393 application tests (3 skipped),
  27 migration tests and 222 JavaScript tests; Python coverage 97.81%, all coverage
  gates passed. Finished November 23 at 07:06:49 UTC (22m28s). No deployment or
  rescheduling changes were included in that run.

- November 22 spacing follow-up: tightened shared New Session schedule spacing
  and removed the last visible weekday row's redundant divider before Ends on.
  Four session-fields JavaScript tests passed; local Chromium phone layout and
  weekday/mode interactions checked. CSS-only change; no recurrence logic changes.

- November 22 follow-up: reverted the frequency/end-options redesign below at
  user request. Original interval and end-date controls restored; per-weekday
  times and all regression repairs retained. Alternative dropdown is proposed,
  not implemented. Full regression remains pending for the final release tree.

### November 22: Recurrence Clarity and Regression Repairs (Local)

- Full regression `/private/tmp/pontora-regression-20261122-weekday-times/`
  stopped with 7 failures, 6386 passes and 3 skips. Migration drift passed;
  subsequent migration/coverage/JavaScript stages did not run.
- Fixed optional branding-color handling in School admin (retain existing/default
  color), excluded obsolete profile branding columns from admin editing, and fixed
  the Square upgrade test to use the actual cross-app database migration state.
- Calendar/Setup New Session separates weekly/custom frequency from ending on a
  date/after a number of weeks. The latter is an inclusive span from the start
  date, not a count of occurrences. Summary and date count update immediately.
  Server validates the range and derives the end date; existing conflict checks
  and independent weekday times remain unchanged.
- Targeted run passed: `/private/tmp/pontora-email-targeted-20261122-215034/`;
  fingerprint `8c62783cfbca01a74787039db27b569663dfe116f2d226306ebc2cfc3724e40e`.
  All seven formerly failing tests included. Seven JavaScript tests also passed.
  Chromium manual checks at 1440x900, 390x844, 768x1024 and 1024x768 verified
  M/W/F weekly for four weeks = 12 sessions, four-week interval = 3 sessions,
  switching modes and no page overflow. Physical Android remains unverified.
- Full regression must run again before release. No push or deployment.

### November 22: Per-Weekday Times and Delivery Selector (Local, Not Released)

- Supersedes the shared-start-time limitation in the November 21 entry below.
  Calendar and Setup reuse the compact New Session form: start date, duration,
  seats, weekday selection, individual weekday times, end date and date count.
  Add Workshop reuses the weekday controls. Following-session edits retain each
  weekday's time; editing one occurrence still detaches it from the series.
- Existing recurrence, conflict, transaction and notification services remain in
  use. Selected weekdays require times; conflicting batches cannot partially save.
- Restored the SBMC-style Pontora email / Custom SMTP segmented selector through
  the shared delivery partial. No sender behavior or SBMC capability changes.
- Targeted checks: 125 Python tests passed in 41.26 seconds; 7 JavaScript tests
  passed. Evidence: `/private/tmp/pontora-email-targeted-20261122-212403/`, base
  `a2e55069394254a2681644663cad79bde716593f`, unchanged run fingerprint
  `d0ec0f9e5d8f613afa08d5daec64ad0c6d1e51e3033129003c2bb0ee385be6d9`.
  This documentation update follows the run; no subsequent application edits.
- Chromium checks: desktop 1440x900, phone 390x844, tablet portrait 768x1024 and
  landscape 1024x768. Created a four-date Tuesday/Saturday draft series, changed
  Tuesday's time without changing Saturday, saved and reopened it, then deleted
  the temporary unbooked sessions. Checked Calendar, Setup, Add Workshop,
  once/repeat switching, weekday touch targets, date count and delivery modes.
  SBMC retained its legacy email workspace with branding capability off.
- No full regression, push or deployment in this iteration. Physical Android
  checks remain pending; responsive Chromium is not physical-device verification.

### November 21: Multi-Weekday Workshop Creation (Local, Not Released)

- New Session in Calendar and Setup, and the optional schedule on Add Workshop,
  now accept multiple weekdays using one shared checkbox partial and the existing
  dateutil recurrence generator. Selected weekdays share start time, duration,
  capacity and one series ID. Repeat interval is anchored to Monday calendar weeks;
  generation stays within the selected inclusive date range and 180-day limit.
- Existing preview/transaction/idempotency, permission and location checks remain.
  Missing/invalid days fail clearly. Any creation conflict prevents the entire
  batch; adjacent generated dates also cannot overlap across daylight-saving time.
  Existing single-session and series-edit behavior is unchanged. No migration.
- Targeted checks: 107 Python tests and 4 JavaScript tests passed. Final evidence:
  `/private/tmp/pontora-email-targeted-20261121-211852/`, base
  `a2e55069394254a2681644663cad79bde716593f`, unchanged fingerprint
  `a7d39ea77818edc79f2a10617d1be615967118b2fa71615c72edf4230d24ba9c`.
  This documentation entry follows the run; no subsequent application edits.
- Chromium: created and verified a four-date Monday/Wednesday draft series via
  Setup, then removed those test sessions; checked Add Workshop weekday selection
  and Calendar popup controls. Desktop 1440x900, phone 390x844, tablets 768x1024
  and 1024x768. Corrected a calendar-only label style found during inspection;
  no horizontal overflow or browser errors. Physical Android remains pending.
- Review locally: Setup > workshop > New session > Repeats weekly; select days,
  interval and end date. Also test Calendar > New > Session and Add Workshop's
  repeating schedule. Missing days and overlapping times must not save.
- No push/deployment or full regression started. Jasmine's remaining calendar
  rescheduling, notification, financial adjustment and launch items remain pending.

### November 21: Shared Email Settings (Local, Not Released)

- Implemented the shared delivery form, validation, connection test, branding
  settings, editor workspace, preview and test-send services. Domain-specific
  templates, triggers, tokens and permissions remain separate adapters.
- Explicit `enable_email_branding` capability grants access; the separate
  `use_email_branding` preference controls rendering. SBMC stays capability-off
  with its legacy editor and exact existing composed-email output. Automated
  enrollment notification rendering has not been changed.
- Existing booking branding moves to School as the authoritative settings.
  Compatibility profile columns remain for older processes. Freeze branding
  edits during deployment; verify settings after cutover. See
  `docs/shared-email-settings.md` for scope and rollout instructions.
- Final targeted Python run: 221 passed in 27.54 seconds; JavaScript: 23 passed.
  Evidence: `/private/tmp/pontora-email-targeted-20261121-204133/`.
  Base revision: `a2e55069394254a2681644663cad79bde716593f`; unchanged run
  fingerprint: `2941964687a556b2ae45ad79f300670517bfcaf2915e9eff050f3efb66bcf2da`.
  Documentation was updated afterward; no application changes after that run.
- Chromium browser checks: enrollment and booking workspaces, branding on/off,
  persistence, color/name/sign-off previews, all three booking links, local test
  email capture, delivery modes and field insertion. Viewports: 1440x900,
  390x844, 768x1024 and 1024x768. No horizontal overflow or JavaScript errors.
  Physical Android and real-inbox delivery remain pending; local mail is captured.
- Local enrollment demo capability enabled for review; temporary branding test
  values restored. Local migrations applied; no hosted settings or production
  changes. Migration drift check passed (existing duplicate jazzmin tag warning).
- Not committed/pushed/deployed. Full exact-release regression and hosted
  verification are still required before promotion. Jasmine's list below remains
  pending; this change completes its shared-email foundation only.

### November 20: Shared Settings Guardrail and Jasmine Go-Live Follow-Up

Planning/source audit only; no application changes, deployment or new acceptance
tests in this entry. This supersedes older requests to choose a sender and older
claims that all notification requirements are covered. Source: Jasmine's November
20, 11:07 AM email, "The Plushie Workshop - recap and next steps", read in Chrome
with all four reference screenshots. Message ID: msg-f:1882405383512526301.

#### Shared Email Settings (Agreed Direction; Implemented Locally November 21)

- Consolidate common delivery form/validation/save handling and editor controls,
  preview/test delivery. Preserve enrollment custom fields, notification recipients,
  templates, permissions and existing sending behavior. Booking and enrollment
  triggers and context fields remain domain-specific, not customer-specific.
- Expose school-scoped `enable_email_branding` through the established capability
  configuration, not a name/slug branch. This grants access to branding for booking,
  enrollment and mixed workflows; it does not enable branded sending automatically.
  Keep the staff "Use branding" preference separate. Migrate/reuse existing booking
  settings with one authoritative source, not competing flags. Preserve Plushie's
  current choice and SBMC's current rendering until deliberately changed.
- Audit other Settings screens for duplicate controls/services and inconsistent
  permissions before widening this consolidation. Do not silently rewrite them.
- Acceptance matrix: enrollment-only, booking-only and mixed; branding unavailable,
  available/off and available/on; school isolation, retained credentials/custom
  tokens, preview/test/event rendering, desktop/phone/tablet checks.

#### Jasmine's November 20 Requests

Effort below is preliminary engineering + targeted verification, not a commitment
or proof of completion. Existing code support is not fresh hosted acceptance.

| Request | Assessment and next action | Rough effort |
| --- | --- | --- |
| Multi-weekday recurrence | Implemented and targeted-tested locally November 21; see entry above. Hosted acceptance still pending. | Local implementation complete |
| Calendar rescheduling | Reference is a compact month picker plus that day's available times. Reuse existing availability/capacity logic; retain customer inputs and prevent overbooking. | 1-2 days |
| Notify customer + personal note | Session notifications exist; individual reservation edit form lacks these controls. Reuse outbox/rendering and add change review, optional note and explicit sending choice. | 0.5-1 day, overlaps notification work |
| Wix upcoming appointments | Not imported. Obtain secure sample export, map selections/packages, external payment evidence and balances, dry-run/reconcile, idempotent import with emails/payment requests suppressed. No card data; do not represent old payments as new Pontora charges/refundable through Pontora automatically. | 2-4 days after usable sample; revise for missing fields |
| Party/workshop balance adjustments | Party package/count/manual adjustments exist and preserve payments. Workshop quantity reprices; arbitrary adjustment is missing from its edit form. Extend shared accounting rather than directly overwriting balance. Her screenshot is canceled and fully refunded, not a suitable active edit example. | 0.5-1.5 days plus existing-party walkthrough |
| Location taxes | Location default and package override exist; workshop quote uses location rate. Verify amendment snapshot rules and all configured locations; preserve agreed historical rates unless deliberately requoted. Ask for business-approved rates, not infer them. | 0.5 day verification/configuration |
| Email scenarios | Workshop confirmation, party deposit confirmation, party selection deadline reminder and session update/cancel machinery exist. Audit/add 24-hour workshop/party reminders, workshop incomplete-selection reminders, party day-of balance information, modification/reschedule/cancel choices + optional notes, balance changes, additional-payment and completed-refund confirmations. Distinguish processing from completed refund; deduplicate retries and suppress canceled/stale reminders. | 2-4 days including trigger tests; overlaps notes work |
| Variant photos | Variant image support exists; await labeled PNGs. Recommend square 1200x1200, consistent neutral background, ideally under 2 MB; inspect actual upload constraints before promising a hard limit. | 0.25-0.5 day after assets |
| Sender | Confirmed contact@plushumi.com now, contact@theplushieworkshop.com later. Use authenticated provider/verified sending domain; merely editing From is insufficient. No passwords by email. | 0.5 day plus provider/DNS wait |
| Studio Prep/tablet | Jasmine accepts notes and instructor assignment. Latest physical-tablet check is promised for Sunday; do not mark it complete based on earlier customer-flow testing. | Await feedback |
| Live Square | Sandbox evidence exists. Connect account, map locations/terminals, coordinate authorized small real charge/refund and verify admin reconciliation. | 0.5 day coordinated; access required |

Launch order: request Wix sample/assets/provider details now; consolidate shared
email foundation and complete event coverage; implement recurrence/rescheduling
and workshop adjustments; rehearse import and reconcile finances; then exact-release
regression, hosted approval/tablet checks, production review and authorized cutover.
Keep New York full-studio approval, live-payment recovery in maintenance, sender
authentication, backup/rollback and external-payment reconciliation in the go-live
gates. Production is NOT approved by this planning entry. Final copy can follow
approved defaults, but missing triggers cannot be treated as missing copy alone.

### November 19: Email Settings and Customer Footer Demo Release

- Main/demo revision `a2e55069394254a2681644663cad79bde716593f` verified hosted
  November 19. GitHub CI run `44596930043` passed. Render demo web is live
  (auto-deploy duration 1m 37s); demo maintenance has the same deployed revision
  and successful scheduled runs, including 11:45 AM PST. Health endpoint passed.
  Production remains unapproved and untouched; readiness blockers below still apply.
- Hosted Chrome: branding off/on persists after reload and tab navigation;
  previews switch between branded and regular rich text. Color, studio name and
  multiline sign-off update live. Both branded and unbranded test messages with
  all three link options arrived in `ketan@mypontora.com` and were inspected in
  Gmail. Sample-message actions are intentionally inactive, not real booking links.
  Original enabled/pink branding and saved template selections restored.
- Powered by Pontora is present on hosted workshop and party booking pages,
  linking to `https://mypontora.com/` in a separate tab. Hosted checks used desktop
  Chrome; physical Android verification remains pending. No customer bookings or
  production settings changed. Screenshot: `/private/tmp/demo-email-verified.png`.
- Full regression passed: 6,366 application tests, 26 migration tests, 3 skipped,
  and 219 JavaScript tests. Python coverage 97.81%; migration drift, coverage
  gates and `git diff --check` passed.
- Evidence: `/private/tmp/pontora-regression-20261119-attribution/status.json`;
  tested fingerprint `57bd8c1f3cbe27858ab5f91b2f4e37cfdd5d232195162dedab04ad34077aaf78`.
  Rechecked against the working tree immediately before release; only this
  documentation entry was subsequently added. Unrelated nested worktree excluded.

### November 19: Customer Footer Attribution and Release Regression

- Replaced the shared customer workshop/party footer attribution with a small
  `Powered by Pontora` link to `https://mypontora.com/`. Opens separately without
  navigating away from a booking. Existing enrollment/admin screens unchanged.
- Operator configuration: set
  `scheduling.customer_experience.show_powered_by: false` in the school's existing
  configuration to hide it; omitted/true displays the attribution.
- Six targeted rendering tests passed for workshop/party and on/off/default.
  Local Chrome footer/link inspected; responsive visibility checked at 768x1024
  and 1024x768. Physical-device verification remains pending.
- Requested detached full regression: logs, revision, fingerprint and exit status
  in `/private/tmp/pontora-regression-20261119-attribution/`. Pending until checked.
  Bounded sleep prevention attached. Do not push until this final batch passes.

### November 19: Branding Field Verification

- Local only; no deployment. Fresh-page pink/blue updates worked during manual
  reproduction, so the reported color failure has no confirmed root cause.
  Bumped the preview script version to avoid retaining the older toggle code.
- Fixed Branding's unbranded preview using a separate bare HTML renderer: it now
  uses the delivery renderer, retaining the sign-off and regular email typography.
- Verified color, studio name, multiline sign-off, mode toggle, save/reload and
  unsaved preview behavior in local Chrome. Restored original pink/name/sign-off
  and enabled branding. Checked desktop, 768x1024, 1024x768 and 390x844 emulation;
  physical Android/virtual-keyboard verification remains pending.
- Prior full regression passed: 6,356 application tests, 26 migration tests,
  3 skipped; JavaScript and coverage gates passed, Python coverage 97.80%.
  Evidence: `/private/tmp/pontora-regression-20261119-email-toolbar/status.json`.
- This correction passed 165 targeted Python tests and 17 JavaScript tests;
  evidence `/private/tmp/pontora-email-test-delivery-status.json`, fingerprint
  `8a361c03baad3c14ad6a3ddbe35ae4ed3041d14d9a64b8be34f8499ed41734a1`.
  Full-suite verification of this newer correction remains pending before release.

### November 19: Persistent Email Toggle and Requested Regression

- Kept Use branding visible across Templates, Branding and Delivery. Branding
  form preview/save follows the toggle without retaining the old hidden value.
  Manually verified the control on all three tabs; added cross-tab coverage.
- Full regression requested, with durable status/logs and source fingerprint in
  `/private/tmp/pontora-regression-20261119-email-toolbar/`. Results pending;
  no push or production deployment authorized by this run.

### November 19: Compact Email Toolbar (Local Only)

- Branding toggle now shares the email tabs row, wrapping on phones. Removed
  success messages; saving and failure feedback remain. No delivery logic changed.
- Re-ran 161 Python and 17 JavaScript targeted checks, all passed, plus diff check.
  Record: `/private/tmp/pontora-email-test-delivery-status.json`; fingerprint
  `0ae611cad6343d1e6b61b5d8af044c34e1eac54faf5cd89068ba587d7e064ce9`
  before this documentation-only entry. No full regression or deployment.
- Manually verified toggle off/on and compact Chrome layouts at desktop,
  390x844, 768x1024 and 1024x768. Restored original enabled setting. Physical
  Android and inbox delivery not verified in this iteration.

### November 19: Booking Email Compose Cleanup (Local Only)

- Moved the school-wide branding toggle to Templates, with immediate persistence
  and preview refresh. Branding retains color/name/sign-off settings.
- Reused the shared token insertion helper in a grouped Insert field menu. Replaced
  link checkboxes with three toggle rows and moved test delivery under the preview.
  Unbranded rich text retains neutral action buttons and an underlined PDF link.
- Targeted verification: 161 Python tests and 17 JavaScript tests passed;
  diff whitespace check passed. Run record:
  `/private/tmp/pontora-email-test-delivery-status.json`, revision `ff08924`,
  working-tree fingerprint `b30d0c693ebae1cc329901b33fcad382006d49d4b968c0a2ec0bf2991cc3cff3`
  (before this documentation-only entry).
- Manually checked Chrome desktop, 390x844 phone, 768x1024 and 1024x768 tablet
  emulation: branding on/off, persistence across tabs, all three link options,
  field insertion, and local test capture. Test edits discarded; original branding
  setting restored. Physical Android and real inbox delivery were not tested.
- No deployment or full regression for this iteration. Existing production
  readiness blockers remain unchanged.

Last hosted revision/configuration check: November 18, 2026 (PST).

## November 19 Booking Email Verification and Test Delivery: LOCAL

- Follow-up correction: initial manual coverage missed unchecking branding and
  navigating away without Save branding. That only changed the unsaved preview.
  The mode switch now persists immediately, independently of other unsaved brand
  fields; email-tab navigation waits for its save and stays put on failure.
  Configured booking templates retain the same editor with branding off.
- Added persistence, preview-after-navigation, independent-setting, delayed-save
  and failed-save tests. Latest targeted run: 161 Python and 16 JavaScript tests
  passed, diff check passed, unchanged fingerprint
  d86c039df02e1e3e1432eabb48691d671f30164ae75b06e3a4941b664ac9e7be.
  The evidence paths below now contain this replacement run. Manually reproduced
  the original failure and verified off -> Templates -> reload and on -> Templates
  in Chrome. Restored local branding to on. Proof:
  /private/tmp/pontora-branding-off-templates.jpg. No hosted changes.

- Checked branding uses the configured color/layout; unchecked now retains saved
  automatic-template wording and rich text without a branded wrapper. Schools
  without configured automatic templates retain their existing fallback. No SBMC
  enrollment templates, configuration or sending workflow changed.
- Added Send test email to the booking template editor, using current unsaved
  wording, sample details, selected links and existing school delivery settings.
  Sample links are intentionally inactive; real booking-link behavior must be
  exercised with a demo reservation. Explicit samples have a [Test] subject and
  do not create bookings, payment links or queued customer notifications.
- Verified 160 targeted Python tests and 14 JavaScript tests; diff check passed.
  Revision ff08924 plus working-tree fingerprint
  e310bd6fa3069ae281039b050d1ebfa90d64653f643fe3e2eeaa94fd9223c17d was unchanged
  during the run. This release-record addition came after the tests.
  Evidence: /private/tmp/pontora-email-test-delivery.log,
  /private/tmp/pontora-email-test-delivery.xml and
  /private/tmp/pontora-email-test-delivery-status.json.
- Manual Chrome verification: desktop, phone 390x844, tablet 768x1024 and
  1024x768; branding on/off and color preview, all three selected links, test-send
  completion without navigation, and invalid-recipient feedback. Local delivery
  is captured, not sent to an inbox. Physical Android and real inbox rendering
  remain pending. Screenshot: /private/tmp/pontora-test-email-control.jpg.
- No push/deployment or full regression in this iteration. The production
  migration compatibility blocker below remains unresolved.

## November 18 Production Readiness Review: BLOCKED

- No production deployment or configuration changes authorized/performed. Render
  production web and maintenance both still run
  `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`. Candidate is
  `ff08924a72be3bc5e5448cb9b075260912a43d2c`; its GitHub CI run
  `44190871292` passed. Reviewed the eight intervening commits and migration chain.
- **Promotion blocker:** new non-null email-template columns have application
  defaults but no persistent database defaults. After core 0070, the production
  0068 ORM cannot insert a SchoolEmailTemplate: PostgreSQL rejects a null
  `booking_event`. Reproduced against the local test database using historical
  migration model state, not production data. This affects overlapping old/new
  processes during deployment and code rollback after migrations. Audit the same
  pattern in core 0072/0073 and scheduling 0062. Add compatible database defaults
  or another backward-compatible expansion strategy, then test old and new
  writers before approving the exact replacement revision.
- Reproducer: `/private/tmp/test_pontora_release_compatibility.py` (one failing
  compatibility test). New-code SBMC-focused checks passed: 553 tests across 17
  modules covering enrollment, leads, submissions, permissions, tokens, themes,
  billing, payment notifications and environment isolation. Durable run record:
  `/private/tmp/pontora-sbmc-readiness/status.json`, with log, revision and unchanged
  source fingerprint. The earlier full release run also passed; neither pass
  covers the newly reproduced old-writer compatibility failure. The reported
  97.81% coverage applies to measured modules, not the entire repository.
- Browser checks: production dashboard, submission/lead pages, settings and
  public enrollment inspected read-only. Candidate local SBMC navigation,
  dashboard, leads, submission detail/edit form, follow-up set/clear, settings,
  template token insertion and public forms inspected in Chrome. Desktop,
  768x1024 portrait, 1024x768 landscape and 390x844 phone were exercised across
  these checks, not every page at every size. No real emails or charges sent.
- Additional UI finding: the shared enrollment template editor overflows by
  16px at 390px width (406px document width); its form uses a 340px minimum width
  plus padding. Existing small toolbar/status controls also need a touch-target
  review. Tablet editor and subject token insertion worked. Physical Android,
  virtual keyboard and real-inbox delivery remain unverified.
- Local preview SBMC was not a production-equivalent fixture: it lacked programs,
  recipients and templates. Added synthetic local review records/programs only;
  its instrument selector still needs configuration parity before claiming a
  complete manual enrollment/edit round-trip. Automated SBMC flow checks passed.
  Local SBMC passwords were reset with owner approval; live credentials unchanged.
- Production maintenance has recent successful runs and remains on its existing
  command without `--include-live-recovery`. Enabling live Square recovery remains
  a separate Plushie activation gate, not evidence that SBMC is broken.


## Demo Released: Configurable Branded Booking Emails

- Follow-up: template editing, tags and preview now remain together on the Templates
  tab; Branding and Delivery are separate tabs. Removed branded demo prefixes and
  test footers without changing delivery safeguards. Local Plushie accent set to
  existing website pink `#ff8a92`; six old sample/manual templates (IDs 1-6) archived,
  not deleted. Apply the corresponding scoped settings cleanup deliberately on
  demo after deployment; do not bulk archive other schools' templates.
- Main/demo release authorized November 17; production is not approved.
- Full release regression `pontora-regression-20261117-email-release` passed with
  unchanged source: 6,349 application tests, 26 migration tests, 214 JavaScript
  tests; Python coverage 97.81%, all measured module gates passed. Two stale test
  expectations from the first run were corrected (admin color POST and multi-link
  validation wording).
- Released as `ff08924a72be3bc5e5448cb9b075260912a43d2c`; GitHub CI
  `44190871292` passed. Render demo web and maintenance deployed this revision;
  web deployment took 1m24s. Production was not promoted.
- Hosted Chrome verification passed for branding on/off preview, three independent
  email links (all selected and all removed), editable formatted booking details,
  saved/reloaded template settings, new-template initial validation and Delivery.
  Enabled pink branding only for Plushie's demo profile and archived its three
  old manual samples (IDs 11, 12, 13), preserving six automatic templates. Restored
  party confirmation to guest details plus PDF, without a payment button.
- Hosted desktop viewport was 1470px wide. Requested viewport overrides did not
  apply, so no hosted tablet/phone verification is claimed. Physical Android and
  real-inbox delivery remain pending; no customer emails or payments were sent.
  Evidence: `/private/tmp/pontora-demo-email-verified.jpg`. This hosted acceptance
  record was added locally after the release commit.
- School-scoped opt-in branding and live previews reuse existing template editing,
  tags, message queue, SMTP transport, attachments and delivery safeguards. Six
  automatic booking messages become editable defaults without replacing manual
  templates. Enrollment/SBMC rendering remains unchanged with branding off.
- Follow-up cleanup: fixed automatic-template controls hidden; saved wording applies
  directly; compact Insert details; incomplete previews no longer raise missing-field
  errors. Design-guide preview/button restored using existing upload/link services.
- Per-template automatic action/PDF checkboxes now drive both rendering and preview.
  Preview links cannot navigate its sandbox; Branding uses a neutral sample.
  Booking tag buttons show literal tokens, using customer_name/business_name aliases
  while preserving old templates and enrollment tag behavior.
- Follow-up: Branding switch changes preview; all branded templates offer three
  independent links, with PDF as a text link. Booking details are editable formatted
  message tags. Multi-link staff emails retain signed reservation binding, balance
  checks and idempotent delivery. Legacy enrollment rendering is unchanged.
- Additive migrations: core 0070-0073 and scheduling 0062. Local Plushie preview enabled;
  hosted activation must be deliberate. See [setup and rollback](branded-booking-emails.md).
- Targeted backend and JavaScript checks plus responsive browser review are recorded
  in the local verification log. Real-inbox verification remains a production gate.

## November 17 Booking Control Release

- Session and recurring-session live previews show Notify customers only when
  changes and affected customers exist. The shared hidden-state stylesheet also
  covers calendar dialogs; asset versions updated to avoid stale browser code.
- Reservation editing limits the seat stepper to the selected session's capacity
  available to this reservation (existing seats plus remaining open seats), not
  the maximum across other sessions. Server capacity validation remains in place.
- Studio Prep view and inline edit omit age. Existing workshop age choices and
  party ages remain stored and are preserved through hidden form fields.
- Local Chrome checks: selected-session capacity cap; notification hidden before
  changes and after reverting, visible after a duration change with a customer;
  Studio Prep participant view/edit. Session editor checked at desktop,
  768x1024, 1024x768 and 390x844. No changes saved to customer sessions during
  browser checks. Physical Android and printing not tested in this pass.
- Full regression requested after targeted checks, with durable logs/revision/
  fingerprint under `/private/tmp/pontora-regression-20261117-booking-controls/`.
  Completed successfully at 19:00 UTC: 6,307 application tests (3 skipped), 26
  migration tests, all JavaScript tests and coverage gates; Python coverage
  97.91%. Source fingerprint matched before release:
  `588dc1c121f9041f8ef585e48359866ad63a089f5f659a989986cae1e95534ff`.
  Only this release record was updated after the run.
- Released as `f2365e0580d50fffbfa99ac1142a08436825025b`; GitHub CI
  `44155577275` passed all three jobs. Render demo web and maintenance both
  deployed this revision automatically; web deployment took 1m31s. The scheduled
  maintenance run at 11:25 PST succeeded (47.5s).
- Hosted Chrome checks passed: notification absent initially, visible after a
  duration change and hidden after reverting; existing reservation stepper capped
  at 12 for its current session and 7 when another session was selected; Studio
  Prep view and inline editor omitted age. Canceled all unsaved edits; no customer
  bookings changed or emails sent. Production was not promoted. This deployment
  evidence was recorded locally after the release commit.
- Targeted checks passed: 70 Python tests across Studio Prep, participant
  preparation and reservation list controls; 14 JavaScript tests across session
  preflight, reservation fields and session fields. `git diff --check` passed.

## November 17 Hosted Acceptance Follow-up

- Demo web and maintenance are both on
  `7c6291d5142afd74e9824604f28c886e0e8de84a`. GitHub CI `44042224617`
  passed all three jobs (12m54s); Render web deployment took 1m41s. Demo
  maintenance has successful scheduled runs, including 09:00 PST November 17.
  Production web AND maintenance remain pinned to
  `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`. No production promotion.
- The preceding exact-source full regression passed: 6,306 application tests
  (3 skipped), 26 migration tests, 209 JavaScript tests, 97.90% combined Python
  coverage and all required gates. This follow-up changed no application code.
- New > Reservation opened the complete customer/session form, defaulted to a
  bookable workshop, saved, and returned to the list. Synthetic reservation
  `3103ec9e-0005-440d-84ea-1c14e81a6041` was edited from one to two seats:
  $130 subtotal + $14.30 tax = $144.30. The standalone edit route has an explicit
  review/Confirm changes step; it did not silently fail. Later cancellation
  succeeded with an optional note and released the reservation. No real charge.
- New York full-studio package B shows a preferred-time approval request,
  $1,295.61 proposed total and $0 due today. Public group/review/back navigation
  passed; final public waiver acceptance/submission was not performed. Staff
  request `9d686cfc-5b25-4c10-a775-beaf92044cb7` remained unbooked after review,
  then explicit staff approval created reservation
  `87796fde-a2d8-4119-a0a8-677f03f83272`.
- Recorded a synthetic $300 cash deposit on that demo party (no money moved).
  Increasing to 17 participants and adding a $10 pretax discount produced
  $1,245 subtotal + $110.49 tax = $1,355.49; balance $1,055.49. Downgrading to
  package A/eight participants preserved the existing discount and deposit:
  $585 + $51.92 = $636.92; balance $336.92. Original payment history remained
  $300. This was an offline-payment booking; online payment-request/refund
  acceptance is not established by this check.
- Synthetic recurring sessions 69/70 moved from 15:30 to 15:45; the linked
  reservation time changed too. Capacity below three booked seats showed a
  conflict and disabled Save. Editing only session 70 to 14:00 detached it;
  reopening displayed the standalone editor while session 69 stayed at 15:45.
  Moving session 70 onto session 69's occupied room/time was blocked with
  "This room already has a published session at that time." Discarded conflict.
- Fresh email delivery verified in the approved Ketan inbox: workshop
  confirmation `1a1ea795aa8603a7`, party confirmation `1a1ea7df4905251d`, and
  updated workshop time `1a1ea821dd951491`. No Jasmine/customer recipients used.
- Camps absent from hosted Setup and workshop choices; theme choices absent
  from the fresh Plushie user menu. Studio Prep displayed phone/email, persisted
  internal note and prepared selection. Hide prepared worked. Print view
  rendered the selected November 23-29 week, updated time, participant selection
  and internal note; physical printer output was not tested.
- Chrome desktop plus verified responsive viewports 768x1024, 1024x768 and
  390x844: public approval review and Studio Prep had no horizontal overflow.
  Prep switch interaction checked; viewport override reset. Do not treat this
  as a full every-screen tablet pass, physical Android or virtual-keyboard test.
  Screenshot evidence: `/private/tmp/pontora-demo-verification-20261117.png`.

### Remaining Before Blanket Completion Claim

- Two observed UI misses: all-location New Party workshop choices have identical
  names without location labels; recurring capacity-conflict rows show blank
  proposed values in the change summary. Save is correctly blocked, but the
  preview must not render an empty time/capacity. These are not fixed in 7c6291d.
- Fresh hosted online party payment-request/refund exercise, customer calendar
  provider-link check and location-limited account verification remain. Prior
  automated/local evidence is not a substitute for these hosted checks.
- Physical terminal/small real charge and refund require the connected live
  account/device. Physical Android/printing remain separate acceptance checks.
- Wix data import, real variant photos, final email copy/triggers and production
  location/capacity/tax verification still require launch inputs. Do not email
  Jasmine that *everything* is complete or promote production based only on CI.


## November 16 Hosted Audit Corrections (Main/Demo Release)

This follow-up supersedes the configuration gaps in the audit below, not its
remaining acceptance checks. Do not send an "everything is complete" email yet.

### Applied and Verified on Demo

- Removed `camps` from Plushie's saved SchedulingProfile capabilities after
  confirming it has no camp reservations. Preserved the legacy Camp/offering
  records. Hosted Setup now has no Camps tab or camp workshop entry. This was a
  saved demo configuration miss, not a failed code deployment.
- Set only Plushie's `admin_theme_switching_enabled` flag to false, preserving
  the other flags and recording an audit entry. The earlier Ops-form attempt did
  not persist; a database read and fresh Chrome user menu now confirm it is off.
- With owner approval, extended the existing scheduling demo token for the same
  recipient (14), without replacing it or widening permissions. Persisted expiry
  is December 1, 2026, 22:44:47 UTC. Do not publish its bearer URL in this file.
- Added nine missing published party packages from the supplied package matrix,
  keeping the existing Pasadena A package unchanged: A/B at Pasadena, Charlotte,
  Dallas and Houston; reserved-table A and private-full-studio B in New York.
  New York full-studio B remains `review`, not direct checkout, as explicitly
  confirmed by the owner. Its public approval workflow requires the code below.
- Added 18 synthetic direct-package time slots (IDs 3-20), two per direct package,
  on December 1 and December 8 at 4 PM local time. Existing slots and reservations
  were not rewritten. Hosted New York A showed a selectable December 1 slot,
  $595 subtotal, $52.81 configured tax and $150 deposit.
- Demo room capacities were enlarged only as needed for the synthetic package
  examples (14 outside New York, 18 in New York). These are NOT verified physical
  studio capacities. Existing configured tax rates were reused, not validated as
  live tax advice. Both require production setup verification before activation.
- No production/SBMC configuration, existing booking prices, live payments or
  customer emails were changed by these setup operations. Package/slot changes
  have a demo audit entry. Two failed operator shell commands (an incorrect model
  field in a read query and shell quoting) emitted Sentry errors; both were
  corrected, neither changed data, and they were not cron/application failures.

### Code Verified for Main; Hosted Acceptance Pending

- Reservation entry choices now use one shared bookability helper: no camps,
  draft offerings, missing price/catalog, or disabled native reservations. This
  prevents New > Reservation from opening a session-creation form. Lesson-only
  schools return no workshop choices without a query or capability error.
- Added validated operator policy `allow_approval_packages` (default false).
  Plushie opts in; other schools retain their existing defaults. `packages_only`
  still prevents custom requests, but no longer has to forbid published packages
  that require staff approval. Package booking mode remains database-backed.
- Reused the existing party request/review/reservation services, staff inbox and
  public form. Approval requests create no reservation, payment order or charge;
  direct packages retain checkout. Retry, required preferred time, approval then
  reservation creation, and package-editor behavior are covered.
- Customer review labels and totals distinguish approval requests from immediate
  checkout. No payment-reminder feature or parallel booking implementation added.
- Final focused checks: 371 Python tests passed across package-only booking,
  admin parity, calendar, staff workshops, party packages/requests, location
  dashboards and reservations; 16 party JavaScript tests passed; diff whitespace
  checks passed. These are not a full-suite result.
- Local Chrome: New > Reservation opened customer fields and saved reservation
  `fda2d29b-6efd-42be-a906-63d8f4d5d220` (New entry verification), one seat at
  $65 plus $7.15 tax, returning to the list. Synthetic `.invalid` email; preview
  email provider is local-only. Approval package preferred-date picker, group
  details, review/back navigation and zero-pay-today display checked manually.
- Visual checks: desktop 1470x797, tablet 768x1024 and 1024x768, phone 390x844.
  This time viewport dimensions were verified; no horizontal overflow in the
  checked customer review layouts. Staff review-package controls were also
  inspected. Physical Android keyboard/touch/printing checks remain pending.
- Existing no-reload preview server restarted on the same port 8002/database so
  browser checks actually used changed Python/templates. No extra database/server.
- Full regression PASSED in 22m01s, with 6,306 application tests (3 skipped),
  26 migration tests and 209 JavaScript tests. Migration drift, combined Python
  coverage (97.90%), per-module gates and JavaScript coverage gates passed.
  Logs: `/private/tmp/pontora-regression-20261116-demo-audit-fixes/`.
- Before release, source matched tested base
  `264130b0d3ee4af263d9c16e74a5bdbb781e9008` and unchanged fingerprint
  `a8d1bcfad3ff4167bf9c4b3ab5b57ed4d3c8f514849ea4a32fc68927d37e1632`.
  Only this release-status documentation was then updated.
- Owner approved pushing this batch to main and deferring hosted verification
  until the next morning. GitHub CI, automatic demo deployment and the remaining
  hosted acceptance paths below must still be checked before emailing Jasmine
  that everything is ready. No production promotion is approved; production
  remains pinned. The unrelated agent worktree is excluded from this release.

## November 16 Release to Main/Demo

- Owner approved this accumulated calendar, session/recurring editor, reservation,
  party-form, Studio Prep, pricing-display and shared-control batch for main/demo.
  Production promotion is NOT approved. Historical "Local, Unpushed" headings
  below describe iteration checkpoints, superseded by this release entry.
- Full regression `pontora-regression-20261116-save-label-IIKXFW` PASSED:
  6,288 application tests (3 skipped), 26 migration tests and 207 JavaScript tests.
  Migration drift, 97.90% combined Python coverage, every-module coverage gates
  and JavaScript coverage gates passed. Duration 23m24s; source unchanged.
- Before release, current source matched tested base `fdb687e047fe7395f7efd0ee404e54fa9adb7db5`
  and working-tree fingerprint
  `db76a7b3e07543f8cb2fb809f66bcfa91da36602aa27a16ef4d1158c8b37c06d`.
  Only this release-status documentation was then updated. Whitespace checks pass.
- Includes additive nullable `Session.series_id` migration 0061. Existing standalone
  sessions remain standalone. Shared behavior uses capabilities/settings, not
  customer-name branches; existing school defaults remain unchanged.
- Hosted Plushie theme/camp configuration must be verified after deployment;
  the local scoped settings are not proof of hosted activation. No customer data
  or local database is included in the push. Unrelated agent worktree excluded.
- Released commit: `264130b0d3ee4af263d9c16e74a5bdbb781e9008`.
  GitHub CI run `44026604325` passed all three jobs, including migration and
  coverage gates (about 12 minutes). Render demo web is Live on this revision;
  automatic web deployment took 2m34s. Demo maintenance is on the same revision
  with successful scheduled runs, including the November 16 10:30 PM PST run.
- Hosted non-destructive Chrome smoke checks passed: Calendar New menu and
  session form; workshop defaults; reservation detail and editing; $65 pretax
  pricing and live tax totals; seat-limit control; selection preserved across
  week navigation; collapsed Workshop Prep details; Setup session editor,
  automatic highlighted change preview, and notification control below review.
  Edited values were discarded. No customer booking writes, emails or payments
  were performed, so this is not a fresh hosted end-to-end save/delivery test.
- Outstanding hosted activation: Plushie still exposes Camps in Setup/calendar
  and Clean/Midnight/Mint theme choices. Its published Creative plushie camp
  also remains in workshop selectors. Apply the approved school-scoped settings
  and review that demo offering without changing other schools or deleting data.
  Code deployment alone did not apply the local database configuration.
- Demo and production database-backed health endpoints returned status ok.
  Render production web AND maintenance remain at
  `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`; no promotion was performed.
- Hosted visual inspection was desktop Chrome at 1470x797. The browser viewport
  override did not change the observed viewport and was reset; do not count this
  as a new hosted tablet/phone verification. Prior local responsive checks remain
  recorded below; hosted responsive and physical Android checks remain pending.
  Browser logs included asynchronous extension-message-channel errors; no
  corresponding failure was observed in the exercised application controls.

## November 16 Jasmine Email and Hosted Acceptance Audit

Status: NOT ready for an "all requested changes are complete" announcement.
This follow-up audit tested the deployed revision above; no application source,
production data, live payments or existing customer bookings were changed.

### Confirmed on Demo

- Calendar session > Add booking saved a synthetic customer reservation and
  returned to the calendar. The total was $65 plus $7.15 tax for one participant.
- Automatic confirmation reached ketan@mypontora.com, not merely the outbox:
  Gmail message `1a1e841557dbb0e8`. The customer selection link saved a participant
  name, age and Bear/Brown selection successfully.
- Studio Prep showed phone/email, saved an inline internal note, and persisted
  a participant's prepared state. Hide Prepared and weekly Print were present;
  Still to Pull was absent. Physical printing was not exercised.
- Setup created two published weekly sessions. Editing the series updated both
  future occurrences. Moving the synthetic reservation to the first occurrence
  saved successfully without changing its price or prepared selection.
- A subsequent recurring edit showed the affected booking and Notify customers,
  moved both sessions from 3:00 PM to 3:30 PM, and moved the reservation with them.
  The update email reached ketan@mypontora.com with the correct old/new times:
  Gmail message `1a1e8462f8f0c4fe`.
- Synthetic records retained for review: reservation
  `81279c7a-ff36-490b-bbe9-70cbac463354` (Demo verification Nov16), workshop 1
  sessions 69 (November 24) and 70 (December 1), 3:30-5:30 PM, capacity eight.
  No email was addressed to Jasmine or an existing customer during this audit.

### Blocking Demo Gaps

1. Reservations > New > Reservation defaulted to the published legacy Creative
   plushie camp offering and opened a New session form instead of customer
   reservation fields. Calendar > existing workshop > Add booking worked.
   Investigate the shared entry routing and permitted/default offering selection;
   do not treat hiding a menu item as proof that this path is fixed.
2. Hosted Parties had only Pasadena Package A ($495, six participants, $150
   deposit). No Package B or packages for Charlotte, Dallas, Houston or New York
   were configured, and the public party page offered no future party times.
   The supplied package matrix and suitable demo times must be configured before
   claiming party checkout, paid package changes and updated payment requests
   are fully demonstrated on the hosted environment.
3. Approved school-scoped camp/theme settings are still unapplied on demo, as
   recorded above. The legacy camp offering also requires review without data
   deletion. Keep changes scoped to this school, preserving SBMC.
4. The previously shared passwordless link expires November 17. Refresh access
   before sending the final review invitation; it was not renewed in this audit.

### Requirement Coverage and Remaining Verification

Compared incoming emails dated September 30, October 17, October 20, October 29,
November 2, November 11 and November 14 with outgoing commitments on October 28,
November 3 and November 10. November 14 is the controlling calendar/party scope.

| Requirement | Evidence / remaining work |
| --- | --- |
| Calendar individual bookings and empty sessions | Creation and reservation move/save passed on demo. Fresh hosted cancellation/refund and conflict-path acceptance checks remain. |
| Recurring updates, affected-booking review and emails | Creation, multi-occurrence time update, reservation movement and actual update-email delivery passed. One-occurrence detachment and collision blocking have automated/local evidence but were not repeated end-to-end on demo in this audit. |
| Paid party package/count/price edits and updated payment request | Released implementation exists; hosted package/time setup blocks a representative acceptance exercise. Do not mark hosted acceptance complete. |
| Google/Outlook/Apple calendar choices | Shared provider-choice implementation exists; a fresh hosted confirmation-page provider-link check remains. |
| Individual animal/color photos | Catalog variant images are supported. Actual replacement photos remain Jasmine's input; no new images were supplied in this audit. |
| Confirmation email and customer selection link | Fresh hosted booking delivered and its selection link saved successfully. |
| Studio Prep notes, contact details, Hide Prepared, no Still to Pull | Hosted checks above passed; selected-week printing and physical tablet behavior need their own acceptance checks. |
| Upcoming Wix bookings imported | Not completed. Obtain/review export, map payments/balances and reconcile counts before import/cutover. Do not import card credentials. |
| Original party rules | Recheck the configured A/B prices, location-specific capacities, deposits, two extra guests, age/observer rules, estimated guest range and NY private-studio inquiry/approval flow after completing party setup. |
| Design guide, later guest selections and seven-day reminders | Guide is present (October 22 upload); reminder/selection services exist. Final guide/templates and production reminder activation/verification remain. Automatic copied-booking reminders are deliberately excluded in demo. |
| Per-location staff access and tablet support | Automated/local evidence exists; this hosted audit used an all-access admin on desktop Chrome, not a location-limited login or physical Android tablet. |

Not every earlier idea is an outstanding launch requirement: the accepted Studio
Prep workflow superseded the proposed Notion integration; credits, gift cards,
promo codes and expanded reporting were explicitly deferred in the October 28
email. Square terminal/refund code has test-environment evidence, but physical
terminal acceptance needs the connected live account/device and an agreed small
real charge/refund. Do not equate sandbox coverage with physical-device testing.

### Outstanding Inputs From Jasmine

- Upcoming Wix bookings export, including customer/participant details, selections,
  deposits, payments and outstanding balances; arrange secure transfer.
- Labeled animal/color photos and the latest design-guide PDF if revised.
- Email templates and the trigger/timing for each. As previously agreed, final
  template copy need not block the other launch preparation.
- Send customer emails from Pontora or her own domain/provider; confirm desired
  sender address. Never request email or Square passwords by email.
- Final review feedback and launch date, avoiding Thanksgiving week; connect
  Square through Settings and arrange the physical-terminal charge/refund check.

Already answered: Wix is the current platform, Wix access has been supplied,
Square uses one account across locations with standalone Terminals, and Jasmine
reported the customer flow worked on her tablet. Do not ask these again.

This audit changed documentation and synthetic demo records only. Existing CI
and regression results still apply to the unchanged application source; they do
not erase the hosted configuration/entry-path gaps above.

## November 16 Regression Corrections (Local, Unpushed)

- Resolved all seven failures from the setup-spacing regression: updated obsolete
  preparation disclosure/summary assertions and incomplete shared-template context;
  recurring tests now exercise live preflight and disabled-save conflict responses.
- Disabled participant controls now describe readiness rather than advertise a
  preparation action. Added viewer/completed-state checks for disabled controls
  and rejected direct writes. Stale series reviews still cannot write or email.
- All 133 tests in the seven affected modules passed. No scheduling/payment
  service changes. Fresh full regression logs and revision/fingerprint status:
  `/private/tmp/pontora-regression-20261116-corrections/`. Full result pending.

## November 16 Setup Spacing (Local, Unpushed)

- Removed the general Parties instruction banner and reduced header spacing;
  retained package-specific publication warnings.
- Workshop add/edit surfaces now match the 736px session editor width.
- Recurring-session Starts and Duration use equal-width grid columns.
- Verification: 87 targeted party-package and recurring-editor tests passed.
  Chrome desktop Parties and workshop checks completed; workshop responsive
  widths checked at 768x1024, 1024x768 and 390x844 with no page overflow.
  Recurring field sizing was reviewed in CSS; available local sample sessions
  were standalone, so that specific visual check remains pending. Physical
  Android verification and a full-suite check of this working tree are pending.

## November 16 Compact Prep and Reservation Entry (Local, Unpushed)

- Replaced calendar-cancel icons with trash icons in calendar session/customer
  actions and lesson cancellation controls. Accessible cancellation labels and
  confirmation/refund behavior are unchanged; these are not hard-delete actions.
- Studio Prep contact headers are compact, with staff alongside contact details
  when space permits. Party booking and party-package setup forms have tighter
  spacing while preserving touch targets and responsive field grouping.
- Workshop Prep now contains a collapsed reservation-details and participants
  disclosure instead of the aggregate selections summary. Both tabs share one
  live editor; moving it between tabs avoids duplicate form IDs and preserves
  unsaved fields. Inline saves refresh the preparation content without losing it.
- Calendar and Reservations New > Reservation load the first permitted workshop
  immediately. The top workshop selector reloads the full form for another
  workshop using the existing protected endpoints and location scope.
- Verification: 261 targeted backend tests and 45 JavaScript tests passed;
  `git diff --check` passed. Includes the corrected reservation-list test that
  failed in the prior background regression. No new full suite or push.
- Manual Chrome checks: both reservation entry points, changing workshop/session
  lists, single-copy tab switching, participant inline Save from Prep, compact
  party/package forms, staff editing and trash icons. Desktop plus 768x1024,
  1024x768 and 390x844 responsive checks; physical Android/virtual-keyboard
  verification remains pending.

## November 16 Recurring Session Editor (Local, Unpushed)

- Calendar and Setup reuse one recurring-session editor and the existing atomic
  session-change service. Scope is one occurrence (detaches its series ID) or
  this and following future occurrences with the same explicit series ID.
  Past, canceled, detached and unrelated sessions are excluded.
- Start time, duration and capacity refresh the affected-session list before Save.
  All detected conflicts are listed, with a count; Save is disabled and the server
  rejects the whole batch. No inline conflict resolution or message-preview UI.
  Signed reviews, stale-booking checks, authorization and retry protection remain.
- Existing reservation-update emails and payment evidence are retained. The
  notification toggle defaults on. Notifications still use the existing
  per-reservation outbox, not a new combined multi-date email format.
- Verification: 100 targeted backend tests across recurring editor, workshop
  schedules, session changes and calendar actions; 16 targeted JavaScript tests
  passed. `git diff --check` passed. No full regression or push in this iteration.
- Chrome manually checked Setup and Calendar, live scope switching, conflict
  blocking/recovery and notification-toggle revalidation. Desktop, 768x1024,
  1024x768 and 390x844 responsive layouts inspected; physical Android testing
  remains pending. Temporary local conflict fixture removed; no existing
  customer reservations changed during browser verification.
- Manual check: open a recurring session from Calendar > Edit or Setup >
  Workshop > session edit. Select one/following; change time, duration or seats.
  Verify the impact list updates without saving. Reduce seats below bookings or
  overlap an occupied room: Save must stay disabled. Resolve separately, reopen,
  and save. For one occurrence, reopen it and confirm it is now standalone.

## November 16 Calendar Editors (Local, Unpushed)

- Empty-calendar-slot menu now offers Session only; toolbar New retains Session
  and Reservation. Existing session Add booking remains unchanged. New Session
  and workshop Setup forms have a shared white editor surface. Desktop Chrome
  inspected all three changes; 22 calendar JavaScript and 91 setup/schedule tests
  passed. Physical tablet checks remain pending.
- Full regression requested after this batch, detached with bounded caffeinate,
  revision/fingerprint, individual logs and exit status under
  `/private/tmp/pontora-regression-20261116-final/`. Status is pending until
  explicitly checked. Previous calendar-actions-final run exited -15 (interrupted),
  not a passing release check. No push authorized by this iteration.
- Reservation session choices now disable any destination with fewer available
  seats than the entered group size, including changes to quantity and week.
  Uses the existing capacity data excluding this reservation's current claim;
  server-side capacity/concurrency checks are unchanged. Shared by Add/Edit
  Reservation in calendar and standalone screens. 32 booking-edit backend tests
  and 3 picker JavaScript tests passed. Chrome verified 3 seats disables the
  2-open session, reducing to 2 enables it, and restoring 3 disables it again.
  No booking saved during verification. No full suite or push.
- Live session impact review: editing date/time, duration or capacity now refreshes
  the affected-booking summary through the existing read-only preflight. Its signed
  review token permits one explicit Save; the server still checks the booking
  revision, conflicts and exact submitted values. No automatic writes or emails.
  Removed the "Not saved yet" message. Calendar and standalone session editors
  reuse the same summary partial and preflight script; cancellation is unchanged.
  42 targeted session backend tests and 12 JavaScript tests passed, including
  preview-to-save, retries, altered values, stale responses and conflict handling.
  Desktop Chrome verified duration 100 -> 110 updates 11:55 AM -> 12:05 PM live,
  with customer emails and no Save click. Canceled browser check without changing
  the booking. This revision's tablet/phone checks remain pending; no push.
- Session review: replaced the shaded contact table with the shared compact
  customer list (name, email, seats); phone numbers removed from this form.
  Availability checks now ignore identical input/change events so blur cannot
  restart validation during a Save click. Review explicitly says not saved yet.
  Expired login/permission responses are distinguished from uncertain saves.
  41 session-change backend tests and 11 editor/preflight JavaScript tests passed.
  Desktop Chrome review and successful unchanged-details save verified locally;
  no customer times or payments changed. Intermittent uncertain-save report was
  not reproduced; do not claim that issue fully resolved. Responsive/physical
  device checks for this specific revision remain pending. No push/full suite.
- Pricing presentation: customer workshop selection and setup prices explicitly
  say plus tax; shared staff Add/Edit Reservation summaries show per-person base
  price, subtotal, tax, adjustments/net payments when applicable, and actual balance.
  Calendar dialogs and standalone forms use the same summary. Reservation detail
  and customer confirmation show saved subtotal/tax; existing statements and
  checkout already separate them. Legacy quotes without reliable tax evidence
  retain their recorded totals, never today's tax. No price or ledger writes.
  Chrome desktop, phone 390x844, tablet 768x1024/1024x768 checked; seat controls
  update the quote and re-enable Save. Physical Android/keyboard testing pending.
  Targeted staff-workshop, booking-edit, booking-document, deposit and customer
  experience tests passed, plus 26 JavaScript tests. Explicit regressions cover
  saved tax after default-price changes, partial payments, and legacy quotes.
  Full release regression is not claimed for this unpushed iteration.
- Calendar creation menu now offers Session and Reservation only, for both New
  and empty-slot clicks. Removed the unused party-creation configuration query;
  existing party calendar events and creation from Reservations are unchanged.
  Checked Jasmine's November 11/14 emails: party changes were requested within
  reservation details, not explicitly party creation from the calendar.
- Reservation Save timing fix: ignore the duplicate change event fired when an
  already-quoted seat input loses focus. It previously restarted pricing and
  disabled Save during the click; changed quantities and failed-quote retries
  still calculate normally. Added regression assertion for input/quote/blur.
  Phone and seats now share the customer grid row (stacked on phones).
  Browser verified a four-seat save, persisted roster entry and $288.60 amount;
  canceled both temporary verification bookings afterward to restore capacity.
  Checked desktop and 390x844/768x1024/1024x768 Chrome emulation. Physical-device
  checks pending. Targeted reservation backend and 14 JavaScript tests run; no
  full suite or push. Proof: `reservation-phone-seats.jpg` in artifacts.

- Staff reservation availability no longer depends on public request intake or
  choose-designs-at-studio settings. Those settings remain unchanged; staff use
  the existing reserve-now/complete-participants workflow. Publication, native
  reservation capability, catalog, price, capacity and permissions remain gated.
  Reproduced Cozy Creations' missing actions with both public settings disabled;
  verified both Add booking buttons return and intake loads four available seats,
  the $72.15 tax-inclusive quote, and an enabled Save action. No local booking
  saved. 52 targeted staff-booking/calendar tests passed, including new coverage
  for all disabled-public-setting combinations and existing capacity concurrency,
  retry, role and past-session protections. No full suite or push.
  Proof: `cozy-booking-access.jpg` in the verification artifact folder.

- New session follow-up: date/time, Duration and Seats share the Edit session's
  three-column proportions; mobile wraps date/time above the numeric inputs.
  Calendar and Setup use the same field order and compact native Seats input.
  Publish and Save as draft now include the requested explanatory text in an
  accessible radio group. 21 targeted calendar tests and four session-control
  JavaScript tests passed. Checked Setup desktop and Calendar desktop, 390x844,
  768x1024 and 1024x768 Chrome emulation; changed seats and selected draft without
  saving test data. Physical Android checks pending. Not pushed; no full suite.
  Proof: `new-session-three-fields.jpg` in the verification artifact folder.

- New session now shares the combined date/time picker with Edit session, with
  Duration on the same row in both Calendar and Setup. Removed conflicting
  calendar-only grid rules. Recurrence still uses the existing schedule writer;
  submitted wall times are interpreted in the workshop location's timezone.
  Previously open split-date forms remain accepted. Audited other split controls:
  recurring date ranges, teacher availability, lesson series/rescheduling and
  make-up dates remain unchanged; party forms already use combined date/time.
- Reservation participant edits now explicitly say when a price review has not
  been saved and label its final action Confirm changes. The session picker opens
  on the currently selected booking's week instead of concealing its selection.
  Verified review/confirm/retry behavior for standalone and calendar requests;
  the user's local reservation was not changed during inspection.
- Verification: 81 targeted backend tests and 22 targeted JavaScript tests passed;
  diff whitespace check clean. Manually checked shared creation controls from
  Setup and Calendar, picker open/close and recurrence controls in Chrome desktop,
  390x844 phone, 768x1024 and 1024x768 tablet emulation. Physical Android/keyboard
  checks remain pending. No full-suite run, push or deployment for this iteration.
  Proof: `new-session-compact.jpg` in the verification artifact folder.

- Picker sizing correction: removed the session-only in-flow expansion. Dialog
  pickers reuse the standard 320px dropdown, attached inside the modal top layer
  with viewport-bounded positioning. Editor field sizing no longer stretches the
  picker inputs. 17 targeted picker/editor JavaScript tests passed; visually checked
  desktop, phone and tablet portrait, including the reachable Close control.
  No full regression or push. Proof: `session-standard-picker.jpg`.

- Compact single-row session controls supersede the split Date/Starts layout:
  reuse the existing date/time picker with small Duration and Capacity number
  inputs. Calendar and Setup share the three-column row; phones place the date/time
  above the two numeric fields. Removed the redundant split-date implementation.
  Existing picker now supports idempotent mounting for loaded session forms; its
  popup stays in the dialog flow so time/footer controls remain reachable.
  Verified date/time changes trigger availability checks before Save is enabled.
  41 targeted session tests and 22 related JavaScript tests passed; desktop,
  768x1024/1024x768 and 390x844 Chrome emulation checked. Physical-device checks
  pending. No full regression, data changes, push or deployment.
  Local proof: `session-single-row.jpg` in the verification artifact folder.

- Session edit alignment/customer follow-up: shared field grid now aligns Starts
  and Duration at matching 44px heights with tighter spacing. Customer rows show
  name, email, optional phone and a right-aligned seat count. Uses the existing
  authorized, preloaded customer records; no extra queries or notification changes.
  Calendar-specific duplicate layout rules removed; Setup shares the same layout.
  Targeted verification: 41 session-change tests and four field/preflight JavaScript
  tests passed. Customer rendering tests cover both standalone and dialog requests,
  including escaping. Chrome desktop, tablet 768x1024/1024x768 and phone 390x844
  visually checked; physical Android remains pending. No full regression or push.
  Local proof: `session-editor-contacts.jpg` in the verification artifact folder.

- Compact typography follow-up: shared booking-admin/editor text is 13px, calendar
  headings and metrics reduced, and reservation-row View/Edit/Cancel are icon-only
  with accessible names/tooltips and 44x44 targets. Reservations list View uses the
  same icon sizing. Cancellation remains cancellation, not permanent deletion.
  Confirmed the workshop default is $65 BEFORE tax: the configured 11% produces
  $72.15 per seat and $216.45 for three. No prices or existing bookings changed.
  Setup and Reservations reuse the shared editors. Manual Setup verification caught
  and fixed an existing Flatpickr alternate field left behind by the split date/time
  editor; its picker is now destroyed before replacing the control.
  Targeted checks: 181 backend tests and 46 JavaScript tests passed; focused coverage
  is 97.14% for views_booking_edits and 94.12% for views_session_changes. These address
  the preceding full run's two module-floor failures (application tests and overall
  coverage had passed). No full run started for this iteration per owner instruction;
  the final batch still requires full-suite verification before release.
  Chrome desktop, 768x1024 and 1024x768 tablet emulation, and 390x844 phone reviewed;
  row actions and reservation edit exercised, standalone Setup/Reservations editors
  checked. Physical Android, virtual keyboard, and printing remain unverified.
  Screenshot: `compact-booking-actions.jpg` in the local verification artifact folder.
  No push or deployment.

- Follow-up correction supersedes the overflow menus below: no three-dot menus in
  the session popup. Print is a direct header icon; reservation View/Edit/Cancel
  are visible buttons and session cancellation is a direct footer action.
  The owner confirmed past sessions must remain closed to new reservations.
  Their booking controls now remain visible, disabled, with a started/canceled
  explanation. Noneditable reservations retain disabled Edit and the domain reason.
  Verified the exact November 14 session (four Edit controls, zero menus), plus
  active Edit on an upcoming booking. Chrome desktop, phone 390x844, tablets
  768x1024 and 1024x768 checked; physical Android remains unverified.
  64 backend and 22 calendar JavaScript tests passed. Prior full regression stopped
  deliberately with -15 before editing; replacement full run is pending under
  `calendar-direct-actions-20261116/status.json`. No push or deployment.
- Latest owner-requested layout restores the wide blue Add booking beside Edit,
  and the dashed available-seats action beneath the roster. Both reuse the same
  reservation editor; full-session and permission guards remain. Print is now a
  direct header icon; the session menu retains cancellation only. Payment reminders
  remain excluded. Chrome checks: desktop, 390x844, 768x1024, 1024x768; both booking
  controls exercised. 29 targeted JavaScript tests passed. Actual-device printing
  and Android remain unverified. Prior full run deliberately stopped with -15
  before these edits; replacement: `calendar-actions-final-20261116/status.json`.
- New menu separates Session, Reservation and Party. Empty timed-cell selection
  uses the same choices and temporarily highlights the selected slot. This
  supersedes the earlier restriction on calendar recurring-session creation.
- Setup and Calendar use the same single/repeating session editor. Setup locks
  the workshop; Calendar permits selecting an authorized workshop. The existing
  schedule writer remains authoritative. New session creation uses a signed,
  actor/workshop-bound retry token for one-step creation; conflict checks and
  transaction locks remain in the shared writer.
- Single-session edits have date/time fields and default-on customer email
  notification. Read-only availability checks disable Save until resolved. The
  transactional save repeats validation. Same-workshop overlaps with an unassigned
  room are also rejected; distinct explicit rooms remain independent.
- Reservation intake/edit uses weekly session choices and server-calculated
  balances. No card collection, customer search or SMS consent was added.
  Existing payment evidence, confirmation delivery and booking writers are reused.
- Compact session roster has per-customer action menus and the available-seat
  reservation action below the roster. Party creation reuses the existing form.
- Focused verification: the final repeat passed all 143 Python tests after title
  and date-input hardening. 33 JavaScript tests passed, including
  availability failures/stale responses and unresolved balance blocking.
- Chrome manual checks: desktop, 768x1024 portrait, 1024x768 landscape and
  390x844 phone. Verified creation choices, party entry, roster, conflict error,
  disabled Save and re-enabling after correction. No live email/payment was sent.
  Physical Android and virtual-keyboard behavior remain unverified.
- The first `calendar-editors-20261116` run failed five application tests. Updated
  shared-form expectations and the Setup return URL; the affected regression
  files now pass. That earlier run does not verify the current source.
- Follow-up browser review reproduced and fixed the empty-cell popover being
  dismissed by the opening click and action-menu labels wrapping vertically.
  Added seat steppers and notification switch; moved print/cancel into session
  actions and payment-review information into Payments instead of a third card.
  Workshop payment reminders are explicitly excluded by the owner. Existing party
  payment requests are unchanged.
- Chrome follow-up: desktop 1470x741, portrait 768x1024, landscape 1024x768,
  phone 390x844. Checked open action menus, seat/balance recalculation, conflicting
  session blocking and correction, repeat fields, and one-click local draft
  creation returning to the calendar. A phone footer gap was found and corrected.
  Synthetic draft added to local workshop 32 on January 25, 2027; no hosted data,
  real payment or external email was used. Physical Android/keyboard is pending.
- Fresh full regression is tracked in `calendar-mock-review-20261116/status.json`
  with revision/fingerprint and sequential database stages. It remains pending
  until checked. No push or production promotion. Recurring-edit redesign remains
  intentionally outside this batch, awaiting the next design.

## November 15 Workshop Schedule Creation (Local, Unpushed)

- Supersedes the calendar scope UI described in the two entries below. Add workshop
  now includes optional One session / Repeating sessions scheduling. The first date
  determines the weekday; repeat every N weeks (1-26) through an explicit end date,
  within the existing 180-day creation window. No daily/monthly/perpetual scheduler.
- Workshop and initial sessions save atomically using the existing recurrence and
  availability validation. Existing workshop publication remains a deliberate step.
- Migration 0061 adds a nullable series UUID to sessions. No existing sessions are
  automatically grouped. Recurring creation in Setup assigns one UUID to its batch.
- Calendar edit/cancel reuses This session / This and following sessions for linked
  sessions only. No date/day/current-time filter reconstruction and no recurrence
  creation link in calendar intake. Booking creation and single cancellation remain.
- Signed review binds the seed and series identity; stale membership/booking/payment
  evidence cannot partially apply changes. Existing booking, refund and notification
  services remain authoritative. Cancel retries are safe after the seed is canceled.
- 144 targeted Python tests passed, including additive migration preservation,
  invalid parent forms, atomic conflicts, permission checks, refunds, unchanged
  prices and automatic rescheduling outbox messages. 14 admin JavaScript tests passed.
- Chrome manual checks: desktop 1470x797, phone 390x844, tablet 768x1024 and 1024x768.
  Created local draft workshop 32, sessions Jan 4/11/18 2027 at 10 AM; moved only
  Jan 11/18 to 11 AM from the calendar review. Verified return to calendar, first
  session unchanged, mode-dependent fields, 44px controls and no sideways overflow.
  Physical Android, virtual keyboard and real inbox delivery remain unverified.
- Previous shared-selects run passed application tests; migration stage intentionally
  stopped with exit -15 before implementation. Replacement full suite is pending in
  artifact `workshop-series-20261115/status.json`. No push or production promotion.

## November 15 Shared Form Alignment (Local, Unpushed)

- One shared select stylesheet loaded by dashboard, booking, customer enrollment,
  public experience and Django admin base styles; embedded lead forms and the
  standalone demo also include it. Native single-select arrows are inset 12px,
  with 36px text clearance. Multi-select/listbox behavior remains native, with a
  forced-colors fallback. Enhanced admin Select2 arrow spacing is also normalized.
- Fixed workshop checkbox height/alignment and full-width label layout. Asset
  versions refreshed to prevent old cached styles masking these changes.
- Add recurring sessions is on the saved workshop detail page next to Add session;
  the existing successful Add workshop redirect already leads there.
- 51 focused style-loading/calendar tests passed. Chrome manual checks covered
  Add workshop controls at desktop, phone 390x844 and tablets 768x1024/1024x768,
  including dropdown selection, checkbox label and the recurring Setup entry.
  Not every application page or enhanced admin control was manually inspected.
- Shared styling affects SBMC/enrollment visually; no workflow/data changes.
  Full combined regression pending in `shared-selects-20261115/status.json`.

## November 15 Calendar Scope Cleanup (Local, Unpushed)

- Recurring creation now starts in Setup > workshop > Add recurring sessions,
  reusing the existing form and service. Calendar intake no longer links to it.
- Edit and cancellation dialogs reuse the existing segmented-control styling for
  This session / Multiple sessions. Switching scope retains the selected session
  and action; cancellation never links to editing or recurring creation.
- No change to recurrence frequencies, selection rules, signed review, pricing,
  refunds, notifications or school permissions. Setup entry is capability-gated;
  existing enrollment/SBMC configurations retain their defaults.
- Focused calendar/session/bulk tests: 81 passed. Chrome checked at desktop
  1470x797, tablet 768x1024 and 1024x768, phone 390x844; scope targets are 44px.
  No customer data changed during UI checks. Physical Android remains unverified.
- Full regression in `calendar-scope-20261115/status.json` was intentionally
  stopped for the follow-up shared-style request (exit -15, no reported assertion
  failures). The combined replacement run is recorded above.
  Do not attribute the preceding release's passing full run to this new change.
- Prior release fdb687e passed GitHub CI 43686606628 and deployed successfully to
  demo web and maintenance. Production was not promoted.

## November 14 Recurring Schedule Batch (Demo Release)

- Re-read Jasmine's November 11 and 14 emails and the October 28 meeting recap.
  Requirements audit is saved in visualization artifact `jasmine-requirements-audit-20261114.json`.
  The agreed behavior is reviewed whole-session/bulk moves with automatic update
  emails; cancellation communication is staff-controlled, with a personal message.
- Repeat weekly or every two weeks within a finite 180-day date window. New sessions
  publish automatically. Existing room, lesson, private-party and capacity checks
  are reused. No perpetual recurrence worker or competing reservation writer.
- Change/cancel matching future sessions by workshop/location, day, current start
  time and date window. Preview lists each session, affected bookings and phones.
  A moved individual exception at another time is not silently included. Duration,
  room, agreed prices and payment evidence are preserved by bulk time changes.
- Reuses the single-session writer, signed reviews, profile/school/order locks and
  outbox. Conflicts, stale booking/payment evidence, pending activity and retries
  cannot partially apply a batch. Cancellations offer both refund choices; refunds
  remain approved requests until the existing provider/recovery path confirms them.
- Cancellation emails now require staff to choose Email customers. Optional personal
  message is separate from the internal note. Move notices remain automatic when
  delivery is configured/eligible; no test-recipient allowlist was introduced.
- Party confirmations now reuse workshop Google/Outlook/ICS controls and export code.
  Exports use current reservation times and exclude private links, contacts and notes.
- Catalog photo policy now independently controls variant photos and tint fallback.
  Plushie's config allows an exact uploaded color photo, otherwise the default image,
  without synthetic tinting. Other schools retain their existing defaults. Actual
  replacement photos remain an input from Jasmine; none were invented or uploaded.
- Self-review/manual fixes: empty-session editors also expose recurring/bulk links;
  repeat-from-session starts the following week; contextual cancellation retains the
  selected session; radio/checkbox labels reuse existing aligned controls; dialog
  focus no longer scrolls the heading out of view on initial load.
- Focused verification: 127 backend tests and 53 JS tests passed; all 25 recurring
  schedule tests then passed after the final date-specific conflict messages/retry
  guard (these runs overlap). New shared module combined statement/branch coverage
  before that final guard was 95.06%; full-batch coverage remains pending below.
- Chrome manual verification: desktop 1470x797, tablet 768x1024 and 1024x768,
  phone 390x844. Created two local weekly sessions, added a synthetic customer,
  moved both together, verified calendar stayed open, unchanged $144.30 balance and
  revised-time outbox content. Cancellation preview/Cancel preserved the bookings.
  No sideways dialog overflow; phone buttons and checkbox/radio labels are 44px.
  Party calendar menu checked on landscape tablet and phone (44px links).
  Physical Android/virtual keyboard, real inbox delivery and live Square remain
  separate checks; browser emulation is not actual-device evidence.
- Local review data: Pasadena, Nov 30 and Dec 7 at 11 AM, eight places each.
  Nov 30 contains "Recurring schedule review", two participants, synthetic phone,
  example.invalid email. These are local-only and no customer email was sent.
- Full-batch regression passed November 14 at 10:40 PM Pacific: 6,221 application
  tests (three skipped), 26 migration tests, 185 JavaScript tests, migration drift,
  97.95% combined statement/branch coverage and every measured module above 90%.
  Artifact `bulk-recurring-20261114/status.json` records unchanged fingerprint
  `389cfe67f7c13ce688882d32875e0f8fcd7c08c48f7c88e7b574abf037134214`.
  Only release documentation changed after that verified snapshot. User approved
  the main/demo release; GitHub CI and automatic demo web/maintenance deployment
  verification follow the push. Production approval/promotion remains separate.
- Remaining launch inputs/checks: Jasmine's optional replacement photos/templates,
  Wix placement/theme review and approved upcoming-booking import, launch decisions,
  real Square connection/small-charge verification. Hosted demo inbox/link checks
  and new admin-flow acceptance follow deployment; do not claim them completed locally.

## November 14 Whole-Session Changes (Included In Demo Release Above)

- Calendar session Edit now reviews all affected customers before changing time,
  duration or room. Confirmation updates the session and its reservations together;
  agreed quotes, payments, participant selections and preparation evidence remain.
- Cancel session offers refund/no-refund when money was collected, with an optional
  note. Unpaid sessions do not show irrelevant payment choices. Cancellation hides
  the session, releases reservations and keeps historical booking/payment records.
  Refunds use the existing approval/recovery worker, never a new payment service.
  External payments cannot silently be marked refunded. Approved means requested,
  not provider-confirmed completion.
- Signed impact review detects changed customers, counts, payments, capacity and
  reservations. Existing profile/school/order locks serialize writes. Duplicate
  confirmation is idempotent; failure on any reservation rolls back the operation.
  Conflicting rooms, insufficient capacity, pending checkout/refund, consumed
  materials, completed reservations, in-flight email and stale review are blocked.
- Schedule/cancellation email uses the existing outbox, environment restrictions and
  delivery worker. Superseded pending notices are replaced; the confirmation sweep
  does not send a duplicate after a move. Local simulated-email notices are hidden
  in the review; hosted bookings without delivery eligibility retain a concise notice.
- Review cleanup: affected customer name, phone and participant count; no repeated
  status/email/payment detail for moves. Paid cancellations retain payment amounts.
  Only changed times/rooms are summarized. Cancellation reuses the established red
  confirmation button, and unpaid cancellation omits irrelevant refund wording.
  No email transport or eligibility policy was changed by this UI cleanup.
- Scoped to native workshop reservations, excluding camps. Existing enrollment,
  lesson and SBMC defaults remain unchanged. No customer-name branches. Migration
  0060 adds nullable Session.canceled_at; old sessions remain unchanged.
- Verification: 193 targeted backend tests passed, followed by 99 final session,
  calendar and school-workflow tests; these runs overlap. New migration upgrade/
  rollback test passed; migration drift check passed. All 184 JavaScript tests
  passed (coverage gates passed). New module statement/branch coverage: 97.38%.
- Manual Chrome: desktop 1440x900, phone 390x844, tablet 768x1024 and 1024x768.
  Created two synthetic local bookings, moved them together, checked unchanged
  amounts, canceled the session, verified it disappeared and retained canceled
  reservation history. Phone review overflow was found and fixed; final dialog
  scrollWidth equals clientWidth, and input/button targets are at least 44px.
  Physical Android, virtual keyboard and printing remain unverified.
- Follow-up verification: 53 session/calendar backend tests and 29 calendar JS tests
  passed. Seven new cases cover contact rendering, payment-column relevance,
  real versus local email notices and duration/room-only changes. Chrome desktop
  1440x900, phone 390x844, tablets 768x1024 and 1024x768 inspected; populated and
  missing phone values checked, Cancel/Keep session left bookings unchanged.
  Phone dialog had no horizontal overflow; action targets were at least 44px high.
- Prior full run `session-changes-20261114` was intentionally interrupted before
  these edits: 4,279 tests passed, no test failures, exit 2 from KeyboardInterrupt.
  It is not a completed regression and is not release evidence for this version.
- Replacement full regression `session-review-compact-20261114` PASSED: 6,190
  application tests (3 skipped), 26 migration tests, and JavaScript/coverage gates.
  Exit 0; source unchanged, fingerprint
  `19f0269d35fd80b9c1a9dea207fc55aa29e8136c2f0c6ab1064c66c2b03071d9`.
  This baseline does not verify the newer recurring batch above.

## November 14 Calendar And Paid Party Release

- Approved for main/demo; production promotion is NOT approved. Includes the
  calendar intake/individual booking work, paid-party amendments, compact review,
  cancellation/UI consistency and Chrome checkout fixes recorded below.
- Final local regression `party-review-clarity-20261114` PASSED: 6,154 application
  tests (3 skipped), 25 migration tests and 183 JavaScript tests. Combined Python
  statement/branch coverage 97.99%; aggregate and every-module gates passed.
  No migration drift. Runner exit 0, source unchanged throughout.
- Tested base revision `133f1ac63e259bfd9d91e195b10ae325b4be31ac`, working-tree
  fingerprint `dd6659cccb713132def0a38af4c8401ad18cb994cd7a92e6381b7a450a4c26c0`.
  This release-status documentation is the only subsequent change before commit.
- Pushed commit `a87f820941131d35549af5bdb600937c71def9cf` to main. GitHub run
  `43675825169` PASSED. Render demo web and maintenance automatically deployed that
  exact revision after CI; web deploy took 1m19s. Production remains manual at
  `6ebf7fe`; no production deployment was performed.
- Hosted Chrome checks: booking picker/party intake, calendar customer roster,
  refund/no-refund cancellation form without submission, empty session creation,
  staff booking into that session, same-calendar return and correct balance.
  Tablet 768x1024 and 1024x768, phone 390x844 and desktop were inspected.
- Found and corrected an existing Pasadena demo configuration mismatch:
  `allow_deferred_selections` was false, preventing calendar customer intake.
  Enabled its existing "Allow participants to choose designs at the studio"
  setting without changing price/tax/payment terms or production. Other location
  configurations were not changed; review those before activating their intake.
- Left a synthetic demo session on Nov 22, 10 AM-noon, Pasadena, 12 seats, with
  one "Release verification Nov 14" booking (one participant, $72.15 due), email
  ketan@mypontora.com, reservation `758e840f-f368-42b0-bad6-7f245bcb0e54`.
  No card charge or refund was made. Inbox receipt was not independently verified.
  Existing upcoming demo slots had expired; this new session provides review data.
- Next: whole workshop-session move/cancel, affected-customer review and automatic
  notifications. Whole-session cancellation must offer both refund and no-refund
  choices; external payments still require a separate provider refund. Recurring
  schedule changes follow this shared operation, not a competing implementation.

## November 14 Party Review Clarity (Released To Demo)

- Paid-party review now shows only Total and Balance due by default. The optional
  Price breakdown retains tax, payments, refunds and existing ledger adjustments;
  unchanged totals are not repeated. Changed time/room and excess-payment warnings
  remain visible. No pricing, payment, refund or school-policy rules were changed.
- Calendar parties no longer label every hold as Reserved. Unconfirmed bookings
  show their actual state and a disabled Edit icon with a visible explanation;
  the existing View action leads to payment verification. Confirmed party edits
  remain available. No per-reservation provider call or new permission was added.
- The reported 7-person Nov 24 local party is an expired hold with an unresolved
  Oct 29 test checkout, not a confirmed booking. Its payment state was not forced,
  its quote was not changed, and editing safeguards remain in place.
- Verified the reported quote: 885.00 subtotal + 97.35 saved/configured tax =
  982.35 total; less 150.00 received = 832.35 due. Tests cover tax rounding, package
  changes, included/excess participants, credits/refund reductions, retry and
  concurrent-write protection, and immutable payment evidence.
- 301 focused backend tests passed (including SBMC workflows); 29 calendar/editor
  JavaScript tests passed. Manual desktop Chrome checks: 1440x900, 390x844,
  768x1024 and 1024x768, including disclosure interaction, excess warning, pending
  state, action sizing, and a synthetic calendar save from 3 to 4 participants.
  No horizontal overflow; tablet/phone actions measured 44px. Physical Android,
  virtual keyboard and printing remain unverified. Browser inspection caught stale
  assets; existing stylesheet/script versioning was updated and rechecked.
- Prior run `paid-party-amendments-20261114` passed 6,144 application tests (3
  skipped) but failed migrations after repeated reuse exhausted PostgreSQL's
  dropped-column slots in the disposable test DB. Rebuilding that same test DB
  resolved the problem: all 25 migration tests passed in 530.83s. Neither hosted
  data nor the local demo DB was rebuilt.
- New full regression PASSED in `party-review-clarity-20261114/status.json`
  under the task visualization workspace. The runner refreshes the existing
  disposable test database before migrations, records revision/fingerprint and
  exit status, and uses bounded idle-sleep protection. See the release entry above.

## November 14 Paid Party Amendments (Released To Demo)

- The existing Edit booking form now supports package changes, participant count
  and an optional signed price adjustment. It works both on the reservation and
  in the existing calendar dialog; no separate billing/editor flow was introduced.
- Same-package edits use the saved agreed package terms. Changing packages uses
  the selected published package's current terms, retaining any explicitly saved
  price adjustment. New adjustments are incremental and applied before package
  tax; custom parties without a package retain their agreed flat total plus the
  adjustment, with no guessed tax or per-person rate.
- Commercial changes require review even when the price stays unchanged. Room,
  time, package capacity, materials, permissions, stale previews and unsettled
  payments/refunds remain guarded. Guest removal preserves the chosen survivors,
  their frozen material recipes and preparation marks. Existing payment/refund
  entries are never rewritten; an excess payment is displayed, not auto-refunded.
- Existing statement/receipt and Email actions use the revised quote and balance.
  Payment-request templates reject stale amounts. Sending an updated request is
  explicit, not an automatic email on every edit. Account-less offline orders
  cannot offer an online payment button; statement attachments remain available.
- No migration, school configuration change, production activation or push. Shared
  enrollment/SBMC/Stripe/subscription logic was not changed. The package quote
  helper's optional adjustment defaults to zero for existing callers.
- Previous full run `calendar-intake-simplification-20261114` was deliberately
  interrupted before edits: 5,035 passed and one failed, exit 2, source unchanged.
  The failure was the old staff-estimate persistence expectation, corrected to
  match the approved removal (customer estimates remain supported). It is not a
  passing release run.
- Final focused verification: **508 backend tests passed**, including 27 new
  paid-party cases and the SBMC workflow suite; **28 calendar/editor JavaScript
  tests passed**. Paid-party tests cover immutable payments, retries, concurrent
  writers, quote drift, credits/refunds, excess payments, guest/material retention,
  stale payment emails and school/location/role scoping. Browser checks covered
  1440x900, 390x844, 768x1024 and 1024x768 in desktop Chrome, including real local
  save/cancel, capacity rejection, calendar return and statement-email capture.
  Tablet editor actions/inputs measured 44px high; no horizontal overflow.
  Physical Android, virtual keyboard, hardware payments and printing remain pending.
- Self-review retained the existing transaction/lock and retry protection, kept
  contact-only corrections independent of capacity revalidation, and verified
  price adjustments do not absorb prior ledger credits or refund reductions.
  Focused combined statement/branch coverage: shared booking edits **96.91%**,
  party amendment helper **90.76%**. `git diff --check` passed.
- Full regression `paid-party-amendments-20261114/status.json` passed application
  tests but failed on the repeatedly reused migration-test database. See the
  Party Review Clarity entry above for the successful fresh-DB migration rerun
  and the superseding full regression. This is not a passing release run.
- Review steps: [Paid party amendments](calendar-checkout-testing.md#paid-party-amendments).
  Next implementation priority remains whole-session move/cancel with affected-
  customer review and notifications, followed by recurring/bulk schedule changes.

## November 14 Staff Intake Simplification (Released To Demo)

- Staff party intake has one numeric participant count, no estimate field and no
  summary sidebar. The unused staff-summary script and its test were removed.
  Customer inquiry estimates and customer package summaries remain unchanged.
- New sessions created through calendar intake publish automatically, with or
  without a customer. The publication checkbox is removed. Existing draft records,
  Setup's draft workflow, public intake eligibility and Close to new bookings are
  unchanged. No migration or school-specific conditional was added.
- The prior `calendar-ux-20261114` full run FAILED: 6,109 application tests passed,
  three failed, three skipped. Unpaid-form normalization overwrote an explicit
  refund choice, breaking retries and unpaid-refund rejection. Fixed the form to
  default only an omitted choice; explicit choices reach the existing audited
  cancellation service. All three regressions now pass, including concurrent
  cancellation and duplicate-refund protection.
- Focused backend run: 351 passed, including staff parties/workshops, booking
  edits, customer package flows, calendar permissions, cancellation and SBMC.
  A final 76-test rerun also passed after adding the omitted-choice regression
  (overlapping coverage; 352 distinct focused tests across these runs).
  All 182 JavaScript tests and aggregate coverage gates passed. Chrome responsive
  checks covered 1440x900, 768x1024, 1024x768 and 390x844.
  Verified capacity blocking/recovery, single participant field, party submission
  staying on Calendar, and a customer-free session saving as Published. No live
  charge or outbound email was sent. Physical Android/keyboard/printing unverified.
- Full regression INTERRUPTED in `calendar-intake-simplification-20261114/status.json`
  under the task visualization workspace. Exact revision/fingerprint and durable
  logs accompany the detached run. See the newer paid-party record for its failure
  and replacement run. Nothing pushed or deployed.
- Current scenario audit and remaining launch work:
  [Staff intake and scenario audit](calendar-checkout-testing.md#staff-intake-simplification-and-current-scenario-audit).

## November 14 Calendar UX Corrections (Released To Demo)

- One Add booking entry opens workshop or party intake in the same calendar dialog.
  Session, reservation and party saves refresh the calendar without navigating away.
  Custom-party requests retain their existing review requirement and a review link.
- Fixed checkbox/radio alignment, consistent 44px roster actions and compact metrics.
  Customer booking counts are visible at the beginning of calendar event labels.
  Jasmine's November 11 Wix screenshot shows participant occupancy, not a separate
  customer booking count; the count is an added operational improvement.
- Full workshop times warn before customer entry; party times display remaining
  shared-room capacity with a two-query batch read using the existing peak-capacity
  calculation. Server-side locked capacity validation remains authoritative.
- Participant removal choices appear only when reducing the count. Cancellation
  keeps a short confirmation, optional note and refund choices only when paid.
  Payment evidence, refund safeguards and permissions remain unchanged. No new
  customer-specific branches, schema changes or SBMC configuration changes.
- 310 targeted backend checks passed, including SBMC, calendar permissions, party
  booking retries, capacity/concurrency, cancellation and refunds. All 182 JavaScript
  tests passed with aggregate coverage gates. Chrome responsive checks covered
  1440x900, 768x1024, 1024x768 and 390x844 with actual create/edit/cancel actions.
  Physical Android, virtual keyboard and printing remain explicitly pending.
- The preceding `calendar-individual-bookings-20261114` full run finished with
  6,107 application and 25 migration tests passing, but FAILED its module coverage
  gate (booking-edit view 88.68%). Added stale-submit/JSON-save regression coverage;
  focused coverage is now 96.23%. That earlier run is not a release pass.
- That full regression FAILED in `calendar-ux-20261114/status.json`; the three
  cancellation regressions and their fixes are recorded above. Logs, revision,
  fingerprint and bounded sleep prevention accompany it. Do not push until the exact source passes. Demo and
  production remain untouched. Review instructions: [Calendar UX checks](calendar-checkout-testing.md#november-14-calendar-ux-follow-up).

## November 14 Calendar Intake And Individual Edits (Released To Demo)

- Implemented priorities 1 and 2 below. Fixed the lesson-settings Cancel destination
  rather than weakening the navigation test; 85 focused navigation tests passed.
- Empty calendar times create a session with optional customer details. Existing
  session intake fixes its time. Shared session forms, reservation creation,
  participant choices, inventory, payment ledger and notification services remain
  authoritative. No customer-name branches or new school configuration flags.
- Individual workshop bookings support contact/time/count edits; party bookings
  support contact/time edits while preserving their paid quote and duration. Party
  package/count/price amendments remain priority 3, not implicitly completed here.
  Existing individual cancellation is accessible from the calendar roster.
- Count changes require a financial preview using agreed prices, explicit selection
  of removed participants, and confirmation. Surviving participants/materials and
  immutable payment evidence remain intact. No automatic charge/refund or credit.
  Missing legacy price evidence blocks count changes only, not contact/time edits.
- Role/location restrictions, stale booking and destination-session checks,
  payment/refund-in-progress blocks, capacity/room validation, retry protection and
  audit before/after snapshots are covered. Self-review also refreshed the locked
  order before evaluating its quote and removed duplicate standalone edit headings.
- Final targeted run: 376 backend tests passed (including SBMC, customer edits,
  participant selections, payment requests and documents). All 179 JavaScript tests
  passed with coverage gates (99.24% lines, 95.66% branches, 98.37% functions).
  `git diff --check` passed. No new migration.
- Manual Chrome: 1440x900 desktop, 768x1024 tablet portrait, 1024x768 landscape and
  390x844 phone. Created empty and customer-filled sessions, added to an existing
  time, previewed/confirmed count increase, moved an individual booking and canceled
  it without altering the other customer or deleting the session. Checked reachable
  actions and no horizontal dialog overflow. Physical Android/keyboard remain pending.
- That implementation's full-suite verification completed with a coverage failure in
  `calendar-individual-bookings-20261114/status.json` under this task's visualization
  workspace. The detached runner records HEAD, working-tree fingerprint, logs and
  exit status with bounded sleep prevention. See the follow-up correction above;
  this earlier run does not establish release readiness.
- [Local test steps](calendar-checkout-testing.md#individual-booking-edits-november-14).
  Individual reschedule emails remain staff-triggered through the existing Email
  action. Whole-session/bulk updates and their automatic notices remain priorities
  4 and 5. Production remains pinned; no push or hosted change in this pass.

## November 14 Jasmine Requirements Reconciliation (Planning, Not Implemented)

Evidence re-read from the Gmail recap thread: Jasmine's November 11 message
`1a1cbd6e1492f3fc`, November 14 reply `1a1db0c83ce2d572`, and the October 28
meeting recap `1a18573ab29b3bb4`. November 14 supersedes the existing-times-only
calendar restriction below. Paid-party amendments are normal operational scope
we missed, not merely an optional enhancement. No product changes in this audit.

Priority order and acceptance boundaries:

1. Repair the known navigation regression and establish a passing baseline.
   The November 12 cleanup full run FAILED: 6,084 passed, one failed, three
   skipped; migration/coverage/JS stages after application tests did not run.
   Failure: `test_cancel_returns_to_related_section[lesson_settings-lessons]`.
   Inspect intended navigation before changing the test. Targeted passing checks
   do not make this revision releasable.
2. Calendar intake and individual booking management: create sessions with or
   without customers from a selected empty time; add customers to existing times
   without asking them to reselect that time; create/edit/move/cancel individual
   workshop and party bookings. Use contextual dialogs and existing reservation
   details, no added toolbar clutter or hover/right-click-only controls. Include
   customer contact/count edits, participant data and capacity/material handling.
3. Paid-party amendments in reservation details: package upgrade/downgrade,
   participant count, other details and explicit price adjustments; preview tax,
   revised total, payments/refunds and balance. Preserve reservation identity and
   immutable payment evidence; audit revisions and refresh existing payment
   requests/documents. Do not silently refund or create credit for an overpayment.
4. Whole-session edits/moves/cancellation: list affected customers and counts
   before any change affecting reservations; validate rooms/capacity/exclusive
   parties, apply consistent changes, preserve audit/financial records, and remove
   canceled availability from public intake. Closing intake is not cancellation.
5. Recurring creation and bulk changes: explicit location/date range/series scope,
   single-occurrence exceptions, affected sessions/customers/bookings and conflict
   preview; revalidate on confirmation. Confirmed time changes move all selected
   affected bookings and automatically queue updated reservation emails. This is
   not a manual customer-by-customer reschedule. Preserve past/completed records.
6. Finish/verify November 11 requests: actual-recipient confirmation delivery and
   working links; inline Studio Prep staff notes and phone across workshops and
   parties; Google/Outlook/ICS choices including party parity; supplied design/color
   photos with default fallback. Existing implemented features need regression and
   hosted checks, not duplicate implementations. Photo files and final wording
   remain external inputs. Customer-authored notes remain distinct from staff notes.
7. Launch data/site preparation: inspect Wix access and export, rehearse upcoming
   workshop/party import with participant details, payments/refunds/balances and
   source identity; reconcile totals and avoid duplicate reservations/emails.
   Imported bookings must support the same amendments without fabricating provider
   payment evidence. Verify website styling and workshop/party booking links;
   coordinate final data delta and stop duplicate intake at cutover.
8. Release gates: exact-revision full suite/CI and migration checks; SBMC and
   enrollment regressions, role/location isolation; desktop/phone/tablet portrait
   and landscape actions plus Jasmine's actual-device acceptance for new flows.
   Verify demo before separately approved production promotion; configure approved
   sender/templates, live account/location/terminal mapping, webhooks, scheduled
   live-payment recovery and reminders; approved small live charge/refund, rollback
   and monitoring. No production activation inferred from a demo pass.

Required supporting behavior (engineering work, not extra customer questionnaires):
- Retain participant selections, staff notes/assignments, usable customer links and
  correct Studio Prep/print/document/calendar dates after edits. Recompute reminders
  and affected preparation/material requirements without needlessly resetting work.
- Prevent races between public bookings, staff changes and payments. Stale impact
  previews, active/uncertain payments and obsolete checkout amounts must be handled
  before committing; retry safely and expose failed notification delivery.
- Ordinary time moves must not silently adopt today's prices/policies. Explicit
  package/count/price edits show their financial effect, retain collected money and
  flag excess payment. Package changes may alter duration, observers and exclusive
  room use as well as price; check all of them.
- Automatic email is explicitly required for confirmed recurring schedule moves.
  Staff-controlled cancellation messages from October 28 still stand; do not infer
  automatic refunds or automatic cancellation emails from November 14.
- Customer calendar links are add-to-calendar actions, not a promised background
  Google/Outlook synchronization. Updating Pontora does not prove an already saved
  personal calendar event has changed.

Keep previously deferred promo/gift-card/non-expiring-credit systems and customer
self-service rescheduling separate. Do not introduce mandatory drag-and-drop,
calendar synchronization or a new Square invoicing subsystem to satisfy this scope.
Do not promise a launch date until amendment tests, data reconciliation and live
payment checks pass. Track any deliberate deferral with owner/Jasmine agreement.

## November 12 Booking Popup Simplification (Local, Unpushed)

- Checked the preceding full run before editing: 6,079 application tests, 25
  migration tests, three skips, 178 JavaScript tests and coverage gates passed,
  unchanged fingerprint `76fcb392b365b05519a1da7ef7b7ba42ba19e277da0865642825ef21b0abc4a8`.
- Removed Schedule time only, price/tax copy and session creation from Add booking.
  The existing toolbar button and empty-slot clicks book into existing times;
  exact times are preselected, otherwise the user must choose. Empty availability
  has an explicit Setup link, not a silent new-session fallback. Session creation
  remains in Setup and editing remains available on calendar events. No extra
  toolbar buttons or changes to school configuration.
- Visible Cancel action in each eligible customer roster row, usable by tap.
  Cancellation uses the existing confirmation/refund flow, releases only that
  customer's places and keeps the session and financial history. Completed
  reservations no longer advertise an action that the service rejects.
- Cancel controls standardized across 17 templates, with a regression guard for
  unstyled Cancel links. Calendar-dialog Cancel/Keep reservation are real buttons;
  navigation links use the established button style. Shared SBMC forms receive
  only the Cancel appearance change, no enrollment/status/payment behavior changes.
- Manual Chrome: added a second booking to an existing session, canceled only the
  new synthetic booking and verified the first remained and capacity was released.
  Desktop 1440x900, portrait 768x1024, landscape 1024x768 and phone 390x844 verified.
  Real Android/virtual keyboard remain untested; no live payment or email sent.
- The detailed [use-case audit](calendar-checkout-testing.md#november-12-simplification-and-practical-use-cases)
  records both supported paths and genuine gaps: workshop reservation moves,
  group-size/contact changes, whole-session changes, recurring/bulk scheduling,
  cancellation/reschedule notices and removal of accidental empty sessions.
  Do not mark Jasmine's entire appointment-management request complete yet.
- Final full regression failed (see November 14 reconciliation above), recorded in
  `calendar-booking-cleanup-20261112/status.json` under the task visualization workspace.
  No push, demo deployment or production
  promotion in this task. Previous full passes do not verify these later edits.
- Final targeted checks passed: 211 backend tests (staff workshop bookings,
  calendar actions/read models, refunds and SBMC), all 178 JavaScript tests with
  coverage gates, and `git diff --check`.

## November 11 Calendar Actions And Checkout Recovery (Local, Unpushed)

- Approved scope: create/edit workshop sessions from calendar dialogs, publish or
  close sessions to new bookings, cancel individual reservations from the roster,
  and enter the existing party-booking flow from the calendar. Party saves and
  cancellation return to the selected calendar context. No bulk/recurring changes,
  drag-and-drop, or moving already-booked sessions in this release.
- Existing forms, services, CSRF, role/location restrictions, stale-edit protection,
  capacity checks, cancellation/refund handling and audit records are reused.
  No migration, school configuration, enrollment/lead or Stripe writer changed.
  Calendar controls require the existing calendar capability and writer permission.
  SBMC's local school has no scheduling profile; this work does not enable one.
- Square card initialization now has a 20-second deadline and reload recovery;
  initialization failure cannot submit a payment or enable Pay after a late result.
  The SDK loads asynchronously so a blocked script cannot indefinitely block the
  recovery code. Existing charge/tokenization/verification behavior is unchanged.
  Regular Chrome and private Chrome both loaded the sandbox card fields. Empty-card
  validation was exercised; no live card was charged. The original profile-specific
  cause was not conclusively identified, so do not claim a specific extension caused it.
- Manual verification: local in-app browser at desktop 1440x900, phone 390x844,
  tablet portrait 768x1024 and landscape 1024x768. Created a draft, published it,
  edited its time, closed new bookings, rejected a booked-session move, created a
  synthetic party and canceled it from the calendar. Active-checkout cancellation
  was correctly rejected. Dialog actions, Escape/Cancel and horizontal calendar
  scrolling remain usable. Turned off vendor event overlap after mobile taps could
  select the neighboring event. Actual Android hardware/keyboard and printing are
  still unverified.
- Targeted results: 198 calendar/party/SBMC/lead/submission tests, 180 Square/setup/
  inventory tests, and 121 calendar/reservation/payment-request tests passed (some
  overlap). All 174 JavaScript tests passed the aggregate coverage gates. The last
  JS-only change reveals a newly created session when Hide empty sessions was set.
- November 12 follow-up: empty Day/Week slots open the same session editor with
  venue date/time prefilled at half-hour precision. Location rows and filters
  constrain workshop choices. Month clicks still open Day. Chooser spacing fixed.
  Browser inspection also caught an existing callback-plus-promise event-loader
  double completion; the loader now uses only callbacks, with regression coverage.
- Follow-up verification: 182 backend tests (calendar, refund and SBMC), 23
  calendar/editor JavaScript tests; all 176 JavaScript tests and aggregate coverage
  gates passed (99.23% lines, 95.79% branches, 98.35% functions). Local desktop,
  phone and both tablet viewports checked.
  Verified click/prefill, location choices, save/refresh, navigation and cancellation
  of the editor. No new browser console errors after the event-loader fix.
- Previous `calendar-checkout-20261112` full run failed: 6,055 passed, one refund
  fixture failed, three skipped. macOS sleep overlapped the run; the fixture's
  simulated payment could expire before settlement. Its setup clock is now frozen
  and paid evidence asserted; the refund module rerun passed all 54 tests.
  Live expiry behavior is unchanged.
- Full regression passed on November 12: 6,056 application tests, 25 migration
  tests, three skips, 176 JavaScript tests, migration drift and coverage gates.
  `calendar-click-create-20261112/status.json` records unchanged source fingerprint
  `a2e2910b50f56637c3f9cd69daafa85d645457dffd861b16dfc0679a0d23a191`.
  Only documentation was updated after that run in the phone-workflow audit.
  No hosted deployment or production promotion performed in this task.
- Review instructions: [Calendar and checkout checks](calendar-checkout-testing.md).

### Calendar Customer Bookings (November 12 Initial Pass, Superseded Above)

- Owner approved customer contact and participant count in the same calendar
  dialog. Add booking selects an existing workshop time or creates a draft time
  and reservation atomically. Empty-slot location/time is preselected; existing
  roster Add booking preselects its session. Schedule time only remains available
  for new availability. Customer contact belongs to the request, not the session.
- Confirmed reservations reserve capacity, retain the quoted price/tax/policy and
  leave payment outstanding. Shared reservation, stock, ledger, audit and outbox
  services are reused. Signed submissions prevent duplicate bookings and reject
  changed details/prices/times. Room and capacity checks remain enforced. No
  customer consent is asserted; the existing workshop policy is an informational
  notice, stored with the reservation and shown on its customer details page.
- Participant placeholders can be completed inline by staff or through the existing
  private confirmation link, including configured non-stock choices such as age.
  Emails respect existing settings and go to the entered customer address. No new
  notification switch, allowlist, cron or recipient routing was added.
- Booking availability uses existing capabilities, price, catalog and deferred-
  selection settings. Real studios require their configured payment account;
  missing configuration cannot create a test ledger. No migration, school-specific
  branch or SBMC/enrollment configuration change. Public bookings still cannot
  reserve unpublished sessions; the draft exception is explicit staff-booking data.
- Manual local end-to-end: calendar intake, staff/customer participant editing,
  synthetic offline payment, preparation and completion. Tested existing/new
  times and over-capacity rejection. Chrome verified at 1440x900, 768x1024,
  1024x768 and 390x844, including scrollable inline grid controls. In-app viewport
  overrides did not actually resize in this follow-up; those screenshots establish
  desktop behavior only. Physical Android/keyboard and live email remain untested.
- Backend targeted batches: 144 and 335 passed (overlapping), including preparation,
  inventory and SBMC regressions. Final staff/email/calendar batch: 44 passed;
  includes actual-recipient single delivery using the existing worker with mocked
  transport. All 178 JavaScript tests and aggregate coverage gates passed
  (99.25% lines, 95.57% branches, 98.37% functions). Its full regression passed in
  `calendar-customer-booking-20261112/status.json` under the task visualization
  workspace, with revision/fingerprint/logs: 6,079 application tests, 25 migration
  tests and three skips. This pass does not verify the later simplification above.
  No push, hosted demo activation or production promotion yet.
- Review steps: [Calendar and checkout checks](calendar-checkout-testing.md).

## November 11 Jasmine Demo Release

- Owner approved pushing all pending work to main after the full suite passes,
  then verifying demo. Release commit title: **Improve booking confirmations and
  Studio Prep contact workflow**. Production promotion is NOT approved.
- Full regression passed: **6,045 application tests, 25 migration tests, three
  skips**, JavaScript tests and aggregate/module coverage gates; measured Python
  coverage **98.1229%**. Source remained unchanged. Evidence:
  `studio-contact-cleanup-20261111/status.json`, fingerprint
  `a57c43ab69458671470c6947e321205c3cc6963ef8bbf19b0b56abb4749b96dc`.
  The saved `verified-manifest.json` records the tested files; only this release
  documentation was updated afterward. CI reruns the final committed revision.
- Includes the cron connection retry, additive notification cutover migration
  `scheduling.0059`, actual-recipient demo confirmations, scoped inline staff notes,
  contact display, workshop calendar choices and honest online-payment status.
- Render rechecked before push: demo web and maintenance follow main after CI;
  production web and maintenance remain on `6ebf7fe` with auto-deploy off. Hosted
  deployment, notification activation and smoke-test results will be recorded in
  the release commit's verification comment. Do not infer those checks from the
  local pass. Existing customer records must not be used for test emails.
- Remaining Jasmine work: direct calendar create/edit/cancel; scoped recurring
  schedule and bulk changes with booked-session safeguards; supplied design/color
  photos with default-image fallback; validated upcoming-booking import from Wix;
  website booking links/theme integration and final launch configuration. Her
  final email wording/triggers remain pending but need not block other work.
  Physical Terminal verification requires the live account and an approved small
  real charge/refund. Google/Outlook choices currently cover workshop confirmation;
  party confirmation calendar parity remains a separate follow-up.

## November 11 Studio Contact And Payment Status Follow-Up (Local, Unpushed)

- Studio Prep places the plain-text contact phone beside the booking name and
  inline staff notes below participants. Click-to-call was not requested and was
  removed. Editing a note hides its duplicate read-only copy. Add/edit/save/cancel
  controls retain 44px targets and existing permissions, audit and conflict checks.
- Current contact phone is also shown in reservation lists/details, individual
  preparation, workshop request details and day/week preparation printouts.
  Clearing a source phone does not resurrect an old snapshot value. Party inquiry
  already displays its contact phone. No enrollment/lead behavior was changed.
- Online checkouts now distinguish awaiting customer payment, expired unused
  checkout and a payment needing verification without an animated fake-progress
  indicator. Rendering does not call providers or alter money. Real terminal and
  refund polling remains unchanged, including duplicate-collection safeguards.
- The reported local $399.45 spinner was an expired, unsubmitted Square test
  checkout from October 30 (attempt 42). Existing recovery expired that attempt
  locally without a provider call or ledger change. The confirmed reservation's
  $150 received and $399.45 balance due were unchanged. No hosted data was changed.
- Final targeted regression: **345 passed**, including Square/Stripe payment
  controls, recovery, concurrency, notes, contact consistency and roster query
  counts. Two obsolete assertions expecting fake verification copy were corrected;
  submitted unknown payments still require verification. Studio Prep JS: **10/10**.
- In-app desktop browser: 1440x900, phone 390x844, tablet portrait 768x1024 and
  landscape 1024x768. Exercised inline add/edit/save/cancel, contact placement,
  reservation details/preparation/list and mobile grid scrolling. No page overflow;
  essential editing controls remain reachable. Physical Android, virtual keyboard
  and physical printing remain unverified.
- Full regression for this follow-up passed in the task artifact directory
  `studio-contact-cleanup-20261111`, with logs, revision, source fingerprint and
  completion status. See the release entry above for the approved demo release.

## November 11 Jasmine Follow-Up (Local, Unpushed)

- Demo workshop and party confirmations use the existing notification outbox and
  the booking's entered recipient. There is no email-address allowlist or recipient
  redirection. Demo subjects are labeled `[Demo]`; production content is unchanged.
  Migration `scheduling.0059_demo_notifications_since` establishes a cutover on
  existing profiles so older copied bookings cannot trigger automatic confirmations.
  Automatic demo reminders remain excluded. Explicit staff-composed emails retain
  their existing behavior and permissions.
- Activation after demo deployment: verify both existing confirmation switches in
  Guest communication, create a new synthetic booking addressed to
  `ketan@mypontora.com`, and check delivery, contents, links and outbox completion.
  No new configuration screen or tester-address setup is required. Local workshop
  confirmations were enabled through the existing settings screen; local external
  delivery remains disabled. Hosted settings and real inbox delivery have NOT been
  changed/tested by this local pass.
- Studio Prep displays the booking contact phone and supports inline add/edit of
  existing staff notes. This reuses reservation/inquiry notes and permissions,
  records before/after values in the audit log, detects conflicting edits and
  preserves customer-authored notes as read-only. Enrollment/lead notes, SBMC's
  enrollment UI, Stripe/subscription behavior and school configuration are unchanged.
  Existing roster query-count tests remain passing.
- The existing customer workshop confirmation now offers Google Calendar,
  Outlook and the Apple/other-calendar ICS download. Links and ICS use current
  reservation times, including after rescheduling, without exposing contact details,
  internal notes or private booking links to calendar providers. Calendar choices
  are not a background calendar sync; customers still save the event themselves.
  Party-calendar expansion is not part of this change. Amounts consistently show
  two decimal places and the displayed balance-due date follows the reservation.
- Verification: final focused run passed **339 tests** across cron connection,
  notifications, inline notes, permissions, concurrency, customer calendars,
  preparation, email/settings and hosted/local booking regressions. Studio Prep
  JavaScript tests passed **10/10**; migration drift and diff whitespace checks pass.
  Browser checks used the in-app desktop browser at 1440x900, 390x844, 768x1024 and
  1024x768. Notes save/cancel/blank validation, 44px editor controls, keyboard calendar
  menu use, overflow checks and actual ICS download were exercised. Google handoff
  reached its signed-out destination; saving an event in an authenticated Google or
  Outlook account was not tested. Physical Android, virtual keyboard and printing
  remain unverified. No real payment or external email was sent during these checks.
- This batch's full regression passed, with unchanged source and durable evidence
  in `jasmine-first-batch-20261111/status.json`: application, migration, aggregate
  and module coverage, JavaScript and migration drift gates all passed. Fingerprint:
  `2342b25c5aa51792893a44c0efb060c39a3578ead588a7b12d74c8c37182f573`.
  This predates the Studio Contact follow-up above, which also passed afterward.
  The preceding `demo-cron-connection-20261111` application pass had 6,007 passing
  tests but its remaining migration pass was canceled before this work; it is not
  a completed full-suite pass and does not verify this new batch.
- Consolidated unpushed scope: the demo connection retry below; demo confirmation
  delivery/cutover migration; Studio Prep phone/inline notes; workshop calendar and
  display fixes; associated tests and this release record. No production promotion
  is approved. Calendar management, bulk/recurring changes, customer-supplied
  animal/color photos and booking-data import remain separate follow-up work.

## November 11 Demo Connection Incident

- Sentry issue `7843398544` came from demo maintenance's initial deployment
  check, before booking maintenance started. The 20:40 UTC run timed out at
  20:42:41 and exited unsuccessfully. The 20:45 run passed the check at 20:45:23
  and completed successfully at 20:45:43. All 126 web health requests in the
  inspected 20:39-20:48 window returned 200; PostgreSQL continued accepting
  connections. Evidence supports a transient cron-to-database connectivity
  failure; the underlying Render network cause is not established.
- Local fix, NOT deployed: the demo boundary command bounds each PostgreSQL
  connection attempt to 10 seconds per host and retries connection errors up to
  three times, with five seconds between attempts. It never retries safety
  queries or maintenance/payment work. Recognized authentication/database
  configuration SQLSTATE errors fail immediately; final connection failures
  remain uncaught for monitoring. Existing production/shared command behavior
  and private database access remain unchanged.
- Targeted connection/isolation tests cover recovery, exhausted retries,
  option restoration, non-PostgreSQL connections, fail-closed isolation after
  recovery and no replay after a query fails. Full regression is required before
  push; no production promotion is authorized.
- Hosted demo web and maintenance are on `665a919518bdec165823d83ce2746685578f9451`.
  Production remains on `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`.
  The previous release passed CI and hosted smoke checks; its final evidence is
  [recorded on the commit](https://github.com/ketangan/student_enrollment_portal/commit/665a919518bdec165823d83ce2746685578f9451#commitcomment-209443130).

## Hosted Baseline Before November 11 Release

| Service | Live revision | Deployment policy |
| --- | --- | --- |
| Demo web (`pontora-demo`) | `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c` | main, automatically after CI passes |
| Demo maintenance | `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c` | main, automatically after CI passes |
| Production web | `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c` | manual, approved exact revision |
| Production maintenance | `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c` | manual, approved exact revision |

These are observations from Render, reconfirmed before the November 11 push.
They are not a claim that the release candidate below is already deployed.

## Pending Work And Activation

| Change | Code/PR | Demo status | Production decision / gate |
| --- | --- | --- | --- |
| Contextual school go-live checklist and onboarding tests | November 11 readiness release, based on `6ebf7fe` | Full local regression passed; demo release authorized | Production promotion NOT approved; includes additive checklist-choice migration 0069 |
| Restore Leads/Submissions layout and shared status buttons; preserve custom answers on partial lead edits; allow explicitly clearing a submission follow-up | November 11 readiness release | Full regression and local responsive checks passed; verify hosted delivery through release evidence below | Production promotion NOT approved; retain existing school capabilities and policies |
| Automatic demo deployment and expanded CI coverage gates | Render configuration applied; November 11 readiness release | Demo web/job set to `checksPass` | Production auto-deploy remains off; no production release authorized by this configuration change |
| Database-aware health check and readiness regression repair | November 11 readiness release | Full regression passed; health module 100% coverage | Both hosted web services already use `/healthz/`; production code promotion remains separate |
| Production database network restriction | Owner approved November 10; applied November 11 07:20:33 UTC | Demo was already private-only | Production external allowlist cleared after confirming web/job internal URLs; later maintenance and production school list checks passed |
| Plushie production onboarding and physical Square Terminal | Implementation in hosted baseline | Sandbox only | Customer account/website decisions, production setup and approved small live charge/refund still required; enable production `--include-live-recovery` only at that gate |

## Maintenance Rules

- Update this table in each release-related PR: exact commit/PR, affected shared
  paths, demo verification evidence, approval source/date, production settings to
  enable or keep disabled, migrations/dependencies and remaining blockers.
- Use explicit states: local, demo review, production approved, production live,
  deferred. A passing CI run is not customer approval. Never infer approval.
- Before production promotion, compare its deployed commit with the proposed
  revision and account for **every** change, including earlier merged PRs.
- Record the full-suite revision and working-tree fingerprint. Verify both web
  and maintenance deploys, then update hosted revisions and smoke-test evidence.
- If code must be excluded rather than merely disabled, use the temporary release
  branch procedure in [the deployment guide](demo-production-separation.md).
- Customer setup decisions belong in the school's Go-live checklist. This tracker
  records software releases and activation gates, not passwords or credentials.

## November 10 Verification

- Prior full run passed application/migration tests but failed the onboarding
  module's 90% coverage gate. Added welcome-email recipient/token/link/audit,
  unready-school rejection and delivery-failure tests; targeted onboarding
  coverage is now 98.08%, and go-live applicability coverage is 100%.
- Added regressions reproducing custom-answer loss on partial lead updates and
  rendered-form tests for setting, rejecting invalid dates and clearing follow-ups
  in both normal and simplified workflows. Retested SBMC enrollment/lead behavior,
  school isolation, permissions and tour-field handling.
- Manually exercised local Leads and Enrollment details, contact/application
  editing, lead status, follow-ups, converted-lead navigation, invalid email input
  and responsive navigation. Browser emulation: desktop 1440x900, phone 390x844,
  tablet portrait 768x1024 and landscape 1024x768. Corrected small enrollment
  inputs; verified no horizontal page overflow. Real Android hardware, virtual
  keyboard and physical printing remain unverified.
- The preceding full run (`leads-release-regression-20261110`) passed application,
  migration, JavaScript and per-module coverage checks with 98.11% aggregate
  coverage. Its source fingerprint is recorded in `status.json`; it does not
  verify the subsequent header changes below.
- Header follow-up: removed the simplified status dropdowns in favor of the
  existing configured status buttons on both detail pages. Restored the compact
  desktop back/previous/next row and renamed the simplified navigation destination
  and list heading to Submissions. Status policy and school capabilities are unchanged.
- Final targeted regression: 192 passed across workflow simplicity, session
  workspace, school navigation policy, shared record details and SBMC workflows.
- Exercised actual status changes and restored the synthetic records' statuses;
  verified read-only/system-managed statuses, navigation, and responsive layouts
  at 1440x900, 390x844, 768x1024 and 1024x768 in the in-app desktop browser.
  Phone/tablet header actions measure at least 44x44 CSS pixels with no horizontal
  overflow. This is responsive emulation, not physical Android verification.
- Final full-suite evidence: local artifact directory
  `record-header-regression-20261110` under this task's visualization workspace.
  Check `status.json` for completion, revision and working-tree fingerprint before
  any push. That run failed nine variants of one obsolete exact-markup assertion
  in `test_admissions_preview.py` (5,972 other application tests passed). The fix
  checks the active status, `aria-current` and read-only behavior; all 37 tests in
  that module pass. This is not a passing full run.

## November 10 Launch Readiness Follow-Up

- Production database external access is disabled; subsequent maintenance and
  read-only admin checks passed. The isolated PITR rehearsal matched all 102 public
  tables by row count/content checksum and its temporary private database was
  deleted after about nine minutes. No service was pointed at the restored copy.
- The approved planned Sentry event `62f571b3e3d14ebf9cdfb6f8a4fdc4c4`
  reached the operator's Gmail inbox. Render cron-failure notification configuration
  was verified, but its delivery was not tested by failing a production job.
- 116 focused health, admissions, checklist and onboarding tests passed. A further
  504 focused Plushie booking, Terminal, refund, recovery, consent and preparation
  tests passed. Health and CI guard checks: 14 passed, health coverage 100%.
- Local browser checks covered the launch checklist at 1440x900, 390x844,
  768x1024 and 1024x768, disclosure keyboard interaction, mobile navigation,
  disabled production attestations and 44px checklist actions. Payment/refund
  dialog entry and cancellation were checked without submitting transactions;
  sandbox over-limit validation remained visible and unobscured. Studio Prep
  filtering and a workshop-scoped staff save were exercised; the original sample
  value was restored and the other booking stayed unchanged. Physical Android,
  virtual keyboard and printing remain pending.
- Both hosted environments remain on `6ebf7fe`; no application release or live
  payment activation occurred. The staff-consent fix was already in that revision.
- Final full regression evidence belongs to `plushie-launch-readiness-20261110`
  under this task's visualization workspace. `run.py` uses the CI coverage source
  list and records revision, working-tree fingerprint, logs and exit status.
  This run completed successfully on November 11; see the release record below.

## November 11 Demo Release

- Owner explicitly authorized completing regression and publishing to demo, not
  production. The release commit is titled **Launch readiness checklist and restore
  consistent record details**. Its GitHub Actions checks and commit comment record
  the exact released SHA, both Render deployment results and hosted smoke checks.
- Local full suite: **5,991 application tests, 24 migration tests, three skips,
  167 JavaScript tests**, migration drift and all coverage gates passed. Combined
  measured Python coverage: **98.1158%**. Source remained unchanged throughout.
  Evidence: `plushie-launch-readiness-20261110/status.json`, fingerprint
  `ea83d39daa05e23130904103e3bdbf62ccbb4d2c632c48efff3ac65030f1b920`.
- The overnight delay was macOS sleep, with a wake at 08:46 and explicit clamshell
  sleep again 08:51-09:54 Pacific. Actual test runtimes were 12m29s for
  application tests and 9m19s for migrations. No test failure/deadlock caused the
  overnight pause. Temporary idle-sleep protection was attached, and the standing
  test instructions now require it for detached macOS runs. It cannot override a
  closed lid. The run was allowed to finish without skipping tests or changing its
  tested files.
- Only documentation/instructions changed after this passing run; the release
  application, migrations, assets, CI configuration and tests match its saved file
  manifest. GitHub CI independently reruns the final pushed commit.
- Production web and maintenance must remain on `6ebf7fe` with auto-deploy off.
  No live payment activation, tenant migration, sample-data publication or new
  customer workflow enablement is part of this release. The combined enrollment
  demo's local database configuration is not automatically copied to hosting.
## November 16: Session Surfaces and Participant Preparation (Unpushed)

- New/Edit Session standalone pages use the same compact white form surface;
  calendar dialogs reuse the existing forms without nesting a second surface.
- Workshop and party reservation detail rows reuse Studio Prep's prepared control
  and preparation service. Changes save inline, preserve draft notes, require a
  current revision and selected materials, and remain disabled for read-only staff
  or consumed/completed bookings. Removed the bulk Mark prepared header action
  where these participant controls are present.
- Local Plushie Camps capability removed after verifying zero camp reservations.
  Existing camp setup/data retained. Setup, calendar, dashboard and public workshop
  lists hide camp offerings when the capability is absent. Other profiles retain
  their existing capabilities. Fresh Plushie demo seeds use the YAML capability
  defaults without Camps; reseeding does not overwrite existing profile settings.
- Hosted activation pending: inspect Plushie's camp reservations before removing
  `camps` from its database-backed SchedulingProfile capabilities. Do not delete
  camp data or disable the capability for SBMC/other schools. If hosted camp
  commitments exist, review those before hiding their management screens.
- Previous full run `/private/tmp/pontora-regression-20261116-final/status.json`
  finished with 6,268 passes, one failure and three skips. Its sole failure was
  an obsolete exact CSS-class assertion in admin parity; replaced with checks for
  the icon action, accessible title and correct reservation destination. Targeted
  admin parity now passes. That failed full run did not reach subsequent stages;
  no new full regression was started, per the owner's targeted-only instruction.
- Targeted Python passes: participant preparation, admin parity, calendar, session
  changes, workshop schedule, setup and booking experience demo. JavaScript:
  reservation workspace and Studio Prep, 22 passing checks. Browser verification:
  desktop Chrome, approximately 768x1024 and 1024x768 tablet CSS viewports and
  390px phone width (accounting for existing browser zoom); form backgrounds,
  date picker and inline guest preparation toggling. Physical Android remains
  unverified. No production deployment or push in this batch.

### November 16: Reservation Entry and Prep Contact Layout

- Local, unpushed: Studio Prep shows phone and email links below the customer's
  name. Missing contact values are omitted; existing readiness/notes behavior is
  unchanged.
- Reservations uses the existing calendar editor for New > Reservation and
  New > Party. Choices respect staff permissions, capabilities and selected
  location. Calendar's own menu is unchanged. The compact toolbar stays on one
  row at desktop/tablet widths and wraps on phones.
- Package-party forms share the compact editor styling on both the standalone
  page and dialog; existing package, capacity, consent, payment and retry services
  remain authoritative. Successful dialog saves return to the reservation list.
- Targeted checks passed: admin parity, Studio Prep, staff workshops, staff parties
  and package-only bookings; 22 JavaScript checks across editor, reservation fields,
  Studio Prep and list-menu controller. Updated the old Create booking assertion
  to expect the new Save label. No full suite started for this targeted-only pass.
- Manual Chrome: desktop, 768x1024, 1024x768 and 390x844 CSS viewports; menu opening,
  shared reservation form, party package/time selection, inline validation,
  reachable customer fields/Cancel/Save, and prep contact wrapping. No real emails
  or payment transactions sent. Physical Android and hosted verification pending.

### November 16: Session Review, Seat Limits and Scoped Themes

- Local, unpushed: single-session edits highlight changed time, room and capacity
  with old/new values. Notify customers follows the live change review. Calendar
  and Setup share the template and existing preflight/save services.
- Reservation choices display genuinely open seats, while the editable quantity
  limit includes the reservation's own seats only in its current session. The
  plus control stops at that limit; moving sessions uses the destination's free
  seats. Existing server-side capacity checks remain authoritative.
- `admin_theme_switching_enabled` defaults on for all schools. Set the existing
  Plushie School's `feature_flags` entry to false during hosted activation,
  preserving every other flag; this has been applied locally only. No migration
  or demo loader is needed at runtime. The menu hides theme choices and uses
  Clean without erasing the user's saved preference for other schools.
- Prior full run `pontora-regression-20261116-corrections`: 6,284 application
  tests passed; migrations and overall coverage passed. The module gate failed
  on demo seeding (88.64%); JavaScript was not reached. Added password-guard and
  optional-camp idempotency/scoping tests instead of weakening coverage gates.
  The focused local/hosted seed and reset run passes all 25 tests and reaches
  100% statement/branch coverage for that module.
- Verification: 205 focused Python tests, 23 feature-flag checks and 15 focused
  JavaScript checks passed. Manual Chrome checks covered desktop, tablet portrait
  768x1024, landscape 1024x768 and phone 390x844. Verified live review, reachable
  controls, 2-open display with a five-seat edit limit, disabled plus at the cap,
  and absent Plushie theme choices. No booking changes or emails were submitted.
  Physical Android/virtual keyboard checks remain pending.
- Fresh full regression is tracked in
  `/private/tmp/pontora-regression-20261116-session-limits/status.json`, with logs,
  exit status, revision and working-tree fingerprint. Treat it as pending until
  checked; do not promote this batch based on the earlier run.

### November 16: Selected Session While Browsing Weeks

- The shared reservation picker now shows a compact selected-session date/time
  and seat limit whenever that session is outside the displayed week. Browsing
  does not change the selection; choosing a different session updates the limit
  and removes the redundant summary when the selected row is visible.
- Nine targeted JavaScript tests passed, including week navigation, empty weeks,
  retained selection and switching from a five-seat limit to eight. Manual Chrome
  checks covered desktop, 768x1024, 1024x768 and 390x844; physical Android remains
  pending. Existing Calendar and Reservations callers share the picker.
- The preceding full run was stopped before editing at the owner's targeted-only
  request (application exit -15, source unchanged, logs retained under
  `pontora-regression-20261116-session-limits`). It is interrupted, not a pass.
  No new regression or push for this change.

### November 16: Workshop-Wide Seat Limit and Editor Consistency

- Supersedes the selected-session stepper cap above: the shared reservation
  picker permits up to the largest available booking capacity among its workshop's
  selectable sessions, across weeks. The current reservation's own seats count
  only toward its current session's editable capacity, not its open-seat label.
  Sessions that cannot fit the requested group remain disabled, and an unsuitable
  retained selection blocks Save with a visible explanation. Backend capacity
  validation remains unchanged.
- Audited notification controls in single-session changes, recurring edits and
  bulk schedule/cancellation forms. They reuse one Notify customers partial,
  positioned after the impact review. Cancellation consent retains its existing
  explicit choice. Recurring changes now highlight old/new times and capacities.
- Participant inline fields stay inside the reservation table; tablet layouts
  move notes below the main workspace. Narrow screens scroll the table locally
  instead of overflowing the page. Shared Reservation and Workshop Prep rendering
  uses the same styles.
- Verification: 146 targeted Python tests and 13 targeted JavaScript checks
  passed. Manual Chrome checks covered desktop 1440x1000, tablet 768x1024 and
  1024x768, and phone 390x844, including editable selections, reachable Cancel,
  page bounds, workshop-wide limits and invalid/valid destination selection.
  No booking writes or emails were sent. Physical Android remains unverified.
  Full regression remains interrupted as recorded above; no new full run or push.

### November 16: Full Regression and Staff Save Label

- Full run `pontora-regression-20261116-final-84fgXs` completed in 23m12s with
  unchanged source. All 6,288 application tests and migration tests passed;
  aggregate Python coverage was 97.90%, and every-module gates passed.
  JavaScript failed one stale assertion expecting `Create booking` instead of
  the intended staff `Save` label. Updated only that expectation; all six party
  inquiry tests pass, including unchanged customer payment/request labels.
- Full replacement run logs/status:
  `/private/tmp/pontora-regression-20261116-save-label-IIKXFW/`.
  Verification is pending until this exact run completes. No push or deployment.
