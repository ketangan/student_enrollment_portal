# Release Tracker

### Customer Payments 5 | Demo staging, disabled by default

- Only synthetic hosted checks approved. No live or customer activation.
  Claude reviewed the inactive merge and migration; hosted checks are pending.
  Earlier local milestones below are historical, not deployment evidence.
- Migrations 0021-0030 add request, evidence, monthly and recovery records;
  [0031](../core/payments/migrations/0031_customer_demo_scope.py) changes
  payment account constraints without creating accounts or changing school
  settings. Review the shared table before production. No down migration
  after binding: earlier constraints reject the new rows. Keep servicing code
  compatible; never delete evidence or assume rollback ends Stripe renewals.
- Verify main CI and web + maintenance revisions. Render demo runs
  `process_booking_maintenance --limit 20` every five minutes. With the
  dedicated ID set this also runs [customer recovery](../core/management/commands/reconcile_customer_payments.py)
  last, separate from booking. Confirm runs, failure alerts and assigned
  monitor before collection. Use `reconcile_customer_payments --status`
  for read-only counts. Never reissue an uncertain charge or refund.
- Use a dedicated Stripe test account separate from booking, platform and
  application fees. Record the verified ID privately. Set
  `CUSTOMER_PAYMENTS_TEST_ACCOUNT_ID` and `CUSTOMER_PAYMENTS_TEST_SECRET_KEY`
  on demo web and maintenance; web additionally needs
  `CUSTOMER_PAYMENTS_TEST_WEBHOOK_SECRET`. Never copy booking credentials.
  Point only that account's test destination at the demo origin plus
  `/stripe/recurring/webhook/` (2026-01-28.clover); select CHECKOUT_EVENTS,
  INVOICE_EVENTS and SUBSCRIPTION_EVENTS in the [adapter](../core/payments/recurring_stripe.py)
  plus `payment_intent.payment_failed`. Verify signatures and actual delivery.
- Confirm dedicated staff access, no customer recipients, no school sends,
  synthetic addresses only, test card only (not saved wallets), and review
  the terms placeholder. Run `demo_customer_payments <approved-demo-slug>`
  first without flags (no writes), then `--enable` only on the designated
  test tenant. Verify checkout, browser/session privacy, access restoration,
  same-invoice recovery, real test renewals and declines, refunds vs ledger,
  cancellations, paused collection and delayed events. No pilot by inference.
- `--pause` blocks new collection only. Keep webhook and sweep working
  through settlement, including during a pause. Cancel synthetic renewals
  at Stripe, confirm stops and refunds, reconcile all queues and verify no
  pending deliveries before removing the destination or settings. Removing
  credentials interrupts recovery; it does not cancel subscriptions.

- Base `1c6013716f39`, working tree `3b9f6aafca8b` before this record:
  1,026 targeted checks passed, five warnings, no skips (7m58s).
  Includes account migration round trip, dedicated merchant, signing and
  access isolation, demo maintenance selection, 16 configuration combinations,
  desktop and mobile link handling, booking and application fee regression.
  18 visual comparison tool checks passed separately. Simulated providers,
  Chromium emulation, no full local regression or hosted comparison.

### Customer Payments 5 | Earlier local operational checks
- Local only, base `1c6013716f39`, working-tree fingerprint `1991de8d8560`
  before results documentation. 998 targeted tests passed (five warnings,
  no skips; 8m54s), including 16 Leads/Scheduling/Inventory/email combinations
  with collection paused and restored, removed access, concurrent delivery,
  three-hour outage, refund lease expiry, Sentry in memory, application fees,
  booking, trials, SBMC/Plushumi profiles, Square and platform billing.
  Payments Chromium: 1280x900, 390x844, 768x1024 and 1024x768 with simulated
  providers. No full regression, physical device, hosted or new external
  Stripe run. Claude's source-only re-review found no local code blocker.

### Customer Payments 4B | Local app and dedicated Stripe sandbox only

- Not deployed. No live activation, customer configuration changes or real charges.
  The temporary [CLI transport](../testing/stripe_transport.py) lets the local
  [manual journeys](../core/tests/manual_stripe_journey.py) use Stripe-hosted Checkout
  without giving Django a key. It requires the dedicated test account, isolated
  test settings and loopback returns, and refuses CI. Never use this transport
  on a server. Remove the temporary browser/transport selection once the same
  hosted path is tested with an approved merchant integration. Keep simulations
  for offline coverage, not as customer-facing alternatives.
- Standalone requests explicitly request cards, not the booking payment-method
  configuration. Booking, application fees and platform billing are separate.
  Monthly Checkout and the local simulator share a locked reservation. Retry
  uses the original setup; a verified Stripe return can settle without granting
  billing access. Only the initiating session can obtain the 30-minute grant.
  A collection pause still permits cancellation, receipts and authorized refunds.
- Desktop Chrome with fictional data, base 1c601371: one-time decline and retry
  within Stripe, payment reconciliation during pause and partial refund
  (0322e02e0864). A monthly refund initially succeeded at Stripe but remained
  unconfirmed locally because Stripe omitted livemode. Now uses the same
  account, amount and identity checks as one-time refunds. Re-tested monthly
  $50 first payment, $12.50 partial refund, both immediate and paid-through
  cancellation (256e5b3931e1). Interrupted run (33fe88cf3e0e) dropped the first
  successful create response, reused the offer, retried a decline with a test
  3D Secure challenge, checked a second client could not access billing, and
  confirmed immediate cancellation and refund. Each successful monthly run
  replayed the actual invoice.paid event twice with a local test signature.
  Exactly one payment and one refund per bill. Stripe check: two canceled, two
  ending, none renewing. Local logs customer-payments-4b-real-* contain exit
  status and working-tree fingerprints; keep provider references out of Git.
- Final code (496c8c4074b9 before this tracker update): 856 targeted tests and
  73 application-fee and browser checks passed, no skips, two existing UTC
  deprecation warnings. Includes the 16 combinations of Leads, Scheduling,
  Inventory and email for monthly servicing, collection pauses, removed access,
  concurrency, booking and platform billing. Local Chromium: 1280x900, 390x844,
  768x1024 and 1024x768 for Payments with simulated providers. Repeated the
  one-time hosted Stripe card checkout, pause, duplicate reconciliation and
  refund on this fingerprint. No full regression. Claude re-reviewed the core
  fixes in VS Code before the final interrupted-return checks, not a release review.
- Stripe also displayed Link and wallet choices despite an explicit card request.
  Only cards were exercised; verify or disable those options before a pilot.
  Simulator-only method updates and unpaid invoice recovery are not available
  on this temporary Stripe path. No automated sweep or hosted webhook is enabled.
- On interruption check this sandbox's Checkout sessions and subscriptions in
  Stripe, match the synthetic agreement metadata, expire only that open session
  or cancel only that remaining test subscription, and verify no renewal.
  Never repeat an uncertain payment or refund to clear a local error.
- Still unverified externally: hosted event delivery and signature, future
  renewal and failed renewal recovery, method replacement and physical devices.
  The sandbox uses Pontora's homepage as a placeholder, not approved terms.
  Require actual terms, hosted returns, redacted logging, reliable event delivery
  and scheduled reconciliation (including persistent pending stops) before a pilot.
  Stripe retry inside Checkout does not prove app handling of failure events.

### Recurring billing and staff workspace | Prior local milestones

- Local staff UI fix: legacy booking tables retain their compact layout;
  shared tables use Pontora text and spacing. Check Reservations, recorded
  payments, instructor hours and the session editor alongside booking-only
  Payments. Verify sortable headers, reachable actions and printed receipts.
  No pricing, checkout, notification or permission changes in this fix.
- Ketan approved the updated local Phase 3 Payments gallery
  (`p3-shots/phase-3.html`). This covers the screens reviewed, not hosted Stripe
  Checkout, live collection, physical devices or a release. Compare actual
  checkout terms, branding and amounts with the approved summary before rollout.

- Provider scope: Stripe only for new standalone one-time and recurring
  collection. Preserve existing Square booking workflows. No new Square work
  is required for launch. Do not add speculative provider settings.
- Phase 4A: isolated Stripe event routing and recovery verified locally. Hosted
  sandbox verification, Phase 5 operational readiness and a Phase 6 controlled
  pilot with explicit live activation approval remain open. No automatic promotion.

- The isolated Payments workspace now includes draft agreements, servicing,
  invoice history, refunds and a combined Activity list. One row per bill,
  not per attempt. The date filter uses the order's local recording date.
  A billing period is not a verified due date. No hosted signup, automatic
  sends, external provider calls, live collection, cancellation or refund delivery here.
- Phase 3C/D: migration 0029 adds nullable authorization link fields. Existing
  drafts get no link automatically. Authorized staff may issue a seven-day link
  or invalidate it by replacement or cancellation. The isolated runner simulates
  explicit consent on the current UTC day and a first invoice, not Stripe Checkout.
  Collection paused blocks new starts but permits servicing. Settings readiness
  is scoped to the same test account and permissions, not application fees.
- Only the authorizing browser gets 30 minutes of access to the agreement,
  receipts, simulated method replacement, unpaid bill recovery and cancellation.
  No access from the offer link alone. A concurrent retry before session save
  can see "already used"; never offer another charge. Lost access requires
  identity-verified school assistance. Test method state is temporary and
  provider-side only. Before hosting, route recovery to provider-hosted payer
  actions, never a server-initiated charge. Require safe access to cancellation
  if a school becomes inactive, and redact signed URLs from infrastructure logs.
- Migration 0028 adds intended payer snapshots and an optional cancellation
  reason. Historical offers have no recorded contact. Never infer consent from
  a contact, an email match or a staff-attested billing link. Keep historical
  rows and consent evidence on rollback. To close the workspace remove the
  local fixture entry; do not reverse populated migrations.
- Before signup, regenerate and review terms for a new authorization day.
  The simulated provider requires a same-day UTC anchor, not a promise of a
  charge on draft creation. No staff route may authorize on a payer's behalf.
  Resolve unexpected activations and verify provider cancellation before
  declaring renewals stopped. Before volume rollout, page combined activity
  in the database and keep totals independent of page size. Compare hosted
  screens and verify physical devices separately before release.

- Not available to customers, demos or sales. Migration 0026 adds monthly USD
  agreements, consent, scoped payer references, invoice and review evidence.
  It also distinguishes settled invoices from checkout attempts. Roll back only
  in empty disposable test data; reversing after settlement would lose records
  and violate the previous checkout requirements. Keep all billing evidence.
- Reuse the temporary one-time fixture below until a separately reviewed pilot.
  Off blocks new starts, not renewals managed by a provider. Verified in-flight
  activation while paused requires review. Missing fixtures and inactive schools
  deny staff operations, but pre-bound test evidence still reconciles locally.
  Cancellation requires confirmation and never clears unpaid invoices. A review
  acknowledgement does not resolve money differences or restart a subscription.
- Migration 0027 binds one Stripe Checkout session per offer. Local contract
  tests use stripe-python 14.3.0, API 2026-01-28.clover and a simulated HTTP
  transport. No external calls, scheduler, email or live webhook.
  Adapter starts today only, with at least 31 minutes left before midnight UTC.
  Offers with future dates cannot start. Early invoices require verified setup.
  Refunds require an approved request and simulated provider evidence.
- Phase 4A: signed events identify an object, not the school. Retrieve the
  merchant, checkout or subscription and verify against the saved agreement.
  Manual recovery checks one agreement, never starts a second checkout and
  reuses authorization, invoice and ledger records for duplicate deliveries.
  An existing authorization can still stop the same subscription for the same
  payer if metadata changes; flag it for review, never credit on that basis.
- Lost setup requires unique evidence. Recover consent timing only from the
  original completion event, not a payment or retry time. Search from one
  minute before setup through 91 minutes after, at most three pages of 100
  per lookup. Stripe's [event history](https://docs.stripe.com/api/events/list)
  covers 30 days. Missing, conflicting or incomplete evidence needs review,
  not an assumption that no charge happened. An open invoice alone does not
  prove a failed attempt.
- Dedicated Stripe sandbox created from scratch for customer payments. Verified
  test mode, no inherited event destinations, and subscription notification,
  finalized invoice and credit note email options off after reload. No live
  account settings copied. Existing booking and platform destinations unchanged.
- Stripe CLI 1.53.1: verified the sandbox permission after reload, exactly one
  authorized account (Pontora Customer Payments, sandbox), and a read-only
  Stripe API response with `livemode: false`. This initial access check preceded
  the separate Phase 4B test transactions above.
- External checks approved only in this sandbox with synthetic data. Recheck
  account identity before testing. Never reuse booking or platform credentials or signing
  destinations. Before hosting, pin a compatible SDK, replace example
  return URLs and provide durable webhook replay and scheduled recovery with
  visible failures and bounded incremental scans. Verify consent, first invoice,
  failed-payment events, periods, UTC boundaries and cancellations there.
- Local verification (overlapping runs, not additive): 833 continuity tests
  before review follow-ups; 39 focused adapter tests; 123 after the metadata
  review fix including Chromium staff, payer, trial and workshop journeys;
  165 recurring Stripe, platform billing and shared sandbox checks after the
  final signing-key separation guard. Two existing UTC deprecation warnings.
  Independent code review covered cancellation and recovery, not hosted testing.
- Before any pilot: review consent and online cancellation, first-charge timing,
  stable member/service identities, inactive-school support, clock precision,
  signed provider retrieval and replay, multi-payment reconciliation, exception
  resolution and refund transport. Require separate design and release approval.

### One-time payment requests and payer checkout | Local synthetic verification only

- No hosted activation, external delivery, recurring collection or real charges.
  Staff copy a seven-day link for one synthetic bill. Checkout is simulated only.
  Payment confirmation requires verified settlement; a retry reuses the same open
  checkout. Migration 0023 adds the most recent retry time to the new request
  table so a previous decline does not prompt another retry during processing.
  Migration 0024 adds a nullable event time to receipts for out-of-order declines.
  An explicit checkout exit can resume only the same verified, open unpaid session.
  Retain charge, decline and refund evidence when collection is paused.
  The temporary `PAYMENT_REQUEST_FIXTURES` map exists only in isolated tests to
  exercise Activity, request creation, simulated checkout, cancellation and refunds.
  A missing entry hides the workspace but Phase 5 still verifies prior obligations.
  False pauses new
  collection but permits existing servicing. A disabled school is not a pause.
- Refund approval queues a request. Only simulated provider confirmation through
  the test recovery worker or fixture updates the ledger. Never run against a real account.
- Replace the fixture gate only after a separate pilot decision, explicit merchant
  authorization, database-side Activity filtering/paging, link revocation, private
  return URLs, and review of servicing access.
  No School Admin preference or commercial entitlement is added.
- Migration 0025 adds reversible staff-only bill associations. Billing owners can
  explicitly group one bill at a time by payer or student through the test service.
  Shared email never links records. No directory, UI, family access, payment consent
  or Enrollment/Scheduling link is implied. Direct customer links to those modules
  require a separate permissions decision. Roll back only in disposable test data:
  reversing the new tables would remove bills and association evidence.
- Timing limit: decline events use provider seconds, bounded by local receipt
  time. A decline in the same second as a retry can remain processing until
  reconciliation. Check clock differences before any hosted pilot.

### Stripe platform billing | [PR #68](https://github.com/ketangan/student_enrollment_portal/pull/68), demo verification pending

- 1 January 2027: [activation and recovery checklist](payment-alerts-and-recovery.md#subscription-webhooks-activation-pending-1-january-2027).
  Corrected only the disabled subscription test destination; read back demo URL,
  nine events and disabled status. No live, booking or application-fee settings changed.
- Local on `d9ea557` plus this change: 708 non-browser checks passed. Four browser
  setup errors (missing plugin in the command) resolved on rerun: 135 passed including
  the payment-notification suite, the added inverse stale-update case and all four
  Chromium cases (1280/390, mouse and touch). Overlapping runs, not additive.
- Review correction: retain the verified subscription link while first payment is
  incomplete, without granting access or starting a renewal deadline. Signed success
  and expiry cases failed before the fix and passed after it (563 targeted tests
  passed including active-trial coverage). The schema rollback test
  `test_trial_migration_preserves_existing_schools_and_rolls_back` passed in the
  earlier local run; left to the CI migration partition on rerun to avoid repeating
  schema changes on the shared test database. No schema change in this PR.
- **Before production:** resolve the pre-existing overlapping checkout risk for
  legacy subscriptions. Verify a pending first payment cannot result in a second
  subscription and that expiry allows a retry without losing trial time.
- Hosted test delivery, signing setup, alert delivery
  and retry scheduling remain unverified. Do not enable live invoice enforcement without
  separate approval. Keep resolution events while deadlines exist.

### Ops audit log targets | [PR #67](https://github.com/ketangan/student_enrollment_portal/pull/67), demo verification pending

- Display school, action and object separately. Match submission views to their
  school number when verified. Unresolved history stays visible without guessed
  links. Filtering and grouping do not rewrite stored events. No migration.
- Local: 226 targeted tests passed. After deployment check the default, expanded
  and school-filtered views, grouped visits, application ID search and narrow
  layouts on demo. Production requires separate approval. The dashboard
  and user/school histories retain their existing action labels pending separate review.

### Read-only release verifier | operator tool, hosted metadata check pending

- Run the [local checks](demo-production-separation.md#read-only-release-verification)
  outside deployment CI. No application, migration or deployment setting changes.
- Tested offline with synthetic Render responses. Before relying on the build
  check, confirm service IDs and compare a demo run using a dedicated Deploys
  Read key with both live revisions in Render. Anonymous page checks alone
  cannot verify the build or the next scheduled maintenance run.

### Ops routine visit grouping | PR #62 merged, hosted checks pending

- 1 January 2027 UTC: [PR #62](https://github.com/ketangan/student_enrollment_portal/pull/62) passed all five checks. Main `160ef5a` matches the reviewed `e685801` tree. Check [main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/53077421901) and both demo services before promotion.

- Ignore the recorded IP when grouping adjacent routine views on a results page. Keep the same account, school, environment, page details, path, browser identifier and 30-second window. Expand for each timestamp and, when they differ, recorded addresses. A group is a request count, not proof of a single visitor.
- No changes to collection, stored history, login behavior, access, totals or pagination. Verify with mixed and missing addresses, explicit hide/show and individual non-routine events before release. No migration or data rollback.
- Local verification: 466 repository checks plus three isolated diagnostics passed, and 16 visual comparison tests passed. Chromium interactions: 1440x900, 390x844, 768x1024 and 1024x768. Of ten desktop and phone fixture comparisons against the prior release, six matched and four expanded details changed as expected (address labels and individual recorded addresses). Physical devices and hosted comparisons pending.

### Ops audit visibility correction | demo and production verified

- 31 December 2026 UTC: [PR #61](https://github.com/ketangan/student_enrollment_portal/pull/61) merged as `f644428bf77c95e355955838565d302bba8e8b9b` with the identical tree to `2ef425f`. All five [PR checks](https://github.com/ketangan/student_enrollment_portal/actions/runs/53027244675) and [main checks](https://github.com/ketangan/student_enrollment_portal/actions/runs/53031101422) passed (9,030 main tests). Independent review approved; restored separate school edit coverage in the visual inventory.
- Demo web `dep-dcrbsa95efls73bfek30` and maintenance `dep-dcrbsah5efls73bfekv0` live on the merge. The 20:45 UTC scheduled run succeeded. Verified default, hide/show, page views only, three timestamps and clear filters in Chrome. Health, login, protected redirects and public form checks matched preflight.
- 31 December 2026 UTC: production maintenance `dep-dcrc8456e07s73csa94g` live at 21:08:08 via `codex/release-f644428`; web `dep-dcrc8gbrjlhs73f4sqb0` live at 21:09:45 by exact SHA. Both confirmed on `f644428bf77c95e355955838565d302bba8e8b9b` with auto-deploy off. The next scheduled run succeeded at 21:11:06; no manual job. Previous release: `71712c7`.
- All ten read-only production checks matched preflight: health, login, four protected redirects and standalone/embedded application and inquiry form controls. Verified the reported historical visits in the default Chrome audit list and with actor/date filters; hiding and restoring routine views preserved the filter and restored the original count. No submissions, payments or school setting changes during verification.
- Show routine views by default, including days with only list visits. Keep the existing 30-second grouping, expandable timestamps and optional Hide routine views filter. Display only; no changes to logging, stored history, tenant settings or schema.

### Request address consistency | prepared for CI, forwarding not approved for activation

- Combined with #62 on `cc1642e`: 555 targeted server checks and 51 Chromium cases passed. Migration checks run in CI. Keep the existing connection-based limit until the hosting provider confirms a dedicated public ingress boundary. Startup counts alone do not establish that boundary. No new infrastructure, configuration change or historical backfill in this release.

- One address source for rate limits, audits and new waiver records. Earlier waiver addresses came from a forwarded value and are not proof of identity. With no verified ingress configured, new records use the connecting peer, which can be a proxy. No historical rewrites, permission changes or new quotas.
- 568 local checks passed, including direct and simulated proxy requests, password and one-click flows, waiver capture, enrollment and booking. Hosted separation is unverified. Before activation, verify dedicated ingress separately on demo and production, including private traffic isolation and shared counters across workers. Do not infer trusted networks from sampled addresses. Verify on demo first. Remove the ingress setting to return to peer-only behavior.

### Ops login history and audit views | PR #60

- **30 December 2026, 05:04 UTC: live.** [PR #60](https://github.com/ketangan/student_enrollment_portal/pull/60) merged as `71712c77f7a643a6d649ad6ab617b14ee2a2748a`. Its tree matched the reviewed `d72c602`. [Main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/52679330578) passed all five checks (9,029 tests, including 352 browser and 45 migration tests). 515 overlapping targeted checks passed locally. No database migration or tenant activation.
- **Demo:** web `dep-dcq8ukss728c73a061e0`, maintenance `dep-dcq8ul4s728c73a0629g`. 05:00 UTC scheduled run succeeded. Checked protected redirects, public intake, the default filter, a three-view group and individual timestamps, and an older login failure without a reason. One-click success and failure covered by synthetic tests only.
- **Production:** web `dep-dcq913lg1s2s73fiumsg`, maintenance `dep-dcq90kjrjlhs73finvgg` pinned to `codex/release-71712c7`, automatic deployment off on both. The 05:05 UTC scheduled run succeeded. Health, login, four anonymous access redirects and both standalone and embedded application and inquiry forms matched preflight. Verified the Ops toggle with an empty filter, without accessing customer audit records. No real submissions, sign-in attempts, test payments or mail. Retain `80a14a4` for separately approved recovery.
- Separate staff calendar layout fix: let long date ranges wrap instead of moving New onto a second row on landscape tablets. Includes a fixed year-boundary browser check. No scheduling behavior changes.
- Eight ordinary-week screenshots matched unchanged main across school and workshop calendars in desktop, phone and tablet portrait/landscape Chromium emulation. Physical tablet and hosted staff calendar interactions not verified.
- Login history includes password and one-click outcomes. Signed in means authentication succeeded, not that the next page loaded. Unknown links, unassigned attempts and IP throttles stay in the Ops audit log without guessing a user. Older failures have no recorded reason. No credential or access changes.
- Unmatched input is not stored. An earlier password success may have ended with no workspace. A link open may be a mail scanner, not the intended person. The IP is the server-observed source, possibly a proxy.
- With rate limits enabled, each source and environment records one password throttle and one unknown-link failure per minute, and up to ten failures per recognized link per minute. This bounds audit volume only; ordinary password attempts and successful logins remain separate.
- At release, #60 hid routine page views by default (superseded by #61). Consecutive identical requests within 30 seconds on each results page can be expanded. Individual submission views stay visible. Counts and pagination use original entries. No history rewrites.

### Phases 4 and 5: production verification

**Configuration uplift closed 21 December 2026.** Phases 0-5 are complete for the approved scope. This entry supersedes the earlier pending CI, demo and promotion notes for #52-59. See the [roadmap follow-ups](roadmaps/configuration-consolidation.md#follow-ups-after-closure) for separate security, support, compatibility and verification work. No further promotion is pending for this release.

- **21 December 2026, 17:25 UTC:** verified live after approval and clear-window confirmation. Web `dep-dckm108u01pc73fg7vag` and maintenance `dep-dcklvrmgekts73au47f0` both on `80a14a4658a9ea863a70e5d5a2c84ef091dfded7`. Auto-deploy off for both. Maintenance pinned via `codex/release-80a14a4`. No new migrations or tenant activations. Retain `7e5306b` for recovery only with separate approval.
- [Main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50760552281): 5/5 green, 9,003 tests including 45 migrations and 348 browser checks. Local targeted run: 1,644 passes on the identical PR tree, not additive to CI. Same revision verified on demo with rollback-only synthetic inquiry and permission checks.
- Production read-only: health, login, standalone and embedded application and inquiry form controls, and four anonymous staff redirects matched the pre-release baseline. Retired onboarding wrapper returned 404 as intended. No 5xx in the observed 84-request hour. Scheduled 17:25 UTC maintenance succeeded in 40.4s.
- **Follow-up, 17:28-17:31 UTC:** all ten HTTP checks matched again. In Chrome, standalone and embedded application and inquiry pages showed fields and buttons without horizontal overflow at 1470 and 390 CSS pixels. With an existing Ops session, verified Ops and school dashboards, first-click and Escape on desktop and phone-width account menus and phone-width navigation, and school Billing & Plan rendering on desktop. Both live revisions reconfirmed. No 5xx in the later 81-request window.
- The next scheduled maintenance cycle (17:30 UTC) also succeeded in 57.3s. Not tested on production: fresh sign-in, ordinary staff permissions, submissions, checkout, payment processing or email delivery. No production test submissions or settings changes. Phone-width checks were emulated, not physical-device tests.

### Phase 5G separate Interest Form submissions

- **21 December 2026, 07:17 UTC:** #58 merged as `4cc34e7` after all five checks passed on `83a3734`. Verified the merge contents against the reviewed combination with #57. Main CI and demo verification are separate release gates.

- **Follow-up verification:** 551 targeted local checks passed (548 repository cases and three independent synthetic probes), including desktop and phone enrollment. Claude reviewed the revised rule. Require fresh CI and demo verification. Any hosted review of historic conversion consistency requires separate read-only approval; counts alone cannot establish cause. Prefer a forward fix because reverting restores earlier matching and failure behavior.

- **Shared email follow-up, PR #58.** Independent applications save normally. Where automatic linking is permitted, it requires exactly one inquiry at that school for the email, including past inquiries, and it must be unconverted. For repeat families, use Start Enrollment from the intended inquiry. [Admin](../core/admin/leads.py) uses the selected record, with the existing direct-enrollment restriction. [Conversion](../core/services/lead_conversion.py) protects prior links; no retroactive reconciliation. Verify siblings, explicit selection, retry and failed conversions before promotion. Do not infer a student from a generic contact name.

- **21 December 2026 UTC, prepared for CI.** The [Interest Form](../core/views_public.py) uses the [shared inquiry service](../core/services/lead_intake.py). Staff see one New inquiry per accepted submission even when a family uses the same email. Existing records, statuses and notes stay intact. The existing button disables during submission; separate successful requests, including intentional repeats, are distinct. Links, permissions, automatic mail, configured forms and authorized trial resumes are unchanged.
- **Local checks:** 347 passed with synthetic data and captured mail, including [two submissions](../core/tests/test_inquiry_access_browser.py) in desktop and phone Chromium (1280 and 390 CSS pixels). Historical trial migration excluded. No hosted checks or schema changes. Verify repeat inquiries and the saved link on demo before release. Prefer a forward fix; reverting would restore the old record-handling behavior. Do not combine or delete existing inquiries.

### Phase 5E booking notification preferences

- **21 December 2026 UTC, prepared for CI on `33dc490`.** Settings pages opened before individual booking notification choices were introduced must reload before saving. The [form](../scheduling/notification_preferences.py) rejects outdated submissions without changing saved preferences or sending mail. The current page still allows switching everything off. No migration, delivery or tenant configuration changes.
- **Local verification:** 423 targeted checks passed, then 72 overlapping checks after the text change and 16 visual inventory tests. Migration tests excluded. Desktop, phone and both tablet layouts reviewed in Chromium; [recovery](../scheduling/tests/test_notification_settings_browser.py) uses synthetic data. Hosted comparison and physical devices pending. Prefer a forward fix: reverting restores the risk of older forms overwriting newer choices. No data rollback needed.

### Phase 4 and 5 production preparation | December 21, 2026 UTC

- **Release rehearsal:** 1,633 targeted checks passed on `c3525e5` (five historical migration checks left to CI), plus 11 local probes including concurrent family submissions, stale editor permissions and rollback. [5G main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50749997067) first missed a tap during Saved messages navigation. The [browser test](../scheduling/tests/test_notification_settings_browser.py) now waits for that page load before tapping Edit. All 19 notification browser cases and 12 desktop repeats passed after the test-only correction. Require fresh PR and main CI, then demo verification. No production authorization.

- **Hold for final review.** Last recorded production web and maintenance: `7e5306b1fcdbf42d1f593c8326a4e3028b8f2129` (Phase 3A-D and demo naming, December 20 UTC). Supersedes earlier Phase 3 holds below; 3E deferred. Previously recorded web `dep-dck4f9om7kps73c1tt5g`, maintenance `dep-dck4ecss728c73a5scdg`, scheduled run at 21:30 UTC succeeded. Not a live pin check. Retain `codex/release-7e5306b`.
- **Scope since that release:** #52 retires only the old onboarding wrapper; #53 removes unused staff link data; #54 moves one display label into form configuration; #56 rejects obsolete notification forms; #58 covers household inquiries. #55 and #57 add checks and documentation only. 5H aligns intake permissions. No migration, provider, dependency, deployment, payment or job change identified. No activation or data edits planned.
- **5H Admin compatibility, prepared for CI:** existing Leads and Submissions bookmarks remain available for permitted reads. Changes and exports require editor authority and current access, subject to existing feature rules. Expired customer trials are read-only, without export. Demo dates do not change roles. Admin still selects the first active school membership. Retain support, billing, recovery and historical access. Reverting 5H would restore the older permission behavior; prefer a reviewed forward fix.
- **Combined candidate:** 245 overlapping targeted checks passed on `1ed132b` based on `4cc34e7`, including old Ops saves, notification preferences, Inventory, role changes, school isolation, inquiry conversion, billing and program display. Documentation only since this run. Require fresh CI on the PR and resulting main revision, not just this rehearsal.
- **Local evidence:** the 761-check rehearsal predates the final 5G and 5H changes. On the corrected 5H code, 801 targeted checks passed (two historical migrations excluded), including simulated billing returns, role and expiry transitions, and synthetic family journeys. Only Inventory tests and the roadmap changed when rebasing onto `4cc34e7`. 16 visual inventory checks passed. Compared eight synthetic role states in Chromium at 1280x900 and 390x844: all eight editor images identical, all eight viewer images changed as expected. Hosted comparison, physical devices and live provider returns not verified. No production candidate authorized.
- **Before promotion:** require reviewed PRs, green CI on the exact final main commit, identical reviewed contents, matching demo services and successful scheduled maintenance. Verify retired and embedded URLs, repeat families, school-scoped links, display and billing. Test changes to records only with isolated, approved fixtures and blocked delivery; keep old-form rejection local. Check phone and desktop, plus both workshop tablet orientations. Do not use a rehearsal branch for release.
- **Release and recovery:** confirm both live revisions, auto-deploy off, clear cutover window and separate approval. Follow [revision checks](demo-production-separation.md#production-revision-check). Verify health, both service versions, next scheduled job, error rates, public and embedded intake, protected navigation and billing read views without submitting or sending. Stop on mismatched revisions, failed jobs, routing errors or unexpected writes. Prefer a reviewed forward fix. Reverting would restore older inquiry and notification behavior; only restore both prior pins with approval. No data replay or historical edits.

### Phase 5B school record links

- **20 December 2026, prepared for CI on `f74f48c` after Phase 4 (#52).** The 5A source review found no consumer for Django Admin URLs in school Leads and Submissions rows or detail contexts. The [row builders](../core/views_school_common.py) now require the school already supplied by both list views. No displayed link, route, access rule, email or record changed. Restore the removed context values and helper signatures together if needed; no data rollback.
- **Verification:** [converted lead and submission links](../core/tests/test_school_admin.py), Admin scoping, inquiry access, notification URLs and [record pages](../core/tests/test_record_pages_browser.py): 101 targeted tests passed, including Chromium at 1280 and 390 CSS pixels with mouse and touch emulation. Claude reviewed the code and strengthened regression test in VS Code. No hosted checks or full regression.
- **Deferred after 5A:** verify old scheduling and notification form callers, deployed versions and rollback support before refusing old saves. Preserve Inventory defaults until mapped. Keep inquiry entry points separate pending a record-handling and delivery decision. Preserve Django Admin deep links, billing returns and recovery access until equivalent workflows are verified. No other retirement approved.

### Demo naming

- **Enrollment Request Demo**: align the application and inquiry page titles and logo labels. New local integrated fixtures read the same configured name. Existing school records, program choices and URLs are unchanged. Hosted verification pending.
- **Studio Booking Demo** is the companion activity-studio name for Phase 4, not a rename of an existing customer or a new tenant.

### Phase 5C single-form program display

- **Local review only, base `f74f48c`.** A single-form school can supply `form.fixed_program_label` in its [structural form configuration](../configs/schools/torrance-sister-city-association.yaml). Preserve the existing "Student Exchange" text after assigned programs, class and dance fields but before legacy interest answers. Missing, blank, non-text and multi-form configurations have no fixed label. This does not assign a program or change intake, search indexes, historical records or email.
- **Checks:** 447 targeted PostgreSQL and Chromium tests passed, including [display precedence](../core/tests/test_models.py), [staff pages, print and CSV](../core/tests/test_school_admin.py), [school-scoped and multi-school Admin search](../core/tests/test_admin.py). One unrelated historical migration test excluded. Claude reviewed the diff in VS Code; no blockers. No hosted verification or full regression. Ship or revert the configuration and reader together; no data migration. Keep workshop wording, demo routing and reset safeguards unchanged.

### Phase 4 local validation and trial page removal

- **20 December 2026, local only, base `7e5306b`.** [Validation scope and prior runs](roadmaps/configuration-consolidation.md#phase-4-product-validation-and-sales-demos). Individual attendance for group classes is future work, not a tested capability. No new sales tenant.
- **Public URL removed:** Ketan retired the two-column onboarding copy. After release, `/schools/<slug>/trial/` returns 404 for every school. No application callers found. The school's public site uses `/lead/?embed=1` directly; the standalone `/lead/`, external scheduling handoff and integrated booking remain intact. Historic links and bookmarks have not been ruled out. No schema, data, settings or provider changes.
- **Closeout:** 387 targeted PostgreSQL and Chromium checks passed, zero skips, plus 16 visual inventory tests (fingerprint `052c68efad63`). Browser fixtures used two loopback origins, captured mail and simulated payments. Inspected desktop and phone captures. Claude reviewed the removal in VS Code and found no blockers. Not a full regression or hosted comparison.
- **Pending release:** CI and demo checks of the retired URL, embedded and standalone forms, and separate enrollment inquiry. No live submissions. Restore the route, view and template together with their tests and design baseline if an active external dependency is found; no record changes required.

### Phase 3c booking terms and paused intake

- **December 20, 2026 UTC. [PR #49](https://github.com/ketangan/student_enrollment_portal/pull/49) merged as `992e750`**, on `9f5aca8`. [Scope and decisions](roadmaps/configuration-consolidation.md#phase-3-school-admin-self-service). No schema, customer settings, default price, payment provider or messaging changes. No production authorization.
- Initial CI identified a stale studio-block test double. It now checks that public workshop listings require open intake. 107 focused tests passed. [Five checks passed](https://github.com/ketangan/student_enrollment_portal/actions/runs/50646100856) on `7feac4c`; the merge has the identical tree. Main CI and demo checks are separate.
- Reproduced an intervening multi-room trial fee change and a stale party quote during checkout recovery. A changed price or closed offering now requires a fresh review rather than accepting stale terms. Previous orders, payments, tax breakdowns and consumed inventory retain their evidence.
- **Approved pause behavior:** while new direct reservations are paused, eligible unpaid workshop and party holds can be edited, including moving to an available session or slot. Recheck availability, stock, publication, account and terms. No new reservation, checkout or extra hold time. Expired holds and active checkouts are ineligible during the pause. Module disablement remains separate. Confirmed balance servicing is unchanged.
- **Verification (overlapping runs):** 816 targeted PostgreSQL tests passed on the 3a base (one historical migration test deselected); 33 customer edit checks passed after adding moves. On the merged 3b base: 141 targeted PostgreSQL and 46 browser/receipt checks passed; 360 JS and 16 visual contract checks passed. Claude reviewed the source in VS Code, no blocker. Inspected paused receipt captures on Chromium at 1280x900, 390x844, 768x1024 and 1024x768 CSS pixels. Synthetic data, simulated payments and mail only. No full regression; matched hosted holds, physical devices and real providers unverified.
- Before release, require CI and demo verification. Keep session trial fees stable from 30 minutes before rollout until 30 minutes after all previous workers stop issuing quotes: older tokens cannot establish what an older page displayed. For rollback, hold fee edits and revert code only; never reprice existing orders. Reverting also restores the previous inconsistent pause behavior, so review outstanding holds first.

### Phase 3b local review

- **December 20, 2026 UTC. [PR #48](https://github.com/ketangan/student_enrollment_portal/pull/48) merged at 06:51 UTC as `9f5aca8` after [five successful checks](https://github.com/ketangan/student_enrollment_portal/actions/runs/50590882320) on `61b0c60` (identical tree)**, based on merged 3a `f58c921`. No migration, tenant edits, publication, payment or email policy changes. [Workflow and prerequisites](roadmaps/configuration-consolidation.md#phase-3-school-admin-self-service). No live school opted in. [Main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50593307385) and demo verification pending. Production held.
- **Scope:** scheduling-led studios can reuse Students & families for recurring group rosters. Existing schools retain program-filtered enrolled search. Roster editing requires school-wide setup authority; location-restricted managers no longer enter this editor. Staff lacking the required authority no longer see group editor actions. No new admission rights. Preserve existing bookings, cancellations, financial history and single-occurrence edits.
- **Verification:** 943 targeted checks on `f3e7162337ba`, then 22 overlapping roster and synthetic workshop checkout checks after test-only additions (`972ee0eb9583`); 358 scheduling JS and 16 visual contract checks passed. Local PostgreSQL, synthetic mail and payments, no full regression. Claude reviewed the source in VS Code; no release approval implied. Compared mixed-school Chromium captures locally with `c0df9ea` at 1440x900 and 390x844: four exact matches (calendar, selected student). Open results differed at rounded edges (21 and 8 pixels on repeat); edge variation also reproduced between runs of the same revision. Not approved as matches. Inspected the new directory picker and recurrence captures at both sizes.
- **Release gates:** review role impact and 3a dependency, run CI and demo checks on the proposed build, and confirm the appropriate roster source before onboarding. No hosted directory fixture or physical-device comparison yet. To revert, withdraw any new directory configuration before reverting the code; retain student, household and reservation records and verify servicing access.

- **After merge:** [3b main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50593307385) passed all five checks at `9f5aca8`. Demo not independently verified. Production held.

### Phase 3d email routing and preferences

- **December 20, 2026 UTC. Review only**, developed on `9f5aca8`, integrated locally with merged 3c at `a4a788f`. [Routing and compatibility](roadmaps/configuration-consolidation.md#phase-3-school-admin-self-service). No migration, hosted configuration change, backfill or new switch. The submission test command now checks the actual route and reports counts. If recipients change during rendering, skip the affected send; earlier deliveries in a batch cannot be recalled.
- **Verification:** 804 targeted PostgreSQL checks and 41 browser/receipt checks passed. The [desktop and phone inquiry journeys](../core/tests/test_client_browser.py) save recipients, submit a tour request and check the stored lead and local mailbox. After adding four no-replay cases, 51 overlapping [financial notification checks](../scheduling/tests/test_financial_notifications.py) passed. Synthetic data and providers only. Claude reviewed source in VS Code. No full regression, hosted comparison or physical-device verification.
- **Wording decision:** only a valid, explicit Save activates inactive booking event wording. Preview and test delivery do not. No change to ordinary saved messages, the school switch, preferences, activation dates or previously captured mail.
- **Follow-up verification (overlaps prior coverage):** 331 targeted PostgreSQL checks passed (`32fe5ceacd09`, five browser/migration cases excluded); 32 Chromium notification checks passed (`70aed1862127`, eight warnings). Includes master on/off, preference on/off/missing, staff defaults, paused queues and new confirmations after restore. Claude reviewed the follow-up in VS Code, no blocking findings. Eight existing workspace/editor comparisons matched retained local references. Inspected the new notice at 1440x900, 390x844, 768x1024 and 1024x768; no prior reference for that state. Hosted comparisons and physical devices pending.
- **Before rollout:** require CI, demo checks and explicit approval of delivery differences. With separate read-only authorization, count schools per environment and inactive booking event type, including staff cancellations and changes: standard wording and custom-message subjects replace inactive defaults until saved. Separately count branding off with enabled, dated additional-payment or refund preferences and corresponding inactive wording. Newly captured receipts can now pass the existing evidence check. Existing evidence-free notices stay blocked. [Appointment reminders](../scheduling/tests/test_appointment_reminders.py) correct unresolved placeholders. Check comma-separated inquiry fallback destinations, now parsed as separate addresses.
- **Rollback:** revert code only. This does not undo explicit saves. Retain preferences, templates, ledger, activation evidence and captured messages. Never replay suppressed mail. Reverting could block future receipts again for the combination above.

### December 20, 2026 UTC: Phase 3a merged, production held

- **Merged** as `f58c921` after all five PR checks passed on `c0df9ea` (identical tree). [Main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50589975589) passed; demo verification pending; no production authorization. Based on `94f149c`. [Forms > Programs](../templates/school_admin/settings.html) manages bound enrollment programs and session limits. Booking offerings stay separate. The [shared controls](../templates/school_admin/includes/placement_options.html) explain required review instead of implying auto-placement will run. No rewrite of preferences or historical records.
- **[#47](https://github.com/ketangan/student_enrollment_portal/pull/47) verification:** 1,399 targeted PostgreSQL checks passed on the revised branch, including provisioning, staff moves, capacity, permissions, intake, scheduling, workshop and browser tests. 16 JS visual checks passed. Not a full regression. Claude reviewed the source in VS Code and found no blocker for draft CI; this is not deployment approval.
- **Parity:** compared synthetic music-profile Programs, program add/edit, session add/generation and submission list/detail/edit locally against the production code tree (`004d03d`, identical to `94f149c`). All 16 Chromium captures matched byte for byte at 1440x900 and 390x844 with identical inputs. Four above-limit staff reassignment cases across both music profiles passed on both builds. No hosted submission or physical-device testing.
- **Staff compatibility:** names remain plain; use Edit (scroll across the table on narrow phones). An editor with a form open can finish a valid move after public intake closes. As in production, a fresh edit with a closed required selection needs an available choice before saving. Fresh selectors omit closed choices; new intake still uses strict placement. Invalid, deleted, wrong-school and wrong-form destinations are not valid moves. No change to manual status or messaging. Review-required schools no longer display a misleading On status. Hosted comparison and physical devices pending.
- **Before promotion:** review demo capacity differences and staff-visible changes including the simplified booking workspace link to Forms. Main deploys demo automatically. Production approval is separate.
- **Preflight:** read-only, revision-checked production and demo comparisons on the current releases (aggregate checks, not the new command). Legacy thresholds and DB limits differ. No migration: preserve the existing unlimited manual workflow, links, stored preferences and New status. An unlinked legacy selection may still yield different messaging between music profiles. No hosted submissions, configuration writes or activation.
- **Release controls:** [3a reconciliation](roadmaps/configuration-consolidation.md#phase-3-school-admin-self-service), review staff-visible changes, require green PR and main checks, matched demo web and worker, then verify both production pins, maintenance and read-only intake. No promotion of later work. No DB rollback needed.

### December 20, 2026 UTC: Phase 2 production release

- **Live and verified by 02:53 UTC.** [PR #46](https://github.com/ketangan/student_enrollment_portal/pull/46) supersedes the blocked #45 build below. Five checks passed on both [PR](https://github.com/ketangan/student_enrollment_portal/actions/runs/50566559636) and [main](https://github.com/ketangan/student_enrollment_portal/actions/runs/50569251430). Main `94f149c701818bdb84652f2b427c543eab511ecc` has the same tree as the tested PR head `004d03d`.
- **Demo** web `dep-dcjk0e5bedkc73ba67q0`, maintenance `dep-dcjk0edbedkc73ba68lg`: both on the reviewed commit; scheduled maintenance succeeded. All 14 anonymous HTTP status and form-control comparisons matched. Checked first clicks and Escape on school, scheduling, workshop and Ops headers, including phone and workshop tablet emulation. No hosted Ops error row was available to expand; covered synthetically.
- **Production** maintenance `dep-dcjk42e1egvs73buetu0` on `codex/release-94f149c` and web `dep-dcjk4gm1egvs73bugc70` by explicit SHA. Confirmed both live revisions and both auto-deploy switches Off. Scheduled 02:50 UTC maintenance succeeded (50.9s). No migrations, school activation, tenant settings edits or manual job runs. Previous pin `codex/release-46759d6` retained for reviewed recovery.
- **Read-only verification:** all 10 production HTTP status and control-count comparisons matched, including health, login, public and embedded application/inquiry, and restricted routes. SBMC forms had no horizontal overflow at 1470 and 390 CSS pixels. Signed-in SBMC and Ops account menus and mobile navigation opened on the first click and closed on Escape. Render's initial last-hour request breakdown showed no 5xx. These checks do not establish pixel parity, physical-device behavior or actual delivery. No real submissions, payments or test emails.
- **Pending:** hosted application-fee callback verification (no fee on the designated demo). Synthetic callback test accepted for this release. No live payment or provider test authorized.

### Phase 2 first-tap correction

- **PR #46 follow-up:** first run passed the disclosure checks but both synthetic party-edit journeys missed the confirmation button. Reproduced locally: the [notification script](../static/scheduling/booking-edit-fields.js) replaced the server's price-review action label on load. Keep that label for reviewed changes, retain the ordinary Save / Save and notify behavior, and [assert after initialization](../scheduling/tests/test_party_lifecycle_browser.py). No booking, email or financial policy changes. 127 targeted checks, 21 JS checks and two additional phone and tablet synthetic journeys passed. Counts overlap the initial verification below.

- **Candidate, not yet deployed.** A single parser-blocking load of the existing small disclosure handler in the [staff header](../templates/ui/app_header.html) replaces four deferred loads. The first menu and audit controls cannot be rendered before handler installation on a successful fetch. A slow fetch can delay staff header rendering. Public intake, settings, payments and notification rules unchanged.
- [Slow-script test](../core/tests/test_ops_audit_browser.py) failed on the previous layout and passed after the correction. Local verification: 356 targeted checks, 19 JavaScript checks and eight additional synthetic browser menu checks across school, booking and instructor layouts. Reviewed the existing visual inventory; no new screen, state or visual baseline. Chromium emulation only, not physical devices.
- Require fresh PR and main CI, matched demo builds and hosted checks. Authorized window after verification, outside cutover/import or activation work; no tenant activations. Synthetic application-fee callback coverage accepted for this release; hosted payment callback verification remains pending.

### Phase 2 combined release rehearsal

**Merged to main; production held.** [PR #45](https://github.com/ketangan/student_enrollment_portal/pull/45) at `b146bcc46441a506a0a71893054486949192d0f9` includes [#44](https://github.com/ketangan/student_enrollment_portal/pull/44). Do not merge both independently. Compared with [production](#december-19--application-intake-and-phase-1-promotion) at `46759d6`: nine commits, including the test and tracker follow-up to `70a91cb`. No schema migration, dependency, deployment configuration or school YAML changes.

- **CI evidence:** [All five PR checks](https://github.com/ketangan/student_enrollment_portal/actions/runs/50554852637) passed: 8,460 application, 307 browser, 45 migration, 357 scheduling control and 16 visual comparison contract tests. No migration drift. The proposed merge tree matches the locally tested tree `335f1f764437a847950574d2b98449d3bfc25885`. Comparison contract tests are not a hosted UI comparison.
- **Render preflight (release metadata only):** all four services last deployed `46759d6e02a43e392b49bdd5a8259efee7a2ccb8`. Demo web and maintenance follow main after CI. Production auto-deploy is Off for both: web follows main, maintenance follows `codex/release-46759d6`. Do not deploy latest or rebuild the old maintenance branch for promotion. Recheck both settings immediately before promotion, target the same verified main commit on both services and retain the old revision for recovery.
- **December 20, 00:25 UTC:** merged as [35a0ea2](https://github.com/ketangan/student_enrollment_portal/commit/35a0ea23cce40c7d4633f6131c8a93dc953359cd), both parents and tested tree verified. [Main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50559198811) started. This is not confirmation of deployment.
- **Preflight on the previous release:** read-only, environment- and revision-checked PostgreSQL transactions on demo and production. Compared existing settings, effective forms, program options and aggregate obligations against the changed rules. Not a run of the new command. No access mapping, pricing, payment or configuration changes. The intended direct Inventory restriction affects a demo workspace without inventory dependencies. Workshop inventory stays available. Existing missing demo form configurations predate the change; do not count those screens as verified. A stale sandbox checkout remains unresolved; no provider operation or reconciliation performed. No production intake or payment hold identified. Keep details outside the public record.

- **Initial local verification at `70a91cb`:** 2,434 distinct repository cases passed (2,319 application, 112 Chromium, three migration), one failed (resolved below). Targeted, not full regression. Nine additional temporary checks passed: six synthetic configuration comparisons and three workshop edits with inherited, On and Off access. No hosted reads of school settings, live provider calls or mail delivery.
- **Approved follow-up:** keep the [form](../scheduling/forms.py) refusal when a booking arrives during editing and makes the catalog choice unavailable. The [regression test](../scheduling/tests/test_workshop_workspace.py) now checks a stale save is refused without a partial edit or audit entry, then a fresh edit saves with one change entry, preserving the booking and catalog state. No application changes. Claude reviewed the updated test; 201 targeted checks passed across workshops, setup, [Inventory access](../scheduling/tests/test_inventory_access.py), stock controls and workshop production profiles. These reruns overlap the original selection; do not add the totals.
- **Manual, synthetic only:** public entry, required fields, submission, stale embed after closing the last program, no form, preserved history, independent booking navigation and restored submission. Exactly two accepted submissions, no duplicate draft, no messages. Two-tab Ops approval conflict, blocked Inventory pause with unfinished materials, empty scheduling On/Off/On and blocked confirmation after a location and closure arrived. Saved team and reservation retained, no new grants. Follow-up: the last refusal correctly explains servicing below a generic “Unexpected access fields” alert. Desktop and responsive emulation (390×844, 768×1024 and 1024×768 across selected journeys), not physical devices.

- **Release blocked on main:** [browser job](https://github.com/ketangan/student_enrollment_portal/actions/runs/50559198811/job/156005619389) failed on the [Ops error details check](../core/tests/test_ops_audit_browser.py#L100) at 390x844 (306 passed, one failed). Both application partitions and migrations passed; aggregate check failed. After failure, Render still reported `46759d6` for both demo and both production services. No rollout, live configuration edits or post-release verification.
- **Diagnosis:** CI trace shows the first click overlapping the deferred [disclosure script](../static/pontora/disclosure.js) loading in the [Ops layout](../templates/ops/base.html). Local targeted tests on the identical application tree: 284 passed, six Ops browser cases passed, eight additional normal/CPU-slowed phone repeats passed. A temporary isolated test delaying the script reproduced the missed first tap; the second tap and the after-load control worked. The script, Ops base, error template and failing test were unchanged from the prior release. Fix and exercise the early interaction before retrying promotion. Do not relax the assertion.
- **Pending:** pre-release demo public entry checks only, not post-deploy comparisons. Application fee completion after closure covered with simulated provider responses only. No hosted sandbox callback or production verification. Reconfirm the approved revision, window and no conflicting cutover before promotion.

**Promotion sequence (not authorization)**

1. Review the final diff from the deployed revision, including all intervening commits, check migration drift and require green combined PR and main CI. Do not reuse these results for a changed revision. Merge to main triggers demo deployment, not production approval.
2. Before either rollout, obtain separate permission to compare each affected school against its agreed rights using the [read-only comparison](#package-b-inventory) on the candidate. Resolve every hold, including legacy route loss, stock/catalog obligations, pending payments, exceptions and trial terms. Verify actual program/session availability, tour gates, issued links and fee servicing separately. Synthetic defaults are not live mappings. Do not change grants or activate services as part of deployment.
3. Verify the exact build on demo web and maintenance; repeat representative enrollment, mixed and workshop journeys, visual comparisons and tablet checks. Exercise an in-progress application fee across intake closure with a sandbox callback on an approved isolated fixture. Local simulated provider tests do not establish hosted checkout or delivery.
4. Obtain explicit production approval for an exact SHA and window outside workshop cutover/imports. Reconfirm both pins, backup readiness and environment checks. Stop on drift. Pin web and maintenance to the same approved build. Verify health, login, staff history, public and embedded intake, applicable booking entry, scheduled runs and error rates without customer writes. Record IDs, time and results here.
5. On unexpected access, missing intake, servicing failures or notification changes, stop and escalate. Prefer a reviewed forward fix. Before an authorized rollback of both services, reconcile every saved Ops decision: older code can reopen Inventory and will not undo workspace activation. Preserve records and payment evidence.

### Phase 2e public application entry

Local, on top of `8355bae`. Public school and booking links (including the trial receipt), school dashboard, Settings, submission list, Django Admin shortcut, inquiry confirmation and tour approvals now reflect the usable application entry. Keep inquiry links, booking, exports, historical submissions and separately authorized staff forms. No commercial switch, migration or changes to hosted settings.

- **New intake:** require a configured form after overrides, waiver and multi-step checks. When the school requires program selection, check availability across the required steps. No programs: show a notice on direct and embedded entry instead of collecting details. Respect tour-only gates. A viewer cannot prepare an enrollment draft. Editors can still prepare a link on lead detail when open.
- **Existing work:** preserve submitted records and family answers on Start enrollment. While closed, do not create or renew lead drafts. An unexpired draft can reopen with its saved answers if the form remains; program validation still applies. Without the form, retain its contents for restoration. Existing frozen quotes retain an explicit Review payment action on resume, with no provider call on resume itself. Keep the existing payment, confirmation, webhook and reconciliation paths. Do not remove the whole school configuration. Legacy intent-only attempts without a quote still need their original confirmation route or support; do not infer completion from a webhook.
- **Verification:** On `ea1f30f` plus app/test diff `94136a29796d`: 1,256 targeted passes, 30 Chromium browser passes and 136 separate instructor checks. Synthetic school enrollment, inquiry, tour, booking, application payment, callback, permissions and draft checks only. Claude’s independent review flagged direct entry with unavailable programs and existing draft continuity. Both resolved on re-review before the final empty-state wording, link guidance and query-order cleanup.
- **Visual review:** Local fictional references only. On `94136a29796d`, 12 selected admin and 10 school pairs unchanged vs `7dde715`. Before final wording cleanup (`69cd9d296c2c`), 12 of 14 shell pairs unchanged vs `c701b7f`; both Settings differences show Package A’s School Email Delivery label. No auto-approval. Unselected reference pairs pending (76 admin, 82 school, 56 shell). Synthetic open/closed/restored checks at 1280×900, 390×844, 768×1024 and 1024×768 in Chromium; payment review and no-program notice at 1440×900 and 390×900.
- **Release:** not approved for rollout. No hosted comparisons, physical-device checks or full local regression. Before rollout verify mappings, existing links, payment servicing and enrollment, booking-only and mixed profiles on the reviewed revision. Ops onboarding material and welcome mail are separate from staff intake; check their links before inviting a booking-only customer. Reverting code restores the former link and draft behavior; do not alter existing records.

### Phase 2d team access and workflows

Local only, extends the empty-workspace checks below. Ops > Schools > School access now previews the saved team including restricted and inactive members. Requires an active all-location manager; rechecks assignments, grants, account and commitments on confirmation. Locations and rooms are retained. Manage available features uses the existing protected writer in Ops. Old bookmarks redirect; accept authorized in-flight forms through the same writer until links migrate and tokens expire. No new entitlement, migration or provider action.

- **Limits:** Off is for uncommitted workspaces, not a stop button for operating schools. Reservation or booking payment history blocks both directions, even after settlement. Pending refunds, checkout attempts, lessons, unexpired trial links, messages, other linked activity, publication or configured workflow risks also hold the change. Keep existing service available. Never delete data or switch off Inventory to force a transition.
- **Checks:** 583 targeted passes including migration compatibility, access, trial checkout and refund tests; 22 browser passes in Chromium desktop, phone and both tablet orientations. Claude found no blocker in team and workflow changes; the old bookmark redirect was added afterward. Six local access comparisons against the prior activation reference: four unchanged, two editor differences (hold explanation, one additional phone line). No automatic approval. New grant and error states captured separately.
- **Release:** no full regression, hosted comparison or physical device check. Keep hosted activation on hold pending approval, CI, mapping, demo and cutover review. A code rollback does not revoke saved authority. Review each change separately, preserve commitments and escalate blocked reversals.

### Phase 2d empty workspace access

Local only, based on `3e5a672`. No migration or hosted changes. After preparation, Ops > School access > Edit access > Scheduling & Booking. Review and confirm separately from plan and Inventory. For first activation choose an eligible local school owner; confirm the username and all-location authority. No new login, workflow grant, price, trial start, public booking or email. For a previously assigned team, require a single active all-location scheduling owner. Off retains that membership; restore uses the same account. The link on the active workspace opens the existing superuser grant form.

- **Hold:** account restrictions, pending activation, implicit or active Inventory, configured workflows, linked records or a public school page affected by the switch. No override by direct request. Multiple staff, restricted or inactive managers and orphaned active workspaces require support review. Never clear history, alter publication or remove staff to qualify.
- **Verification:** 489 targeted passes including concurrent approval, a competing cross-school affiliation, a confirmed reservation, staff access with public intake closed and migration compatibility. Claude's independent source re-review found no blocker. 18 targeted Chromium cases passed (desktop, phone, tablet portrait and landscape emulation). The six local comparison pairs against the provisioning reference showed two unchanged demo-fixture screens and four changes from the workflow setup link and hold explanation on desktop and phone. New first activation, pause and restore previews captured separately. No automatic approval. Hosted and physical checks pending. No full regression.
- **Release:** hosted activation remains on hold. Require separate approval, green CI, customer mapping review, demo checks and a cutover check. If backing out, review each confirmed grant first. A code rollback does not undo saved authority. Only use reviewed Off on eligible empty workspaces; otherwise preserve servicing and escalate. No deletion.

### Phase 2d inactive scheduling setup

Local step based on Package B `7d6063b`, not activation. Ops > Schools > School access > Edit access: select a reason and Scheduling & Booking > Prepare inactive workspace, then review and confirm separately from plan or access changes. Only for active schools without a profile or a conflicting Inventory setting. No schema migration. No staff assignment, new grant, public booking, trial start, payment or email change.

- [Tests](../core/tests/test_ops_access.py): 290 targeted passes including PostgreSQL concurrent confirmation (one profile and one audit), stale approvals, access, migration, school isolation, location restrictions and design checks. Independent review found no blocker for inactive setup. If authorized synthetic instructor seeding is needed, run it before preparation: the review command skips existing profiles.
- [Chromium](../core/tests/test_ops_access_browser.py): 61 passed and four new cases failed during fixture setup. Corrected setup order; all ten Ops cases passed on rerun including the four at 1280x900, 390x844, 768x1024 and 1024x768. Local fictional Ops comparison with Package A: two matching pairs, four changed (Inventory summary text and new Inventory selector shifting the form, desktop and phone). New setup review and saved states captured separately. No automatic approval. Hosted and physical-device comparisons pending; no full regression.
- Hold activation until initial authority, protected grants, explicit Inventory review, readiness, safe pause and restoration are covered. If backing out, leave prepared workspaces inactive; do not delete them or undo other school settings.

### Package B Inventory

Comparison and pause checks in `7d6063b`: 169 targeted passes, then 14 focused passes after extending the hold to bookings under payment review. Independent review found no blocking issue. This did not approve or apply any school mapping.

Local only, based on Package A `b730bed`. No hosted reads or writes for this change, schema migration, or customer mappings. In Ops, review and confirm Inventory under School access. Off closes staff catalog and stock access while retaining reservation history. On restores access subject to existing permissions; neither action changes per-location stock enforcement.

- Refuse Off on outstanding stock claims, unfinished manual or material bookings (including payment review), incomplete deliveries or **any** offering linked to a catalog, even unpublished. The editor cannot safely unlink catalogs with usage history. Do not detach records to force a transition. A supported way to retire these dependencies needs separate review.
- **2c comparison:** `python manage.py compare_school_access --school <slug> --environment local --leads on --scheduling off --inventory off` illustrates one explicit proposal. Supply all three choices from the reviewed agreement. Output contains settings and counts, no customer records. Exit nonzero means hold; zero is not authorization. Before 2c, workflow omissions did not close staff routes, so some existing staff can lose access even with no settings change. Verify grants, enrollment permissions, public forms, billing terms and exceptions separately. Obtain separate authorization for each hosted environment and migration. No automatic conversion.
- PostgreSQL verification: 169 targeted passes including read-only enforcement, manual stock protection and historical preservation; Claude re-reviewed in VS Code with no blockers. Additional payment-review case added after review.
- **Before any rollout:** obtain approval for a read-only comparison per environment. Check unmapped profiles, explicit overrides and effective workflow defaults against existing catalog links, stock records, active claims and deliveries. Hold promotion for any mismatch or uncertainty until access and ongoing servicing are reconciled. Verify hosted screens after demo deployment. To restore access, review the previous value and confirm it in Ops; a code rollback alone will not restore the access decision and could ignore an explicit Off.
- Synthetic local verification: 814 targeted passes, then a clearer dependency warning and a touch navigation assertion. Final code: 76 focused checks (including repeat coverage) and 37 Chromium scenarios passed. [Staff and Ops](../scheduling/tests/test_inventory_access.py), [history and completion](../scheduling/tests/test_completion.py), [access round trip](../scheduling/tests/test_inventory_control_browser.py). Desktop 1440x900, phone 390x844, tablet 768x1024 and 1024x768 emulation. Physical devices and hosted comparisons pending. No full regression. Independent re-review confirmed the history and markup fixes and flagged the linked-catalog limitation above.

### Package A local verification

All five PR checks passed at `b730bed`. Draft; not merged.

19 December 2026 · Phase 2a/2b, based on `46759d6`. Ops now explains access and previews validated plan and exception changes before confirmation. No automatic conversion to the three commercial controls, scheduling activation, outbound delivery or provider setup. No migration or hosted settings changes.

- [PR #44](https://github.com/ketangan/student_enrollment_portal/pull/44) review follow-up: reject already expired returns to Trial and warn about linked subscriptions. Verified a workshop plan change against actual staff report and workspace access before and after confirmation.
- Local synthetic checks: 731 targeted passes; two browser-only skips covered by the separate 31-pass Chromium selection. One unrelated historical trial migration test excluded. No full local regression. Covered inquiry access off/on, restoration, stale edits, permissions and representative enrollment, music and workshop configurations.
- Desktop and phone: all 14 existing comparison pairs differed (raw field removal, required plan, layout shifts and a create-error button matching the hover color). Six new captures have no earlier counterpart. Review preview captured separately. No automatic approvals. Tablet portrait and landscape were emulated for workshop; physical devices unverified.
- Captured new trial error and subscription warning states at desktop, phone and both tablet sizes locally. Independent re-review found no remaining blocker. CI, hosted comparison and release authorization pending. Before release, recheck access parity on the reviewed revision. For rollback, retain existing school records and overrides; reverting code does not reverse confirmed access edits. Review those individually against the audit trail.

### December 19 · Application intake and Phase 1 promotion

- New applications require a configured form. Preserve optional answers,
  existing records, issued links and in-progress fee reconciliation. No new
  entitlement, schema or deployment setting in [#43](https://github.com/ketangan/student_enrollment_portal/pull/43).
  Independent review approved. 840 targeted and 41 browser checks passed.
  All five checks passed on [PR](https://github.com/ketangan/student_enrollment_portal/actions/runs/50524032026)
  and [main](https://github.com/ketangan/student_enrollment_portal/actions/runs/50526596795).
  The merge tree matched the reviewed head. Demo web `dep-dcjdiie7bikc73evnai0`
  and maintenance `dep-dcjdiie7bikc73evnbdg` verified, including hosted public,
  embedded and staff intake checks and a successful scheduled run.
- Production from `31c6351` to `46759d6e02a43e392b49bdd5a8259efee7a2ccb8`,
  web `dep-dcjdorss728c73814i70`, maintenance `dep-dcjdp4cs728c73815cv0`
  pinned to `codex/release-46759d6`. During the public hold the Resume service
  link started the pinned worker build before web verification. No scheduled
  run occurred in the migration interval. Treat Resume as an immediate action.
  Core 0090/0091 and scheduling 0083/0084 verified. Reviewed school preferences
  initialized once and independently checked with no change to the master switch.
  Do not reverse financial records or replay deliveries on rollback.
- December 19, 2026 UTC: scheduled maintenance started 19:40:33 and succeeded
  in 49.5 s. Public access restored at approximately 19:41. The next scheduled
  run started at 19:45:01 and succeeded in 42.3 s. Internal checks
  returned 200 during the hold; the external maintenance response was 503.
  All 11 post-release HTTP and form structure checks matched the baseline.
  Chrome desktop and 390 x 844 emulation: public and embedded forms, trial
  frame and authenticated staff intake rendered without horizontal overflow.
  No test submissions, live charges, delivery tests or physical device checks.
  Provider-side callback delivery and inbox receipt were not independently tested.

### December 19 · Payment continuity (Phase 1f)

- [PR #42](https://github.com/ketangan/student_enrollment_portal/pull/42) · [Verification and open decisions](roadmaps/configuration-consolidation.md#phase-1f-review-record).
  [PR CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50513414708)
  and [main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50516278864)
  passed. Demo web and maintenance verified on `0b390bf`. No migration in #42
  and no live payment test. Production promotion tracked separately.
  Demo session-based trials show the current fee before booking; existing holds retain their quote.
  Subscription cancellation and replacement handling is shared, not demo-specific.
- Before release, check the [workshop payment handoff](workshop-production-enablement.md#payment-and-activation-checks).
  Monitor failed first and replacement checkout deliveries: someone may have paid but still lack access.
  Verify account, mode and provider status before any authorized recovery. Do not charge again.
  Hold on discrepancies; prefer a forward fix. Reverting code would restore stale-event risk,
  not undo payments. Never roll back ledger data or replay deliveries in bulk.

### December 18 · Scheduling master safeguard (Phase 1e, demo verified)

- [Scope, temporary activation freeze, release gate and rollback](roadmaps/configuration-consolidation.md#phase-1e-review-record).
  [#40](https://github.com/ketangan/student_enrollment_portal/pull/40) merged as `45bff7e`
  with the reviewed tree; all five checks passed on [PR](https://github.com/ketangan/student_enrollment_portal/actions/runs/50435162921)
  and [main](https://github.com/ketangan/student_enrollment_portal/actions/runs/50437554770).
  Keep legacy activation read-only until the guarded Ops replacement.
  Confirm no activation or cutover depends on that editor before promotion.
- [Browser matrix and remaining gaps](roadmaps/phase-1-browser-matrix.md).
  Demo maintenance `dep-dcivrdvlk1mc73b0k8lg` and web `dep-dcivrdnlk1mc73b0k7q0`
  live on `45bff7e` at 03:45:33 and 03:46:56 UTC, December 19, respectively.
  Read-only Enrollment Request Demo smoke: public inquiry and dashboard loaded, Leads visible,
  Schedule absent. No profile for that school; the add form showed disabled status without
  an editable switch. Existing-profile edit tested locally only. No production approval.

### December 18 · Inquiry access (Phase 1d, demo verified)

- [Scope, verification and rollback](roadmaps/configuration-consolidation.md#phase-1d-review-record).
  Independent review approved. Published inquiry forms keep collecting while
  Lead Management is off. No change to existing family acknowledgement copy.
- [#39](https://github.com/ketangan/student_enrollment_portal/pull/39) merged as
  `87ce24a`. [Main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50429395347)
  passed after a failed-job rerun on the identical revision. Demo maintenance
  `dep-dciv2mek1f9s739el10g` live 02:52 UTC and web `dep-dciv2mek1f9s739el050`
  live 02:53 UTC on December 19. No production promotion.
- Hosted Chrome, Enrollment Request Demo only: confirmed Leads on. Disabled
  Leads and email, reloaded to verify, submitted one synthetic inquiry in
  embed mode, saw receipt and count increase by one without the name. Direct
  pipeline access denied; Broadcast offered Submissions only. Restored exact
  original overrides and confirmed after reload. One matching inquiry and
  its detail accessible; both audiences restored. No broadcast sent. No
  provider logs inspected; no replay covered by isolated tests. Hosted
  phone, separate staff login, external iframe and pixel comparison pending.
- Follow-up: first main CI attempt missed the Ops error disclosure on desktop.
  The recorded click began just before the deferred disclosure script completed
  downloading. All four targeted local sizes and the unchanged CI retry passed.
  Check page readiness before that interaction in a separate test change; keep
  the visibility assertion. Do not treat a retry as a fix.

### December 19 · School email (Phase 1g, demo only)

- [PR #41](https://github.com/ketangan/student_enrollment_portal/pull/41) merged at 07:58 UTC.
  All five checks passed on [20613d0](https://github.com/ketangan/student_enrollment_portal/actions/runs/50460217478)
  and [main 768b20d](https://github.com/ketangan/student_enrollment_portal/actions/runs/50462579428), identical trees.
  CI exposed stale test assumptions about opt-ins, explicit staff choices and pre-upgrade school defaults.
  Test-only corrections: 113 isolation/booking checks, 166 placement/scheduling checks and two PostgreSQL
  migration checks passed locally (overlapping selections). Synthetic transition rehearsal and related tests:
  52 passed, two browser cases deferred to CI.
- Owner-approved demo transition: held public writes and the worker. Verified no pending booking notices,
  active holds or broadcasts. Matched five previews, applied the approved settings atomically and independently
  checked the saved switches and preferences. No retired school selected. Retained Leads access without
  enabling unsolicited inquiry mail. Resuming the paused worker triggered its new build; verified both
  services live on the merge before reopening demo at approximately 08:46 UTC.
- Public demo workshop journey in desktop Chrome: one synthetic reservation and one verified sandbox
  payment, confirmed and paid in full. The first scheduled cycle completed at 08:51 UTC. One automatic
  confirmation matched the purchaser, one provider-accepted attempt, zero pending and no other workshop
  sends since the switch. Verified inbox receipt against recipient, delivery window, studio, date, time
  and demo links; no exact Message-ID match. Still one matching inbox message after the next successful
  worker cycle at 08:55 UTC. No manual resend. Party coverage was synthetic locally,
  not a second hosted send.
- Production remains separate and **not authorized**. Repeat the environment-specific checks below before
  any promotion. Never apply demo preferences to production.

**Earlier review and pre-release constraints (superseded for this demo transition only):**

- Owner approved one
  School Email Delivery control in Ops > Schools. Confirm pause/resume for the selected school;
  do not change it through JSON, customer terms or repeated provisioning. Preserve existing overrides.
  School settings show the status without granting control.
- **Demo preflight on 45bff7e:** one owner-authorized school email override enabled through existing
  Ops after independent review. Its trial stream was already active; no automatic intake confirmations
  or staff destinations were enabled. Verified the saved override, masked change summary and staff view.
  Not a general pre-migration procedure: the old editor cannot record a resume cutoff.
- **Initial workshop demo hold (resolved above).** Preserve Leads access and the current email
  override. Resolve default inquiry replies before enabling email or merging; verify existing booking
  confirmations continue without a gap. No production change or permission to change other settings.
- All five CI checks passed on `86b95fe`. Six synthetic Enrollment Request Demo browser checks and eight
  local intake cases passed with captured mail. Independent review reported 24 offline checks passing.
  No hosted submissions, payments, delivery tests or customer-record checks.
- **Initial merge gate (satisfied for demo only).** [Scope and evidence](roadmaps/configuration-consolidation.md#phase-1g-review-record).
  Obtain owner confirmation of effective email, event and delivery settings for each demo and production school.
  Identify active receipts, trials, reminders and broadcasts that would stop, and agree how to meet existing
  obligations. Obtain explicit approval for each transition and re-review before release. Seed settings are
  not hosted evidence. Do not blindly enable a school: doing so could also start enrollment mail.
- Keep 1f separate. Recheck shared flows on the actual release base and follow the
  [cutover checks](workshop-production-enablement.md#ordered-launch-plan-december-14).
  Include core 0090–0091 and scheduling 0083–0084. Hold intake, delivery and preference edits
  through mixed-version web and maintenance; verify both revisions before resuming.
  Check synthetic off, restore, fresh event, retry and duplicate suppression with captured delivery.
- Prefer a forward correction. Before any approved rollback, block outbound delivery independently
  (including school SMTP), pause workers and reconcile in-flight messages. Leave additive fields in place.
  Older code does not enforce the new cutoffs. Do not resume until pending delivery has been reviewed.

**Initial preference review (resolved on demo only).** A paused school had an active booking stream. The approved demo transition preserved booking confirmations and Leads access. Review production separately. Keep tenant-specific values outside the public record.

Before an authorized transition:

1. Inventory the current effective routes and on/off states, not just template presence. Compare staff versus family mail, inquiry defaults, automatic draft links, trial notices, bookings, due reminders and payment/refund cutoffs separately. Review changed recipients: schedule and playdate alerts now prefer the school's saved To list over form defaults. Do not enable previously unconfigured notices. Verify independently per environment.
2. Resolve outstanding obligations, including unattributed staff notices. Hold intake, bookings, settings writes and workers. Apply the additive migrations before switching web traffic. From the new release run `manage.py prepare_email_preferences --environment <environment> --school <slug>` (preview). Check each proposal against the approved inventory, including old implicit inquiry replies that now default off. Stop on mismatch. Missing choices block automatic mail; trial receipts created in this gap can remain drafts and will not replay.
3. Only with owner approval, repeat once with `--approve <exact-comma-separated-keys-or-none>`. For an already active trial stream with queued or retrying receipts, also require `--continue-trials <reviewed-count>`; resolve uncertain or in-flight trial delivery first. This command neither sends nor changes the master. Other booking queues require separate reconciliation, not permission to send trials.
4. Verify saved preferences, master and cutoff times, then switch both web and maintenance before reopening. Verify booking confirmations, manual sends and opt-outs with synthetic captured delivery. Stop on uncertainty, mismatched routing, a workshop cutover or missing continuity approvals. Require fresh CI and explicit release approval. Production promotion is separate.

**Local evidence on top of 86b95fe** (overlapping selections; working-tree fingerprints, not commits):

- `a69d9de46809`: one PostgreSQL upgrade test and 24 Chromium checks including trial payment, duplicate callbacks, email and calendar; no model drift.
- `0a8ecde2330e`: 1,518 targeted checks passed, 11 deselected. Includes intake, booking, reminder, payment, import and design checks.
- `1d19a6d53534`: 256 checks passed after separating the delivery default from plan tiers. Includes Ops and template checks, Chromium booking and payment journeys, settings and keyboard/touch at desktop, phone and both tablet orientations.
- `e0d195c9847c`: 305 targeted checks passed, one deselected after adding the final sender authority check, including lost school and platform access during broadcast preparation.
- `4079c30c9f03`: 1,409 targeted passes, 10 deselected. Includes updated upgrade safeguards, post-render role revocation and stale inventory writes. Claude's independent re-review found no remaining local code blockers; the rollout hold remains.
- `d01064e03db0`: after test and documentation follow-ups only, the PostgreSQL upgrade check passed separately; 193 checks passed including 25 Chromium cases. Explicit refusal checks cover paused or unapproved trial continuation. Synthetic local data, captured mail, desktop, phone and tablet emulation. No full regression or hosted delivery test. Physical devices, hosted visual comparison, live queue review and per-school transition approval remain outstanding. The draft's older CI results do not cover these changes.

- `6803ef79f6da`: 257 targeted checks passed, four deselected. The [booking-only transition](../scheduling/tests/test_demo_confirmations.py) rehearses explicit resume with intake preferences off: one receipt per fresh workshop and party, no catch-up or generic inquiry email. The first run used a loopback URL in hosted mode and was correctly rejected; only the synthetic HTTPS fixture changed. No live sends or hosted edits.

### December 19 · AI safeguards (Phase 1h, demo only)

- **Release gate:** 1h must be complete before `ANTHROPIC_API_KEY` is set in any environment with real data.
- [Owner decision and local checks](roadmaps/configuration-consolidation.md#phase-1-security-and-operational-safeguards):
  Both commits shipped to demo with 1g, not 1f. Trial summaries require an explicit override.
  Existing summaries, paid plan defaults and billing copy are unchanged.
  No activation, migration or real provider validation. Keep the key unset through review and any rollback.

### December 18, 2026: Production security release

- Owner authorized only `31c6351e7f9e4e9ec581189c9a5c75ca835b1630`
  (1a and corrected 1b; [five checks passed](https://github.com/ketangan/student_enrollment_portal/actions/runs/50350115809)).
  Both services started at `d1fc16e`; no migrations in the interval. Owner
  confirmed no workshop cutover. Times below are Pacific (UTC-8).
- **Release error:** Manual Build ran on production maintenance
  while its source was main. It built `fc7e367` including unapproved 1c
  (`dep-dcisphek1f9s73djbirg`, live 16:16:51 to 16:19:06). Reported to owner.
  Web stayed on the old revision until the approved release. No maintenance
  run is recorded between the successful 16:15 and 16:20 runs. This is not
  a record-level audit or proof of zero effects. The configured build only
  installs dependencies. Independent code review found imports of changed
  modules, but no call to the changed placement logic from booking maintenance.
- **Corrected and verified live:** maintenance `dep-dcisqljl550s73ctqk4g`
  at 16:19:06 from `codex/release-31c6351`; web `dep-dcisr0jncjis73a2ngh0`
  at 16:20:49 by exact commit. Both at the authorized SHA, automatic
  deployments off. GitHub confirmed the exact branch tip but no branch
  protection. [Preserve the maintenance branch](demo-production-separation.md#production-revision-check).
  No rollback to the previous security posture without owner approval.
- Health, login form, enrollment and inquiry entry returned 200. Anonymous
  booking entry, Team, calendar, workshop and Ops requests redirected to login.
  **Not verified in production:** sign-in completion, masked Ops history,
  authorized Team permissions or calendar/workshop contents. No customer
  records opened, live payments tested or test mail sent. Render showed
  30/30 successful maintenance runs including 16:20 and no HTTP 5xx in
  available aggregate samples 16:05-16:23 (low traffic).

### December 18 · Enrollment approval and placement (Phase 1c, demo verified)

- [Scope, evidence and rollback](roadmaps/configuration-consolidation.md#phase-1c-review-record):
  require the same approval decision for new staff and public applications.
  Confirmations follow actual program placement and stay within one school.
  No backfill, new notifications or payment changes. Independent review
  approved. 770 targeted tests passed, including independent
  PostgreSQL transactions and synthetic school confirmations. Unify capacity
  in Phase 3; preserve SBMC's current family experience.
- [#36](https://github.com/ketangan/student_enrollment_portal/pull/36) merged
  as `17d3634` after [fresh CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50355574092).
  [Main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50359389713)
  passed all five checks. Demo web and maintenance confirmed at that SHA.
  Synthetic staff and family journeys passed on the deployed service.
  Not approved for production. Absent from both final builds; see the
  brief maintenance exception in the security release record above.

### December 18 · Team identity safeguards (Phase 1b, demo verified)

- [Scope and verification](roadmaps/configuration-consolidation.md#phase-1b-review-record):
  shared team identity checks and enrollment owner continuity. No schema,
  credential, historical data or delivery changes.
- Routine staff can no longer create or edit global users or manage other
  users' passwords in Django Admin. Personal password changes and recovery
  remain available. Refer shared, protected and instructor-only logins,
  including paused local memberships or inactive instructor links, to
  Pontora support for verified Ops assistance.
- Owners retain authorized names, local membership, role, location and removal
  actions. Instructor contact details remain separate.
- Dec 18 hosted Team comparison: demo `17d3634` vs retained `c23353d`.
  Four synthetic owners signed in and out. All 12 dialogs opened and closed,
  showed the support guidance and expected name permissions, omitted the
  login email input and fit without horizontal overflow. Verified fixture
  cleanup. Chromium 143 emulation: desktop 1280x900, phone 390x844; workshop
  also 768x1024 and 1024x768. Physical devices not tested.
- **Differences, not approved:** 9/12 hosted control comparisons matched,
  0/12 JPEG crops were pixel-identical. Both mixed-school captures used the
  default booking shell rather than the reference school layout. Local
  reproduction identified Close minimum height and Apply width differences.
  Workshop co-owner phone showed a different Save role hover state.
  Exact-profile local replay with demo assets matched 12/12 control lists,
  10/12 images on the first named-member run. Enrollment desktop edge and
  phone last-name border differed. A separate local diagnostic targeting the
  same member matched both images on opening. Moving the pointer changed the
  phone border without focus; this does not establish the cause of all prior
  differences. Replace the unstable first-row selector with a named fixture
  in a separate test change.
  Existing references retained. Repeat mixed-school verification in the
  equivalent school layout. Neither the hosted differences nor the two
  remaining Enrollment replay differences are accepted baselines.
- Independent review found no code blocker. Support procedure clarified
  locally after review: a reply starts a request, not identity verification;
  never share a password. Reviewer accepted the revised wording. Three local
  checks passed on `c23353d` (identical tree to `31c6351`): two sign-in link
  expiry cases and a synthetic recovery rehearsal covering old reset tokens,
  session continuity, authorized reset, corrected destination and sign-in.
  Delivery mocked; not independently rerun or verified in production.
- **Support only, including self and typos:** [verify independently](demo-production-separation.md#login-email-corrections)
  via a known phone number or another verified owner, never the disputed
  mailbox. Confirm the intended account and address. Escalate disputed
  ownership to the product owner. Correct only in Ops. If misuse is suspected,
  escalate and also reset the password with authorization to end existing
  sessions. Never reuse a sign-in link; issue new access via an approved channel.
- [#35](https://github.com/ketangan/student_enrollment_portal/pull/35) merged
  as `98d0391`; [#37](https://github.com/ketangan/student_enrollment_portal/pull/37)
  merged as `31c6351`. All five checks passed before and after each merge.
  Verified #37 alone on demo before refreshing #36. Security-only production
  candidate: `31c6351e7f9e4e9ec581189c9a5c75ca835b1630` for web and maintenance,
  not latest main. [Support procedure merged](https://github.com/ketangan/student_enrollment_portal/pull/38)
  as `fc7e367` after all five checks passed. Main CI passed and both demo
  services reached that revision before the production release above.

### December 17 · School credential safeguards (Phase 1a, demo verified)

- Replacement-only credentials in Ops and Django Admin, filtered audit history
  and restricted error reports. No schema change, historical rewrite or rotation.
- R1/R2 re-review accepted: school-facing Sentry protection and per-flag boolean
  history. [Synthetic verification](../core/tests/test_ops_school_credentials.py)
  includes Django exception collection with in-memory delivery.
- [Phase 1a record](roadmaps/configuration-consolidation.md#phase-1a-review-record):
  PR #33 merged as `ed87a62`. CI passed before and after merge. Demo web and
  maintenance revisions verified; read-only smoke checks passed.
  Promoted with corrected 1b on Dec 18. Hold edits or correct forward rather than
  restoring unsafe logging.

### Separate security task · Credential remediation (open, deferred)

- [Assessment only](roadmaps/phase-1a-historical-exposure-plan.md): document
  potential exposure and residual risk. Hosted checks require separate approval.
  Do not change credentials or historical audit records.
- Escalate confirmed exposure or evidence of misuse immediately to the owner
  for a decision. Continue Phase 1b and later consolidation under their normal
  approvals unless a material security risk requires immediate attention.

### December 17 · Rollback writer compatibility (production pending)

- December 17 promotion gates and SBMC baseline (historical review).
  Payments 0020 and scheduling 0082 set PostgreSQL defaults for writes from
  rollback pin `115960a`. No change to tenant settings or notification defaults.
- Verify exact merge on demo and in regression, refresh SBMC and backup evidence,
  and require owner approval. SBMC scheduling remains inactive.

### December 16 · Staff booking documents (awaiting owner screenshot approval)

- Phase 6, final planned staff uplift, `codex/plushie-pt-document` from
  `9e03619`. Standalone receipt and statement use Pontora controls, typography,
  card and payment history. PDF and email renderers, amounts, access and
  customer pages unchanged. Document stylesheet reduced from 45 selectors to 22.
- `a3123c7` adds paid, unpaid, closed, multi-payment and print coverage alongside
  the existing receipt. Local evidence: *-doc-before-* and *-doc-after-*,
  exact comparisons in PR. No school, admin or shell exceptions.
- PR #31 review: HTML and print follow the PDF's Date / Transaction / Method /
  Amount order, with references under Method and flush edges aligned to totals.
- 464 targeted tests, 357 JavaScript and 16 visual-tool tests passed.
  Physical printing, Android Chrome, iPad, full regression and demo review pending.

### December 16 · Shared calendar and booking session editors (merged PR #30, 9e03619)

- Phase 5b, `codex/plushie-pt-calendar` from `4dc847e`. One interactive calendar
  toolbar for bookings and school scheduling. This changes the school scheduling
  UI shown to demo/prospect schools. SBMC scheduling stays dark until activated.
  No workflow, permission, delivery, payment or activation changes.
- Expected change, owner-approved exception (2026-12-16): calendar card only
  on sch-schedule, sch-schedule-viewer, sch-schedule-trials,
  sch-schedule-session-editor, sch-lang-schedule and sch-maple-schedule.
  Language and Maple share the toolbar. The list fallback is unchanged.
  Verify frame PNGs and outside-card styles per view; no admin or shell exceptions.
- Repeated 44 timing-sensitive snapshots with identical images and styles.
  PR #30 review: named strong segment modifier, updated Ops gallery,
  aligned new session fields and removed two unused danger selectors.
  Review captures use *-cal-reviewed-* and ops-cal-gallery-*.
  Baselines: bookings at d28478c, school/admin/shell at 9964113 (school frame
  selector narrowed to exclude date pickers). See local *-cal-before-2026-12-16T*,
  *-cal-after-2026-12-16T* and *-cal-final-*; exact comparisons in the PR.
  Initial 397 targeted and 16 visual-tool tests passed. Pending physical iPad
  and Android Chrome, full regression, demo and owner review.

### December 16 · Booking dashboard (merged PR #29, 4dc847e)

- Phase 5a, `codex/plushie-pt-dashboard` from `de8b608`. Dashboard actions,
  activity links, empty states and setup disclosure; no calendar UI edits.
  Six booking-dashboard.css selectors removed; adopted pt-list__meta.
- `cc14a13` adds dashboard and calendar state coverage before UI changes.
  See `*-dash-before-2026-12-16T*`, `*-dash-after-2026-12-16T*` and
  `*-dash-final-2026-12-16T*`; PR lists exact paths and comparison results.
- Expected change, owner-approved exception (2026-12-16): dashboard content
  only in shell-bookings-workspace (four widths), shell-bookings-account-menu
  (desktop and phone), shell-bookings-phone-nav (phone). Must match the
  equivalent empty-studio bookings captures. App bar, navigation, menus and
  outside styles unchanged. No other shell, school or admin exceptions.
  Does not apply to Phase 5b.
- 1,161 targeted tests and 16 visual-tool tests passed. Pending: physical
  iPad/Android Chrome, local populated preview, full regression and demo review.

### December 16 · Studio Prep (merged PR #28, de8b608)

- Phase 4, `codex/plushie-pt-studio-prep` from `d4150e7`. Updated weekly
  navigation, progress, booking cards, editors, disclosure and print preview.
  Reused existing Pontora controls. No service, permission or JS changes.
- Added 13 visual states; references `*-prep-before-2026-12-16T*` at `efccd4c`,
  CSS coverage `*-prep-after-2026-12-16T*`, review `*-prep-final-2026-12-16T*`.
  See PR for exact paths and comparisons. Reduced studio-preparation.css by 25
  selectors and preparation-print.css by one.
- 371 targeted tests and 26 JS tests passed. Pending: populated 8002 preview
  (server offline), physical iPad, Android Chrome, printer, full regression
  and demo review.

### December 16 · Booking payments (merged PR #27, d4150e7)

- Phase 3b, `codex/plushie-pt-payments` from `40adab7`. Payment display,
  recording, corrections, void, terminal, refund and reservation cancellation
  controls use Pontora components. No payment, email or permissions logic changed.
- Added 12 fixture states. Reference `*-pay-before-2026-12-16T*` at `a848492`,
  CSS evidence `*-pay-after-2026-12-16T*`, review `*-pay-final-2026-12-16T*`.
  Removed 20 obsolete selectors and four color literals. See PR for comparisons.
- 753 targeted tests and 16 visual-tool tests passed. Provider responses simulated.
  Physical iPad and Android Chrome, full regression and demo review pending.

### December 16 · Booking reservations and parties (merged PR #25, 40adab7)

- Phase 3a, `codex/plushie-pt-reservations` from `f5ccef2`. Staff lists, details,
  selection and preparation panels, notes, party entry, quote, completion and
  email drawer. Shared reservation status and payment controls unchanged.
  No customer, delivery, payment or scheduling logic changes.
- Added 16 visual states. References: `bookings-r3-before-2026-12-16T07-36-26-139Z`
  at `d95e25c` (viewport captures for two open menus), and
  `{school,admin,shell}-res-before-2026-12-16T*` at `d9e7ec6`.
  After-only CSS evidence: `*-res-after-2026-12-16T*`. Removed 9 admin-theme
  selectors and 10 color literals. Initial review `res-final`: 444 bookings,
  90 school, 84 admin, 70 shell. No shared exceptions. See PR for exact paths.
- Review update: shared table cards on participant and guest lists, and 14px
  badge icons on reservation rows. Refreshed booking label: `res-cards`.
- At `f6eb1cd`: 2,284 targeted Python and 16 visual-tool tests passed.
  Local Chromium at 1280, 390, 768 and 1024: list filters, row reachability,
  party entry and drawer focus/dismissal. No external send. Physical iPad,
  Android Chrome, full regression and demo comparison pending. Payments, refunds,
  void, terminal and cancellation remain in 3b after 3a approval and merge.

### December 16 · Booking staff communications (approved and merged in #24)

- Branch `codex/plushie-pt-booking-settings` from `8908d7a`: guest communication,
  booking email settings and the staff notification composer. Booking-only opt-in
  for shared email controls. No delivery, trigger, subject, recipient or default changes.
  Removed 40 legacy selectors (admin settings 2, email 2, guest 26, notification 10).
- Reference: `{bookings,school,admin,shell}-comm-before-2026-12-16T*` at `5b51809`.
  Final capture label: `comm-final` (380 booking, 90 school, 84 admin, 70 shell);
  see PR for exact folders and clean revision. The shell and bookings fixtures
  both render the booking email settings URL. Only the page content may change:
  - `shell-bookings-settings/desktop`: expected change, owner-approved exception (2026-12-16).
  - `shell-bookings-settings/phone`: expected change, owner-approved exception (2026-12-16).
  Compare the frame separately and cross-check the empty-list state. No exception
  for any other screen, including shared school email controls.
- 533 targeted tests passed with --maxfail=1000, plus 16 visual-tool checks.
  Preview, local test delivery and event rendering verified. Physical iPad and Android
  Chrome, full regression and deployment remain pending. Separate Ops audit work excluded.
- PR #24 review: phone template table fits within the card, and booking editors use a
  sentence-case Message label. Superseding clean capture label: `comm-reviewed`.
  Known deviation: notification switches require Save notifications, with unsaved
  changes indicated. Leave Edit session labels and button alignment to slice E
  (dashboard/calendar). Track empty states in scrolling tables, including Incoming
  deliveries, as a separate shared table follow-up.

### December 15 · Booking staff Setup (awaiting owner screenshot approval)

- Branch `codex/plushie-pt-setup` from `6dbaf5a`: workshops, party packages and rules,
  designs, recipes, stock and deliveries, locations and rooms. Reuses Pontora fields
  through an opt-in bound-field renderer. School defaults and customer flows unchanged.
  Adds required-field rejection captures for room and location editors.
- Review 23: single-line text actions, touch sizing, editable-looking date picker,
  compact workshop and package editors, consistent Cancel then Save, heading and facts hierarchy.
  41 legacy selectors removed across the PR (admin-theme 711 to 695; materials 99 to 74);
  one party style block removed. No baseline increase.
- Targeted: 1,813/1,815 passed, then both affected test files passed (70/70,
  including overnight session text and touch geometry) after test-only fixes.
  199 catalog/inventory checks passed on clean rerun; 301 targeted checks passed
  after opting only the four Setup action columns into inline layout.
  16 visual-tool checks and design audit passed. No full regression.
- Evidence: local-artifacts/ui-baselines/setup-review.html; setup-before and dialogs-before
  reference sets (292 bookings), school 90, admin 84, shell 70. Use setup-words
  at the PR head only; setup-checked is the prior review at 7dde715.
  Tablet follow-up: preserve whole names and delivery statuses, scroll to actions,
  constrain package editing to form-max and test actual browser word boundaries.
  See PR #23 for final run folders, pixel/style counts and per-screen touch checks.
- Local Chromium on 8002: 1280x900, 390x844, 768x1024, 1024x768. Narrow tables
  scroll horizontally. Physical devices, native keyboards, demo and CI pending.
  No promotion or activation.

### December 15 · Super Admin error index (pending CI and demo review)

- Core 0089 adds grouped failures, scoped to environment and school. Audit log >
  Errors filters and resolves groups; recurrence reopens them. Sentry keeps the
  technical detail, correlated via pontora_reference. See booking-audit-diagnostics.md
  for business events, logging coverage and limits. No hosted changes.
- 389 targeted checks passed including in-memory Sentry correlation, isolation,
  retries, migration model checks and Chromium at 1440x900, 390x844, 768x1024
  and 1024x768. No migration drift. Local visual capture: 18 states/viewports;
  comparison to 82f1f08 reported 10 changed and 81 pending (including 8 new
  views and unrelated screens). No baseline approved. Hosted, physical-device
  and live Sentry delivery checks pending.
- Full regression passed: test-results/regression-20261215-ops-errors.
  All 13 stages passed with unchanged sources, including 8,267 Python tests.

### December 15 · Audit attribution and volume controls (pending CI and demo review)

- Ops school detail: Essential omits page views and healthy scheduled Square
  checks, Standard retains those checks, Detailed adds page views. Existing
  tracking preferences preserved. No changes to payment processing or diagnostics.
- Audit grid: source filtering, staff username/ID snapshots, IP in details only,
  booking summaries and field differences. Demo renames no longer delete history.
  Migration core.0088 preserves linked usernames as of migration and leaves
  ambiguous events Unknown. Local preview retained 3,791 records, 147 Unknown,
  and all 11 school preferences (9 Standard, 2 Detailed).
- Local targeted suites: 867 + 52 passed, including school isolation, login,
  backfill, simulated Square failure/recovery, design audit and Chromium Ops
  checks at 1440x900, 390x844, 768x1024 and 1024x768. No migration drift.
  Compared 16 affected fixture captures to end6a (82f1f08): 14 changed,
  2 unchanged, 67 unrelated comparisons pending. No baseline approval.
  Full regression passed with the error index above. Physical devices, hosted
  review and deployment pending.

### December 14 · Booking corrections and Square readiness submitted for CI

- Supersedes the three local entries below. Full regression passed in 19m 12s:
  8,625 tests, no failures or skips, coverage and migration checks passed.
  Source unchanged during regression-20261214-square-rollout.
- CI and demo verification pending. No production promotion or live activation.

### December 14 · Square production rollout review (local only)

- Square checkout now sends environment-specific CSP. Dedicated production
  defaults to metadata-only Square diagnostics on deployment; set
  PAYMENTS_SQUARE_DIAGNOSTICS_ENABLED=false on web and maintenance after verification.
- 418 targeted Python checks (test-results/square-rollout-check.xml), 8 JS tests,
  isolated Chromium script/frame checks with simulated SDK and settings checks passed.
  No real SDK charge, physical pairing, hosted settings change, push or deployment.
- Live app credentials, callback, webhook subscription/signing key, seller mappings,
  live recovery option and approved payment checks remain launch gates. See
  docs/workshop-production-enablement.md. No change to payment activation defaults.

### December 14 · Production configuration and Square readiness (local tests only)

- 366 passed, zero skipped, exit 0 (test-results/plushie-readiness.xml).
  HEAD 428f526 plus local changes; post-test tree before this documentation:
  e3016f0fabb008152b05d80818de9713970c7f61e13e3c413b5204e78dd8f862.
- Added production-mode workshop checkout with the actual school YAML loader,
  an isolated config directory and no Square test credentials. Provider replies
  simulated. No application behavior, hosted settings or data changed.
- Still verify the actual school's approved assets, policies and launch studios
  (preflight only checks locations with upcoming eligible sessions), live seller
  mapping, signed webhook, scheduled live recovery and approved charge/refund.
  Verify physical devices separately before enabling Terminal.

### December 14 · Roomless party and payment correction follow-up (local only)

- Supersedes the roomless rule in 428f526. Only explicit full-studio parties
  block workshops; prevent overlapping roomless parties at the same location.
- Cash and terminal entry void reasons optional. Confirmation and actor audit retained.
- 335 targeted checks passed, including four browser viewport checks. No full
  regression or hosted comparison for this follow-up. Not yet pushed.

### December 14 · Plushie booking and import changes submitted for CI

- Supersedes the local verification notes below. Full local regression passed
  in 19m 15s: 8,245 Python and 372 JavaScript tests, no skips or failures.
  Source unchanged throughout. Unrelated workstation tooling excluded from push.
- Demo deployment pending CI. No live import, notification activation, production
  promotion or customer redesign approved by this push.

### December 14 · Party space, corrections and customer booking review (local only)

- Scheduling 0081 applied to local preview only. Locations without rooms reserve
  the full studio for a party. Review any roomless reservations before reversing
  the migration: the previous constraint requires a room on every party.
- Local cancellation time, mixed AM/PM headings, updated recipient names,
  closed selection links, canceled workshop vs abandoned checkout and audited
  manual payment voids. A void corrects a record; it is not a processor refund.
  Private workshop links remain shared across contact edits.
- 891 distinct passing Python cases across targeted runs including browser
  checks, plus 7 notification JS tests. Final void flow rechecked on Chromium
  desktop, phone and both tablet orientations. No migration drift. No full
  regression, physical-device check, hosted comparison or deployment this round.
- Guest list, unavailable-party and cancellation redesigns are local proposals
  only. No change to inventory settlement or selection deadlines.

### December 14 · Imported booking communications and shared checkout (local only)

- Payments 0019 follows 0018. New live imports remain silent until operator approval
  per order. Only new operational communications are eligible after cutover.
  Keep import identity, review protection and both migrations on rollback.
- Shared workshop checkout and icons no longer live in demo directories. Preserve
  existing snapshot keys, demo simulation boundaries and school-specific copy.
  No live import, activation, site edits or deployment authorized.
- Local targeted evidence on c6d3d1b plus working changes (pre-report fingerprint
  6cfcec309d71946425bb50968b00ab913dc2cdffdab387879f65c327725cea86):
  cutover-targeted.xml (768/770), cutover-recheck.xml (150 passed including both
  failures), cutover-browser.xml (19 passed after fixing absent notification toggle).
  910 distinct passing cases across runs, plus 2 booking-edit JS tests. Migration
  drift and diff checks passed. Chromium desktop/phone including SBMC; booking
  tablet portrait/landscape emulated. Physical devices, paired hosted visuals,
  live delivery not verified.
- Full run regression-20261214-import-cutover failed two assertions (disabled
  workshop notifications and old icon path); inventory rejected failed partitions.
  Updated tests only. Both workspaces, cancellation email and SBMC workflow passed
  (181/181, cutover-workspace-fixes.xml, exit 0, c6d3d1b plus working changes
  9db981e1e9afb00c20e2e07bbc40965dc0257adc682a3032c8a48413a926656f).
  Full regression not repeated after the test fixes.

### December 14 · Production imported-record safeguard (local only)

- Owner authorized safeguards, not an import. No hosted data, Wix, production
  configuration, feature activation, commit or deployment changed. Only the
  existing local preview schema/server was refreshed; tests used synthetic data.
- Reused `PaymentOrder.require_actionable`, existing booking outbox eligibility,
  reminder/receipt capture, staff notification controls and Square's shared booking
  lock. Added non-editable source/reference provenance with school/environment
  uniqueness and complete-identity constraints. Imported orders must retain the
  legacy `review_only` flag so older application code remains safe on rollback.
  Existing ordinary orders, enrollment/SBMC configuration and templates are unchanged.
- Reject direct staff composition before capture; recheck Square recovery/retry
  actions before provider access. Imported booking edits and participant selections
  remain usable; financial amounts remain unavailable rather than showing paid/zero.
  No activation switch: future communication approval and financial reconciliation
  remain separate work. Never clear import provenance as a shortcut to enabling them.
- Verification: **472 targeted tests passed**, including Square card/Terminal,
  duplicate identities, capture/delivery/resends, schema upgrade/rollback and SBMC
  workflows. **8 Chromium browser checks passed** for demo and production-marked
  synthetic imports at 1440x900, 390x844, 768x1024 and 1024x768 with touch emulation.
  Participant choice editing and reservation editing persisted without messages,
  payment attempts or ledger writes. Screenshots inspected across those viewports.
  Physical devices and paired hosted visual comparisons remain pending. Visual
  inventory updated; this was not a new public checkout journey or a live payment test.
- Evidence: `test-results/production-import-safety/targeted.xml`, `browser.xml`,
  and `browser/` screenshots/traces. Both final runs exited 0 on base `c6d3d1b` plus
  these local edits. Worktree fingerprint before final documentation update:
  `6e94c3f4139daf1b3323a3e8c660a221fa9693be24d7ae6b03414e126e521e2e`.
  Migration drift and diff whitespace checks passed. Initial browser invocations
  exposed missing test-plugin setup and a demo-host fixture mismatch; corrected
  the invocations/fixture and reran all eight. No full regression was requested/run.
- Launch plan reordered; Notion removed from the checklist. Final Wix import stays
  after Jasmine's sign-off, immediately before reconciled cutover. Keep schema on
  code rollback; do not migrate below payments 0017 after importing protected rows.

### December 13 · Stock checks feature complete

- Owner confirmed CI passed for `c6d3d1b` and accepted the feature as complete.
  Implementation, targeted tests, manual customer journey and preceding full
  regression evidence are recorded below. The timestamp-only test correction
  passed 48 targeted tests and CI; its extra local regression was canceled by request.
- Production promotion/activation remains a separate go-live decision. Physical
  device and hosted visual comparisons have not been represented as completed.

### December 13 · Inventory CI timestamp assertion correction

- CI run 49231030658 failed only the inventory atomic-retry test: it compared
  regenerated timestamped edit-token strings, not their signed state. Crossing a
  second changed the signature while the protected state correctly stayed intact.
  Local regression passed by timing coincidence; this was an invalid test assertion.
- Reproduced locally by issuing a token 60 seconds earlier. Compare verified signed
  payloads instead, test both fresh/older tokens, retain successful original-token
  retry, and assert the original token is rejected after the actual state change.
  No application behavior changed and no test disabled or threshold lowered.
- 48 targeted inventory/editing tests passed (`test-results/stock-token-ci-fix.xml`).
  Requested background rerun: `test-results/regression-20261213-stock-token-ci-fix/`.
  Owner canceled this rerun and authorized a scoped push based on the 48 targeted
  passes. Runner stopped by SIGTERM, workers cleaned up; its recorded failed status
  represents cancellation, not a test failure. CI verification remains pending.

### December 13 · Inventory release verification

- Owner authorized push after regression. Full run
  `test-results/regression-20261213-stock-checks-font/status.json` passed in
  18m 9s; all 8,171 collected Python tests assigned exactly once. All application,
  migration, browser, JavaScript, migration-drift and coverage gates passed.
  Source fingerprint unchanged during the run and matched the worktree before
  this documentation update. Prior targeted and manual results are recorded below.
- Scoped inventory release only; unrelated local design-review tooling and other
  uncommitted work excluded. CI/demo verification pending after push. Production
  activation remains separate and is not authorized by this push.

### December 13 · Stock-check dialog typography correction (local only)

- Applied the existing `pt-prose` body style to the stock-check form so explanatory
  paragraphs match the checkbox label at 14px; heading hierarchy unchanged. No
  shared CSS or business behavior changed.
- Eight responsive browser cases passed (`test-results/stock-checks-font.xml`),
  including explicit computed-font assertions on desktop, phone and both tablet
  orientations. Reviewed local Chrome dialog and phone capture against the earlier
  screenshots. Visual inventory updated; demo comparison remains pending.
- No full regression, push or deployment.

### December 13 · Stock-check mockups (local only)

- Implemented all seven supplied Claude states using Pontora components: compact
  Stock checks On/Off summary; off confirmation; on/count confirmation; blocked
  bookings with Open booking and retry; all-location warning/Review links; phone
  stacking. Untracked reserved/available quantities show dashes and Not checked.
  Incoming deliveries still count for future booking dates, so the explanatory
  wording says available for the workshop date rather than already on the shelf.
- Reused the existing location preference, permissions, profile lock, revision guard,
  audit and inventory services. Failed reconciliation now gathers booking-specific
  issues inside savepoints, then rolls back the whole transition. No partial switch,
  allocation changes, money or notifications on failure.
- Targeted checks: 41 passed (`test-results/stock-checks-mocks.xml`, 124.08s),
  covering policy and customer journeys including incoming deliveries. Added four
  blocked-dialog responsive/retry cases; final policy/browser run 30 passed
  (`test-results/stock-checks-final.xml`, 48.49s). These runs cover 45 unique tests.
  Browser checks include accessibility, fit, safe cancel, required acknowledgement
  and three on/off cycles at 1440x900, 390x844, 768x1024 and 1024x768.
  Fixed a contrast issue found by the initial browser run; final checks pass.
- Manual Chrome: Dallas off/on restores held quantities; Pasadena enabling is
  blocked by its zero grey fleece, with the correct booking link. Repeated the
  public customer journey through real Square sandbox checkout: reservation
  `2ff07fe0-490e-4473-81dc-b2246652d654`, December 18, one Cat/Grey, confirmed
  and paid 72.15 in the UI. DB verified manual=True, zero allocations and grey
  on-hand still zero. Only synthetic customer details; local email capture, no live
  payment. Dallas remains On and Pasadena Off for owner testing.
- Reviewed desktop/phone/tablet captures, including blocked-dialog screenshots.
  Visual inventory updated. Capture `bookings-stock-checks-mocks-2026-12-14T06-06-23-977Z`:
  eight captures. Compared with `bookings-manual-customer-final-2026-12-14T01-25-42-595Z`:
  four intentional all-location layout changes, 164 pending (uncaptured/missing
  references), not an approved visual baseline. New dialogs and Off states have local
  browser captures; demo comparison and physical-device checks remain pending.
  Design-system audit and diff whitespace check passed; no baseline raise.
- No full regression, push, deployment or production activation requested/performed.

### December 13 · Customer inventory journey and launch-calendar readiness (local only)

- Corrected the verification gap: earlier manual checks covered staff controls, not
  the customer journey. AGENTS.md now explicitly requires public entry through
  confirmation/persisted outcome whenever the owner asks for manual testing.
- The local public calendar was empty because all eligible published sessions had
  expired; future sessions/workshops were unpublished. Added only four authorized
  local sample sessions (286–289): Pasadena and Dallas, December 16 and 18 at 10 AM
  local time, two hours. Existing unpublished sessions and imported records unchanged.
- Public empty schedules now show a clear message instead of an empty studio selector.
  All-locations inventory shows each accessible location's policy with a location link;
  it intentionally has no ambiguous bulk policy switch.
- Added six browser cases for manual inventory customer checkout without stock/recipes,
  enforcement changing after review, and empty calendar recovery after publication.
  Together with six existing incoming-stock customer tests: **12 passed, 81.40s**,
  `test-results/manual-stock-customer.xml`. Desktop 1440x900, phone 390x844,
  tablet portrait 768x1024 and landscape 1024x768; provider checkout simulated in these
  automated tests, with no external payment attempts or emails.
  Expanded responsive customer/empty-state/staff-switch run: **13 passed, 62.27s**
  (`manual-stock-customer-final-browser.xml`). Shared customer/inventory checks:
  **126 passed, 99.99s** (`manual-stock-customer-targeted.xml`). The all-location
  overview was changed from a table to the existing responsive definition list after
  manual screenshot review found the status horizontally clipped on phones.
  Final responsive overview/inventory rerun: **25 passed, 29.40s**
  (`manual-stock-overview-final.xml`); corrected phone screenshot reviewed.
  Design-system audit passed without stylesheet or baseline increases.
  Final visual capture: `bookings-manual-customer-final-2026-12-14T01-25-42-595Z`.
  Compared with `bookings-cl-after-2026-12-13T19-35-54-025Z`: existing populated
  customer start is pixel-identical at all four viewports. Comparison reports four
  unchanged and 164 pending (new overview has no reference; other fixture screens
  were not captured in this focused run). No baseline approval or threshold change.
- Manual Chrome: public studio/date selection, Cat/Grey with physical grey stock zero,
  participant/contact entry, review, real Square **sandbox** card checkout and customer
  confirmation. Reservation `4a523294-dc1b-4a1c-80a1-a05d657c79d6` confirmed; one test
  payment 7215 cents; zero allocations; grey stock remains zero. Synthetic contact
  `manual-inventory@example.invalid`; local locmem email backend, no live charge.
  Pasadena remains manual for owner testing; Dallas remains enforced. Local sandbox
  booking retained for staff review. New samples must never be copied to production.
  Confirmed the matching staff reservation shows paid in full and Cat/Grey; Workshop
  Prep shows the manual-stock warning and no automatic tracked materials.
- Jasmine's launch plan now gates cutover on eligible published future sessions at
  every intended studio and an actual signed-out customer booking journey, followed
  by an assigned operational review of future availability. New UI states require
  demo comparison after release; physical-device and production checks remain pending.
  No push, production changes or full regression.

### December 13 · Manual inventory control (local implementation; not released)

- Design: one location-scoped `enforce_inventory` preference on the existing Materials
  Inventory screen, using existing setup permissions, revision protection, audit and
  profile transaction lock. Default remains enforced for all existing locations.
  No parallel booking flow, customer-specific branch, new CSS or payment/email behavior.
- Manual mode permits valid designs/colors without material recipes or stock. Capacity,
  prices and choice validation remain enforced. Material allocations are released, not
  consumed; physical counts are never invented or silently adjusted.
- Self-review: re-enabling is not a simple flag flip. Staff acknowledge updated counts;
  all outstanding selected demand reconciles atomically or the switch stays off.
  Unchanged tracked bookings retain frozen recipes and readiness; changed/manual demand
  uses current recipes. Partially selected parties reconcile their known demand.
  Newly prepared manual bookings must reopen preparation or finish before reconciliation.
  Completed bookings are not retroactively deducted. Fulfilled manual bookings cannot
  be edited; name-only party changes preserve frozen recipes.
- Verification: expanded targeted run **426 passed** (`manual-inventory-final.xml`);
  initial browser run **4 passed**, with three off/on cycles at each of 1440x900,
  390x844, 768x1024 and 1024x768. Final-review targeted run tracked separately in
  `test-results/manual-inventory-final-review.xml`: **93 passed**, four browser cases
  intentionally skipped outside the browser stage. JavaScript checks 5 passed;
  design-system audit and migration drift check passed. A new test's incorrect service
  invocation was corrected before the passing rerun; the browser stage requires both
  `PONTORA_BROWSER_QA=1` and `-p testing.browser`.
  Final explicit browser-stage rerun: **4 passed in 26.90s**
  (`test-results/manual-inventory-browser-final.xml`), including twelve total off/on
  cycles and four acknowledgment-error checks across the four viewports.
  Coverage in the expanded run: inventory 92.90%, transition service 88.46%, inventory
  views 92.02% (before the final two edge-case adjustments). No full regression started.
- Manual Chrome verification: three off/on cycles on the existing local Plushie
  preview, including the missing-acknowledgment error; original enforced state restored.
  Phone/tablet captures reviewed. Stock-page visual captures had no page overflow or
  style leaks; four changed comparisons reflect the new control/location filter, not
  an unchanged match. Manual-mode prep/completion demo comparisons and physical devices
  remain pending. No production settings, records, deployment or Wix changes.
- Local migration note: the first migration command applied pending prerequisites to
  the default local database before identifying the running preview's separate settings.
  The existing preview database then received only migration 0080. No hosted DB touched.

### December 13 · CI browser race after the dead-CSS push corrected (tests only)

- CI `49158855498` on `db34d61` failed one case, `test_phone_booking_cash_payment_and_calendar_roster[390-844]`; the other 164 browser cases and every application/migration partition passed, so demo did not deploy. Trace: after Save, the reservation page's HTML was visible ~120 ms before its deferred `admin.js` finished loading; the test clicked "Record payment" before the script bound the dialog opener, so the dialog never opened. Not caused by the CSS removal (no removed selector touches the dialog; pixels and computed styles were proven identical). The test now waits for the Save navigation's load event (the 9bf70ff pattern). No application, CSS or timeout change; no assertion weakened.
- Verification: the test file 5 consecutive runs, **20/20 passed** (`test-results/ci-race-20261213/`). They also passed before the fix locally, so the repeats show no regression; the trace timing is the evidence for the cause. Pushed for exact-commit CI.

### December 13 · Dead page CSS removed (no visual change; pushed after passing regression)

- New `python manage.py design_system deadcss --coverage <evidence> [--apply]` (`core/design_system/dead_css.py`). A selector is removed only when it needs a class or id that no template, Python, YAML or script contains (runtime-built prefixes protect their selectors) **and** no captured or crawled page matched it. Capture runs with `PONTORA_CSS_AUDIT=1` write per-screen matched selectors and an element-by-element computed-style snapshot. The command refuses to write unless the result differs from the original by exactly the reported selectors. Procedure in `docs/design-system.md` ("Removing dead page CSS").
- Removed 90 selectors from `admin/dashboard.css` (33), `scheduling/school-journeys.css` (30), `scheduling/workspace.css` (20), `scheduling/admin-theme.css` (6), `scheduling/calendar.css` (1), plus section comments left without rules. No file deleted: every page stylesheet still has live rules. Baseline tightened (`legacy_css_selector` −90, dashboard colour literals 33→22). Stylesheet version strings bumped to `20261213-deadcss`.
- Proof of no change: all four capture fixtures (bookings, school, admin, shell; desktop, phone, tablet) before vs after: **408/408 screens pixel-identical, 104,473 elements with identical computed styles** (including `::before/::after`). Real-data crawl of the 8002 preview (Plushie admin, Brigitte admin and teacher; 1280 and 440 wide, fresh sessions): **242 pages, 55,545 elements, 0 differences**. Control runs of the same method without changes showed 0 differences.
- Two tests in `core/tests/test_settings_layout.py` pinned CSS for markup removed in step 6a (`dash-form-grid`, `dash-col-actions`, `dash-table-actions`); they now assert the live replacements (`pt-fields` stacking, `.pt-table .is-actions` width).
- Targeted verification: **593 passed** (design system, dead CSS, back navigation, settings layout, school navigation/workspace/calendar/theme, configured-school and SBMC review demos), visual contract 15/15, script tests 355/355. `dead_css.py` coverage 98.77%, command 98.18%. Limits: selectors used only on screens neither the fixtures nor the crawl reach would be kept, not removed (the static check alone never deletes). No physical-device check (no visual change to verify). Full regression at the owner's request: **passed**, exit 0, 18m35s. **8,132 Python tests** (3,963 + 3,962 application, 42 migration, 165 browser), **355 JavaScript and 15 visual-contract tests**; migration drift, test inventory and the per-module coverage gate passed. Evidence `test-results/regression-20261213-deadcss/`, revision `115960a` plus this change; fingerprint `fd68857eb88e…` unchanged from start to finish. Owner approved the push after the regression passed.

### December 12 · Design-system enforcement for every agent (CI and AGENTS.md; no UI change)

- **AGENTS.md:** new "Design System (Pontora)" section. Use `pt-` components, tokens, `templates/ui/` partials and `pontora` tags; new staff styling is a `pt-` component; never raise the baseline without the owner's recorded approval; review shared elements for consistency, not only before/after diffs. `docs/design-system.md` documents both checks below.
- **Page CSS only shrinks:** new audit rule `legacy_css_selector` counts selectors in every stylesheet outside `static/pontora/` (40 files, 3,698 selectors today). School-themed and Django-admin CSS is listed in `audit.SCHOOL_THEMED_CSS` and not counted. Everything in `static/pontora/` (except tokens and the Ops gallery) must style `pt-` markup, so page CSS cannot hide there.
- **No raised baseline:** `core/design_system/baseline_guard.py` runs in the CI `test` job (checkout now fetches full history) against the push's previous commit or the pull request base. A raised count or new listed item fails unless a commit in the range carries `Design-debt-raise-approved-by-owner: <owner's words, date>`. Limit: an agent could still write that trailer itself; only branch protection with required review would stop that (owner decision, not done).
- **Tests:** `core/tests/test_design_system.py` 120 passed (selector counting, scope, pt-only design-system CSS, guard raises/approval/base resolution/exit codes). The first push (1dacbcc) failed CI's per-module coverage gate (`baseline_guard.py` 81.69%, minimum 90%): fallback paths were untested; now 95.77%. On GitHub the guard compared with the right base (9bf70ff) and passed. Guard run against real git: passes the current baseline, fails a hand-raised count. Full regression not run (owner did not request one).

### December 12 · Touch-navigation CI race corrected (tests only)

- CI `49046863581` passed the earlier application fix `85c2d84`. The documentation-only follow-up `0e3eaff` failed CI `49068963719` in one tablet-landscape location browser case; all backend/migration partitions and the other 164 browser cases passed.
- Trace evidence: after Cancel, the test immediately tapped Add room before navigation/styles settled; no second new-room request occurred. Location workflow touch actions now explicitly wait for their navigation load before the next action. No application, CSS, schema, SBMC or provider changes; no timeout increases or weakened assertions.
- Repeated targeted verification: **6 passed**, then **18 passed** including backend inline-location validation. Evidence `test-results/ci-touch-navigation-20261212-1/` and `test-results/ci-touch-navigation-20261212-2/`, revision `0e3eaff` plus the test correction; both runs retained fingerprint `707ccf803b1d91e04885974a8e1c2993ef620f4fd5379f988fab4e1296e7bdc0`. All four desktop/phone/tablet viewport variants exercised twice.
- Scoped test correction pushed for fresh CI verification. No new full local regression or production promotion; prior full-regression evidence remains above/below, not a claim that this newer test revision has completed CI.

### December 12 · Post-CI-fix regression passed; push approved

- Owner requested a fresh detached full regression after `85c2d84`. Evidence directory: `test-results/regression-20261212-ci-fixes/`; durable status, logs, revision and working-tree fingerprints are recorded by the runner, with bounded idle-sleep prevention.
- Checked at the owner's request: **8,093 Python tests passed** (3,943 in each application partition, 42 migration and 165 browser cases), **355 JavaScript and 15 visual-contract tests passed**. All migration drift, test inventory and coverage gates passed; exit 0, duration **19m24s**. Revision `85c2d84`; before/after/current fingerprint matched `bf7fb6a7c8d4211eb276ce4fd1b8bd1b386314825359f6f21b51d46393756a6b` before this documentation update.
- Owner authorized pushing after success. Code fixes were already pushed as `85c2d84`; this follow-up pushes only the completion record. Unrelated local design-review files remain excluded, so GitHub CI remains the exact-commit release gate. No production promotion authorized.

### December 12 · CI browser failures corrected; production remains blocked

- Run `49032407725` failed eight browser cases; application and migration partitions passed. Trace inspection found a midnight-sensitive test destination, reservation review hashing JS-only/disabled empty controls, Studio Prep non-JS POSTs losing roster filters, and an overflow assertion running before imported CSS finished loading.
- Booking review now ignores the picker mirror and normalizes the validated optional message while retaining confirmation for meaningful changes. Studio Prep ordinary POSTs preserve only allowed roster query fields with a same-site redirect. Tests cover both script-loaded and script-unavailable saves, review safety and filter preservation. Layout assertions wait for load/fonts without weakening the overflow limit. No CSS, schema, SBMC configuration, payment-provider or email-template change.
- Final targeted verification: **127 passed**, 186.70s pytest / 189.06s runner, including the failing journeys and SBMC desktop/phone enrollment isolation. Evidence `test-results/ci-fix-20261212-final/`, revision `83ae97f` plus fixes, unchanged fingerprint `94ff051083383cc847148e6a554efb86b95478cbc5ff89bcd80d7307861ad721`. **15 visual-contract tests passed**; desktop/phone/tablet Chromium screenshots inspected. No physical-device check or paired hosted-demo comparison claimed; exact-SHA CI/demo verification remains pending. Earlier diagnostic run: 103 passed.
- Scoped fix is being pushed for CI. No new full local regression or production deployment. The earlier full regression does not certify these newer fixes; production promotion remains blocked pending exact revision CI and the checklist below.

### December 12 · Production promotion preparation, not deployment authorization

- Initial candidate `83ae97f671263cf74fee8596d1b5f7a6fe228953`; 52 commits from last verified production pin `6ebf7fe`. Exact candidate CI failed ([run 49032407725](https://github.com/ketangan/student_enrollment_portal/actions/runs/49032407725)); see the correction above. Full local regression passed as recorded below, including explicit SBMC historical-upgrade preservation and desktop/phone enrollment-isolation cases, but does not replace exact-revision CI.
- Refreshed the December 12 promotion checklist: scheduling stays absent/disabled; preserve existing data/templates/SMTP/preferences, application fees off and MakeMusic redirect; no demo seeding/import/activation. Reviewed application delta since the December 11 assessment and confirmed SBMC YAML unchanged from production.
- Historical backup/restore evidence remains valid evidence of that rehearsal, not a current baseline. Fresh production pins/settings/data hashes, export/PITR check, exact-SHA demo verification and an approved maintenance window remain gates. No fresh hosted production read, manual UI check, backup, migration, settings change or deployment occurred in this preparation pass. No automatic promotion when CI turns green.

### December 12 · Full regression passed; Plushie coverage push approved

- Owner requested a detached full regression including all local high/medium/exception browser additions. Run evidence: `test-results/regression-20261212-plushie-coverage/`; the runner records revision, working-tree fingerprints, logs and exit status and attaches bounded idle-sleep prevention.
- Checked at the owner's request: **8,086 Python tests passed** (including 162 browser cases), **355 JavaScript tests and 15 visual-contract tests passed**. Migration drift, test partition inventory and coverage gates passed; exit 0, duration **18m38s**. Revision `c9e95a2` plus local additions, unchanged fingerprint `a07dfbeebf6c5a9910409eac06a76966b965d84dd75f034a8d68bfc79a3ad8c5`; current worktree matched before this documentation update.
- Owner authorized pushing the tests and coverage/release notes to main after success. Unrelated `.gitignore`, configuration and local design-review tooling are excluded; the full local run included those unchanged local files, so CI must verify the exact committed revision. Targeted results for each batch are below. CI and automatic demo deployment remain pending; the owner will report CI status. No production promotion authorized.

### December 12 · Remaining Plushie exception browser journeys (local, tests only)

- Added 13 Chromium cases across `test_booking_exceptions_browser.py`, `test_terminal_recovery_browser.py` and `test_party_payment_handoff_browser.py`: paid moves/removal with frozen selections and notification evidence, stale-tab recovery, cash correction/extras/PDF receipt, protected imported edits, partial stock receipt/shortage/completion, Terminal pending/lost-response/cancellation recovery and partial refunds, public party headcount revision/checkout, and saved payment email/PDF statement/customer payment/confirmation handoff.
- Final combined targeted verification: **538 passed, four migration tests deselected**, 139.76s pytest / 145.00s runner. Evidence `test-results/plushie-exceptions-final-20261212/status.json`, HEAD `c9e95a2`, unchanged within-run fingerprint `24ab854eaae139b23b03ac19e46f4abea4e257f8f3cc41fef7b7816793338b31`. Earlier test setup/selector failures corrected. This documentation update follows the passing run.
- Real browser form submissions and persistence checks reuse existing services; only external provider responses are simulated. Manual-email delivery uses the established local capture simulator; no external email, charge, refund or hosted data operation occurred. Representative desktop/phone/tablet-width screenshots reviewed; no baseline approval, paired demo comparison, physical-device or actual Terminal acceptance claimed. Precise remaining branch/device boundaries are in the [coverage map](test-gap-coverage.md#december-12-remaining-exception-journeys-added).
- No application/schema/SBMC changes, full regression, commit, push or deployment. New cases are discovered by the existing browser regression stage. Earlier green CI does not cover these local test additions. Unrelated design-review tooling/configuration remains untouched.

### December 12 · Medium-priority operational browser coverage and renewed gap audit (local)

- Added ten browser cases for emailed workshop/party links, partial choice save/resume, queued reminder refresh, stale customer cutoff, Studio Prep choices/notes/readiness/print/completion, multi-location winter/summer time consistency and restricted-staff navigation. Reuses existing shared fixtures, forms and services; application behavior, schema, SBMC and hosted data unchanged.
- Combined targeted verification: **215 passed, three unrelated migration tests deselected**, 87.58s pytest / 89.49s runner. `test-results/plushie-medium-final-20261212/status.json`, HEAD `c9e95a2`, unchanged fingerprint `debb2f24a6ea4bf5703e14d43098d71d4054a26919fc9511b51078e5825dc72b`. After tightening the final calendar screenshot wait, **ten browser cases passed again** in 40.35s / 42.33s; `test-results/plushie-medium-browser-verified-20261212/status.json`, unchanged fingerprint `af10333377c3d74ab875889dbdf58d5d8043bdc4bc9f1f22cb49b74c230f16b7`. The related backend cases were unchanged. Documentation follows these runs.
- Chromium touch emulation: desktop 1440x844/900, phone 390x844/900, tablets 768x1024 and 1024x768. Representative screenshots inspected; print-media output and PDF generation exercised. No paired demo visual comparison, physical-device, mobile-keyboard or paper-printer acceptance claimed. Existing visual inventory reviewed; no UI/baseline changes.
- Renewed [workflow gap audit](test-gap-coverage.md#december-12-reassessment-after-both-test-batches) distinguishes backend/JS coverage from missing joined browser journeys. Prioritize Square payment recovery, paid booking moves/participant removal, and payment corrections/partial refunds/documents. Also recorded the phone week-calendar short-event text truncation seen in screenshots; interaction works, readability follow-up pending.
- No full regression, push, deployment, external email or payment-provider operation. New tests enter the existing browser stage automatically. Earlier green CI does not cover these local additions; unrelated design-review changes preserved.

### December 12 · High-priority Plushie browser journeys (local, tests only)

- Added 11 browser cases for multi-participant workshop checkout, staff phone/cash booking, party approval/direct-package lifecycle, recurring one/following edits, paid individual/session cancellations and interrupted/retried payments. Strengthened eight existing calendar-modal cases to actually submit edits/cancellations and verify persisted records and exact email recipients. Full scope and remaining boundaries: [coverage map](test-gap-coverage.md#december-12-high-priority-journeys-added).
- Final combined targeted run: **338 passed** (34 browser cases plus related backend suites), 245.12s pytest / 248.58s runner. Evidence: `test-results/plushie-priority-final-20261212/status.json`, HEAD `c9e95a2`, unchanged within-run fingerprint `807e28dd8e77ea4bad4a1949e750d060f9f79dadd617125c11b4f3cb9ef0eb7c`. Earlier new-test fixture/selector errors were corrected before the passing run. This entry is documentation-only after the run.
- Verified real form submissions, saved selections/headcount/tax, completed-selection reminder suppression, exact balances, pending-versus-completed refund evidence, unaffected families and duplicate-event/worker protections. External provider calls use test responses; mail is in memory. Application behavior, SBMC settings/templates, schema and hosted records are unchanged.
- Chromium desktop, phone and tablet portrait/landscape emulation; representative screenshots inspected. Reviewed existing visual inventory callers, without changing UI or approving baselines. Paired hosted comparisons, physical-device/browser and real provider/inbox acceptance remain unverified.
- No full regression, push or deployment. New browser-marked tests are discovered by the existing regression stage; previous green CI does not cover these unpushed additions. Preserved unrelated local design-review tooling/configuration.

### December 12 · Owner reports green CI; broader Plushie workflow coverage review

- Owner reports CI passed for the previously pushed release. This is owner-confirmed CI status, not independent hosted deployment verification or production promotion approval. Production remains unapproved; local incoming-stock tests have not been pushed and are not covered by that CI result.
- Reviewed normal Plushie workshop, party, staff booking, calendar, cancellation, payment, customer follow-up, Studio Prep, location and conditional camp journeys against browser and backend tests. Recorded prioritized missing joined-browser coverage in [the coverage map](test-gap-coverage.md#december-12-normal-plushie-workflow-review). No application changes or test run performed for this review.

### December 12 · Incoming-stock customer browser coverage (local, tests only)

- Added six real Chromium cases: staff enters a future delivery; customers cannot select stock before its availability date; eligible dates permit booking; a three-day preparation buffer shifts eligibility; confirmed bookings exhaust finite incoming supply without increasing physical stock. Delaying or cancelling a delivery after customer review rejects checkout without creating a reservation, allocation or payment order.
- Reuses existing inventory fixtures, forecast/allocation services, public booking screens and configured demo checkout adapter. Checkout is simulated; external browser traffic is blocked and no outgoing email/payment attempts are permitted. No application behavior, SBMC settings, schema or hosted data changed.
- Targeted verification: **117 passed** in 86.75s (runner 89.31s), covering the new browser module plus inventory, participant preparation and workshop selections. Evidence: `test-results/incoming-stock-targeted-verified-20261212/status.json`, revision `c9e95a2`, unchanged within-run fingerprint `6f7ba819335b5f4bf740d32568edc987b7cb0385963c8eb83a5cb52912a9f0aa`. Earlier fixture/selector mistakes were corrected before this passing run. This entry is a subsequent documentation-only change.
- Chromium touch emulation exercised desktop 1440x900, phone 390x844, tablet portrait 768x1024 and landscape 1024x768. Local screenshots retained; representative stock, unavailable-choice and confirmation screenshots inspected. Physical-device and other-browser checks remain unverified. Reviewed `tests/visual/inventory.json` (`bk-stock` and existing customer screens); no UI changed or visual baseline approved. These dynamic test-fixture states have no paired demo comparison.
- Next useful browser coverage: partial receipts through physical preparation without double-counting; staff shortage handling when a delivery changes after bookings are confirmed; multi-participant selection/apply-to-all competing for shared materials. Related backend coverage already exists; these are end-to-end interaction gaps, not a claim that the underlying rules are untested. Review was scoped to inventory/booking, not an exhaustive repository audit.
- No full regression, push or deployment started. The new browser-marked module is discovered by the existing browser regression stage.

### December 12 · Participant-choice fix approved for main; production remains pinned

- Owner authorized pushing the participant-choice fix, protected-import repair, related tests and recovery/release notes to main. CI and automatic demo deployment verification are pending; the owner will report CI completion. No production promotion authorized.
- Full worktree regression and isolated recovery verification passed as recorded below. Unrelated local design-review tooling/configuration is excluded. Hosted participant-save verification remains pending until demo deploys this commit.

### December 11 · Production-readiness regression and recovery verification

- Full regression **passed** in 18m01s: 8,046 Python, 355 JavaScript and 15 visual-contract tests; all migration, inventory and coverage gates passed. No failures to fix. `test-results/regression-20261211-production-readiness/status.json` records revision `dddf5c4` plus unchanged worktree fingerprint `4c4e7402a9b3124f065f2ec67e10321229a0df34b7b6b7c7edbbf4bb81772c38`. Source still matched when checked; follow-up changes are documentation only.
- Production web and maintenance verified live on `6ebf7fe` with auto-deploy off and the original production database. No deployment, migration or settings change performed.
- Render confirmed PITR available from December 7, 7:54 AM Pacific. Created a fresh logical export, completed December 11, 10:21 PM Pacific. No backup URL or credentials retained in documentation.
- Owner-authorized isolated PITR rehearsal **passed**: database recovered in about 4m24s; read-only comparison matched SBMC counts (61 submissions, 39 drafts, 32 leads, ten templates), complete School/template row hashes, migration history and zero scheduling profiles. Old preference table present. Temporary database removed afterward (204/404); production untouched. This was database recovery validation, not an app cutover or production-copy migration rehearsal. Details and remaining release gates: [production rollback checklist](production-rollback-20261211.md).
- Clarification: SBMC's unchanged YAML disables Pontora application fees; shared Stripe hardening does not activate checkout or tuition collection for SBMC. Production scheduling remains absent. Read-only storage/schema check found zero submission attachments and the expected historical migration versions.

### December 11 · Participant choices validation and production promotion review (initial local verification)

- Staff can save design/color without supplying optional participant details. Omitted existing details are preserved; invalid supplied values and stock validation still fail with field-specific messages. Public/customer requirements are unchanged.
- Fixed imported review bookings missing pending material-selection metadata. Migration `scheduling0079` repairs only untouched Wix review records in demo schools; email/payment protections and original Wix payment metadata remain intact.
- Verification: 614 targeted tests passed, then 81 additional historical-schema upgrade/access/program/legacy-email checks passed. Run logs and unchanged within-run source fingerprints: `test-results/participant-promotion-final-20261211` and `test-results/sbmc-upgrade-final-20261211`. No migration drift. The subsequent full regression passed as recorded above.
- UI: manually saved choices on desktop, phone and tablet portrait; checked tablet landscape editing. Eight existing booking and 18 enrollment/admin visual comparisons unchanged. Four new editor captures are unpaired; other unselected states and physical-device checks remain pending. SBMC email settings/editor inspected locally on desktop and phone.
- Read-only production inspection: SBMC has no scheduling profile; ten templates, 61 submissions and 32 leads. Production web/maintenance remain pinned to `6ebf7fe`; no production records, settings or templates changed. Synthetic upgrade tests preserve all existing fixture fields and leave scheduling/branding/catalog unactivated.
- Promotion assessment: December 11 review. Subsequent regression and recovery rehearsal passed; remaining gates include this fix reaching demo, exact-candidate CI, fresh cutover backup and in-flight payment checks. Removal of the old `AdminPreference` table means code-only rollback is unsafe. Production promotion remains unapproved.

### December 11 · Phone/tablet table headers line up, scroll hint on wide staff tables, one back-link style

- **Owner report (phone screenshots, demo):** sortable headers sat lower than plain ones (Reservations, Party inquiries); wide tables cut columns off ("Cancele", "AG") with no sign they scroll; the receipt/statement page had a different, underlined text-arrow back link.
- **Header alignment:** on touch and ≤1100px, header menus are 44px tap targets while reservation tables top-align header cells, so plain titles sat ~10px higher. Present since Nov 2, not caused by the Dec 11 table change. Fix (same media query as the 44px rule, `admin-theme.css`): centre those header cells; the Customer sort link also gets 44px (was 20px). Desktop unchanged.
- **Scroll hint:** `dashboard.css`, staff pages only (`.dash-body`): a soft edge shadow on `.dash-table-scroll`, `.table-wrap`, `.table-scroll`, `.pt-table-wrap`, `.pt-table-scroll` when columns are hidden on that side (CSS `background-attachment: local`; nothing shows when a table fits). The phone scrolling itself came from the Dec 11 header change. Public, family and Plushie parent pages untouched.
- **Back links:** all staff `.pt-back` links now draw the same Lucide arrow (`{% pt_icon "arrow-left" "sm" %}`): 18 templates converted from a text arrow, and the reservation receipt/statement page (standalone, outside every base layout) now uses `.pt-back`; its actions bar uses the interface font. Left as text arrows: parent-facing camp registration and trial payment pages (school themes). New test `test_pontora_back_links_share_one_arrow_icon`; the old test accepted either arrow, which is how the mismatch went unnoticed.
- **Capture coverage:** new screen `bk-reservation-receipt` (was never captured). The session-editor capture now waits for the availability check (`waitFor`); before, it caught loading stages at random.
- **Verification:** captures before (HEAD 7d6bf0b) vs after, all four fixtures: desktop and tablet-landscape identical except one back icon (`sch-lang-family-access`) and the session editor (timing, above); changed screens reviewed: reservation/party/workshop/team tables on phone and tablet, staff back links. WebKit and Chromium at 440, 768, 1024 (touch) and 1280: visible headers aligned, header controls 44px on touch, 20px on desktop; scroll shadow follows the scroll position (WebKit). Targeted pytest (105 modules + back navigation): passed; inventory JS tests 15/15. Emulation only: real iPhone/iPad check pending (iOS 15.4+ needed for the shadow; iOS < 16.2 shows no hint).

### December 11 · Phone table headers, capture coverage for injected forms, restyle-proof HTML tests

- **Phone table headers (owner report, Dec 10):** on phones, long column titles broke one letter per line. Examples: "Included button" on the Plushie email-templates table (289 px tall), and "Room" on the SBMC schedule list.
    - Cause: `workspace.css` set `overflow-wrap: anywhere` on every cell, and its `table-layout: fixed` stayed in force on tables without `dash-table`. Together they let the browser shrink a column to one character instead of scrolling the table.
    - Fix, scoped to 600 px and below (desktop and tablets unchanged by construction): tables size to content, headers stay on one line, and cells break only whole words that cannot fit. This matches `.pt-table`.
    - Captures `hdr-before` vs `hdr-after`, all fixtures and viewports:
        - Desktop and tablet are unchanged. One tablet row, `bk-calendar-session`, is flagged only for its known control-measurement flake; it has 0 changed pixels.
        - 9 phone screens changed: SBMC schedule list (page 4,326 → 2,726 px), teacher availability, programs, Plushie materials, inventory catalog, email settings, workshop detail, bookings settings.
        - Accessibility, small-target and overflow totals are identical in every fixture, with no screen worse and no page overflow.
    - **Plushie-visible on phones only:** staff tablet layouts are unchanged.
- **Capture coverage for forms injected after a click** (what blocked moving SBMC off `admin-theme.css`):
    - New capture action `openInline`: it follows only `[data-inline-edit]` links and fails if the page navigates.
    - New screens:
        - `sch-schedule-session-editor`: a private lesson on the SBMC-shaped calendar opens the session editor dialog.
        - `sch-lang-teacher-hours-inline`: Edit hours opens the inline editor with saved values.
        - `sch-lang-family-entry`: public family access entry.
    - A new inventory test validates every school-fixture screen's placeholders, people and safe actions.
    - Pending, with reasons in the inventory:
        - `sch-lesson-booking-regular`: needs the staff booking flow seeded through `scheduling.appointments`.
        - `sch-family-schedule`: needs a redeemed family invitation. SBMC cannot reach it: `family_management` is off in its config, which corrects the 6c note above.
    - Observation, not changed: the inline editor's "Stop offering this window" checkbox is 18 px; its label is associated but under 44 px tall.
- **Restyle-proof HTML tests:**
    - New `testing/html.py` (`find`, `text`, `elements`, on Django's `parse_html`) with unit tests.
    - 20 assertions in 13 test files now check tag, behaviour attributes and text instead of exact markup with styling classes. These include the 4 that failed CI #388 after 6d.
    - `scheduling/tests/test_settings_layout.py` uses the shared walker instead of its own copy.
    - Component-contract tests (`core/tests/test_design_system.py`) intentionally still pin markup.
- **Tests:** converted files plus helper tests: 438 passed. Visual JS: 15 passed. Full regression `regression-20261211-tables`: passed (8,003 tests: application, migrations 39, browser 122; 0 failures, 0 skipped; JS and visual JS passed). As with 3aa759f, the run included Codex's uncommitted payment work, which is not in these commits; CI tests the exact commits.

### December 11 · Design system step 6e (reduced scope): dead rules removed from `admin-theme.css`

- **Scope (owner, Dec 11):** option A, done before Plushie's launch while she still tests on demo, gated on proving no visual change. A pure deletion; no rule moved or rewritten.
- **Removed:** 101 of 730 rules (832 → 729 lines; colour literals 301 → 291, baseline tightened). A rule was removed only when all three held:
    1. no page in a coverage crawl matched it (402 pages on 8002: Plushie, SBMC review, Brigitte admin and teacher, enrollment demo);
    2. a class it requires exists nowhere in templates, JS (vendored included), Python or YAML, and no template, JS or Python builds that class name dynamically;
    3. its source selector matched the browser's parsed rule at the same position, so no index drift.
- **Removed groups:** the old Square mapping and account-actions layout (orphaned by 269d1c1), the reservation intake and search strips, booking-list metrics, the Studio Prep filter and print overrides, prep overview, session email choice, and similar.
- **Kept on purpose:**
    - 222 rules no crawl reaches: inline editors, the session-impact table, payment and error states, reservation editors. Their classes exist, so they may be live.
    - 3 `flatpickr-wrapper` rules: the vendored date picker creates that class at runtime.
    - The Firefox-only `::-moz-progress-bar` rule, which Chrome's checks cannot see.
- **Zero-diff gates:**
    - Captures `step6e-before` vs `step6e-after`, every fixture and viewport (bookings incl. both tablet orientations): 393 of 394 unchanged.
        - `bk-calendar-session` at tablet landscape is pixel-identical (0 changed pixels). Only its recorded control positions differ, and the outlier is the before-run: all eight earlier runs and both after-runs record the dialog heading at y=351 with 30 controls.
    - Computed styles of every element, before vs after, on the same 402 crawled pages at 1280/768/390 (Plushie) and 1280/390 (others): 0 unexplained differences.
        - 41 pages differ only by the calendar's today column (the clock passed midnight between runs).
        - 5 match the noise a no-change control run showed: Plushie's live dashboard, the guest-communication Save button state, and SBMC rooms' time-dependent next opening.
- **Not done, recommended to drop:** taking SBMC, Brigitte and teacher pages off `admin-theme.css`. `inline-editor.js` and the session-editor dialog inject forms fetched from other pages into the school layout. Those forms depend on this file (`.booking-editor`, `.setup-editor-surface`, `.errorlist`), and no crawl or capture can prove such a move safe. The file stays loaded where it was. Rewriting Plushie's 309 page-layout rules onto Pontora is left to piecemeal work when those screens next change.
- **Tests:** design-system tests 158 passed. Full regression `regression-20261211-step6e`: passed (7,998 tests: application 7,837, migrations 39, browser 122; 0 failures, 0 skipped; JS and visual JS passed; revision 72cdf48 plus this working tree, fingerprint unchanged during the run).

### December 10 - Wix upcoming bookings: protected demo import completed

- Owner authorized copying upcoming Wix bookings with actual names/details into
  the Plushie hosted demo only, then explicitly approved replacing customer email
  addresses with opaque `.invalid` aliases. Original email addresses must not be
  retained in notes, snapshots or other imported fields. No Wix changes, emails, reminders or payment actions
  are authorized. No other school or production data may change.
- Downloaded Wix Booking Calendar > Manage > Export booking data > Booking List,
  date range December 10, 2026 through December 10, 2027. Wix rejected a longer
  range. Local private source: `~/Downloads/booking_list.csv`; do not commit or
  attach customer data to reports. Wix warns exports may omit the last hour's changes.
- File contains 109 confirmed rows dated December 10, 2026 through August 14, 2027.
  Seven rows are dated today and require start-time filtering. These counts are
  source rows, not a completed import or proof of completeness beyond the range.
- Contact details and participant-form answers are present. Payment status is
  present but monetary totals/paid amounts/balances, stable booking IDs and explicit
  timezones are absent. Owner confirmed Pacific source time (8 AM Wix is 11 AM New York)
  and approved preserving Wix payment status with "Payment amounts unavailable";
  never invent paid amounts or apply today's catalog prices to historical agreements.
- Local implementation adds a non-editable `PaymentOrder.review_only` flag, default
  false for existing/new ordinary orders (migration payments0017). Capture, reminder,
  staff-email eligibility and delivery checks reject protected reservations; stale
  queued messages are suppressed and failed messages cannot be manually resent.
  Shared checkout/refund validation and offline/staff payment recording reject
  protected orders. Existing booking edits do not write this flag.
- Added school-scoped, one-way email aliases under `example.invalid`; neither the
  original mailbox name nor its domain is retained in the alias. Operator-only importer
  requires isolated demo environment, a demo school, matching school ID and scoped
  offering/room mappings. It defaults to transaction rollback, validates capacity,
  records source provenance and audit events, and rejects a different source snapshot
  after the first import. Same-snapshot retries do not duplicate reservations.
  Normal intake/checkout is deliberately not used: it would allocate inventory and
  treat zero-value storage as free bookings. No ledger entries or payment attempts
  are synthesized. Imported sessions stay unpublished. Unstructured participant
  names/designs are retained in redacted notes rather than guessed catalog selections.
- Targeted checks: 627 passed in 118.03 seconds (`test-results/import-review-broad2-20261210`),
  followed by 204 passed in 14.63 seconds (`test-results/import-review-final-20261210`)
  after adding resend/migration tests. The latter includes SBMC workflow and enrollment
  payment protections. Both runs retain revision/fingerprints, logs and successful
  exit status; source unchanged during each run. Earlier broad invocation named a
  nonexistent test file and ran zero tests; corrected invocation above passed.
- Current preparation: 100 eligible records; seven already started and two party
  headcounts require clarification (source rows 5 and 10), so those nine are excluded.
  Wix Orders is inaccessible with current permissions; no financial values inferred.
  No financial balances or participant counts may be inferred from current catalog prices
  or party booking-slot counts. Validate the source form's actual party headcount.
- Current targeted checks: 829 passed (`test-results/wix-import-broad-20261210`,
  135.6 seconds, unchanged source fingerprint), including SBMC workflows and enrollment
  payment protection; followed by 30 importer/command cases with 100% statement/branch
  coverage and 52 calendar JavaScript tests. Migration drift and diff checks passed.
- Manual Chrome responsive checks: synthetic protected booking at desktop, 390x844,
  768x1024 and 1024x768. Payment notice padded/readable; no Email or payment controls;
  audit expansion works. Physical-device/virtual-keyboard testing remains pending.
  Existing reservation/list/calendar visual comparisons: all 12 selected viewport
  captures unchanged against `bookings-hdr-after-2026-12-11T02-05-24-130Z`. The paired
  report reports 144 unrelated, unselected states pending; no differences auto-approved.
  New imported state has no hosted baseline yet and is recorded in visual inventory.
- Before hosted import: deploy the safeguard to BOTH demo web
  and maintenance, verify migration/revision, and only then load redacted records.
  Keep imported records protected regardless of subsequent notification settings.
- Production is a separate approved cutover, not a copy of demo data: obtain stable
  source identities and original quote/payment evidence; reconcile totals, time zones,
  participant counts and capacity; dry-run and back up; import without backdated emails
  or provider calls; explicitly review activation of future notifications/payments.
  No production import or activation is authorized by the demo-import request.
- Deployed `7d6bf0b93fbee5e57a4b9defe51db3e0747c78f8` to both demo services after all
  five CI jobs passed (run `48712207079`). Protected import job
  `job-dcdo65lbedkc739sq3bg` succeeded: 97 reservations created in school 9 only,
  with zero BookingMessages, PaymentAttempts or LedgerEntries. All imported orders
  are review-only, test-environment orders without a payment account.
- Preserved Wix statuses: 72 Paid, 22 Partly paid, one Not paid, two Exempt.
  All display "Payment amounts unavailable" instead of fabricated balances.
  Excluded seven already-started rows and five upcoming parties: source rows 5/10
  need headcount clarification; rows 25/97 conflict with existing published demo
  sessions; row 80 exceeds the mapped room's shared capacity. Existing bookings
  and capacities were not changed to force the import. Party room mappings are
  explicitly labeled demo placeholders because Wix did not export room assignments.
- Hosted Chrome checks confirmed imported calendar groups, New York local time,
  source payment status, obfuscated contact email and disabled email/payment actions
  on reservation details. Original participant answers remain in imported notes;
  structured design/color selections are not guessed. Hosted desktop checked;
  responsive checks above used the equivalent local synthetic protected record.
- Production web/maintenance were rechecked after import: both remain pinned at
  `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`, auto-deploy disabled. No Wix record
  changes or local full regression performed. No production import authorized.


### December 10 · Design system step 6c: school layout, teacher and family pages (pushed to main Dec 10 as 72cdf48; demo after CI; production pending approval; full regression not re-run after the last fixes)

- **Owner decisions (Dec 10):**
    1. New `--pt-format-{private,trial,group}` tokens (fill, line, ink, partial and full fills), with today's school-schedule values. Both the schedule and the session editor use them; the editor's title swatches now match the chips.
    2. Other schools' pages (camps, visits, credits, admissions, appointments, teacher self-service, school public) are converted here too: mechanical conversion plus a breakage check.
    3. `workspace.css` is tokenized in 6c, with a Plushie capture.
- **Markup:** 63 templates move to `pt-btn`, `pt-icon-btn`, `pt-alert`, `pt-small` and `pt-back` (246 class changes).
    - The text Cancel/Close dialog buttons become Pontora secondary buttons.
    - The camp register button drops its school-layout-only `button` class.
    - Out of scope: the branded trial page (exempt) and Plushie customer pages (6d leftovers).
    - `school/public_navigation.html` keeps its inline styles: it renders on the exempt enrollment forms, which load none of our stylesheets.
- **CSS:** these stylesheets are now literal-free:
    - workspace, schedule-compact, session-editor, teachers, teacher-create
    - school-workspace, teacher-removal, school-journeys, family, rooms

  The design audit moves from 539 to 301 colour literals.
    - Greens in the family portal base styles stay green (`--pt-event-camp-ink`, as in step 3).
    - The instructor availability grid keeps its amber/teal blocks. Aligning them with the format colours would be a design change.
    - `.lesson-session-editor button` now skips Pontora buttons. The enrollment link and the school agenda drop their inline styles.
- **Fixes for 6d regressions found while preparing 6c** (they are on demo since 761b526):
    - `pt-icon-btn` gets `flex-shrink: 0`: the Plushie materials edit buttons were 20 px wide on phones.
    - The catalog-settings edit buttons keep 44 px. A 6d selector extension had shrunk them to 32 px; my 6d note that they were still 44 px was wrong.
    - Muted text that 6d moved onto canvas or tinted panels uses `--pt-ink-secondary`. It failed axe colour contrast at 4.43:1. Affected:
        - Studio Prep times and its empty-week line
        - workshop-prep material and note lines
        - the party setup and features pages
        - the record-payment totals
        - the email-branding hint and link-kind chips
- **Broken selectors from my token script (6d and 6c):** its declaration regex also matched selector text, so a selector like `.x :is(...)` became `.x::is(...)`, and the browser drops that whole rule.
    - 9 rules were affected:
        - 6d, live on demo since 761b526: `booking-document.css` (document action gap); `email-settings.css` (44 px heading and template action buttons).
        - 6c, never pushed: `school-workspace.css` (trial-settings table wrapping, enrollment dashboard buttons, the 44 px lesson-change/teacher-access summary, the 44 px session actions); `teacher-create.css` (label style).
    - All are restored to their original text. A scan finds no other invalid `::` in any stylesheet.
    - Every changed selector was compared with its pre-6d version; the only differences are the intended ones.
    - Found when the new `sch-lesson-change` capture flagged a 16 px summary.
- **Process change:** capture reviews now compare the capture's accessibility, overflow and small-target totals, not only pixels. Test-string checks now cover every test file, not just the expected ones.
- **Tests (local, before the fixes patch unless noted):**
    - Application group (`--regression-group=application`, all 7,802 tests): 7,801 passed. The 1 failure was the design-debt ratchet; the baseline is now tightened (12 entries), and the test passes after the fixes.
    - JS: 354 and 14 passed.
    - Browser group: 120 of 122 passed. `test_record_pages_browser` and `test_settings_browser` failed at touch-390 (a click waiting for stability, a copy-button label not yet reset) while an axe crawl loaded the machine. Re-run alone, all 8 of their cases pass.
    - axe colour-contrast and touch crawl on 8002, after the fixes, 70 pages each, no issues:
        - SBMC review at desktop, phone and tablet portrait
        - Plushie at desktop and phone
        - Brigitte at desktop
- **Capture review** (`step6c-before` vs `step6c-after2`, Chromium emulation; desktop, phone, and tablet for Plushie):
    - School: 64 changed, 4 new screens. Accessibility 1 → 1, small targets 64 → 64. `sch-schedule` is pixel-identical, so the format tokens match exactly.
    - SBMC-shaped screens (schedule list, instructors, rooms, session editor) change only to Pontora buttons and alerts.
    - Bookings (Plushie): 49 changed. Accessibility 11 → 5, small targets 312 → 216. Every change is one of:
        - the 6d fixes above (catalog-settings and materials icon buttons, contrast);
        - ink shifts below the visible threshold on the customer pages;
        - the public schedule.
    - **Customer-visible:** on the public schedule (`/bookings/<slug>/schedule/`), "Request places" and camp buttons move from a hardcoded green to `pt-btn--primary`. Pontora blue is the unbranded default, and Plushie's own `branding.tokens.accent` near-black (#222222) applies on Plushie. Checked on 8002 with Plushie's config: its demo data shows only "Plan a party" (44 px secondary), under the brand header.
    - Admin: 10 changed, all email screens, from the contrast fix. Accessibility 10 → 0.
    - Shell: 16 changed, small targets 87 → 88. The extra target is a "View schedule →" link that has its own `::after` hit area.
- **Regression found in that review, fixed:** on a phone, the teacher availability table split "Wednesday" and the timezone mid-word. The converter had given table-row actions full-size buttons, and the established convention for table rows (leads) is `pt-btn--sm`.
    - The 7 table-row buttons in teacher availability, teacher setup and the school agenda now use `pt-btn--sm`.
    - The classless agenda "Details" `<button>` gets the same classes, so both Details variants match.
    - Teacher pages keep 44 px on desktop: `teacher-workspace.css` adds `.pt-btn--sm` to its touch-sizing rule.
    - Teacher tables use `overflow-wrap: break-word` instead of the inherited `anywhere`, so cells keep whole words and the table scrolls in its region.
    - Re-captured (`step6c-after3` to `after5`): schedule list, teacher availability, schedule and time off, and the language-school teacher setup. Small targets and accessibility are equal to or better than before on every one.
    - Targeted tests: 288 passed. Design-system tests: 158 passed.
    - Known leftover, pre-existing: the SBMC schedule list's Room column is 30 px wide on phones.
- **Inventory:** adds `sch-lesson-change` and `sch-lesson-cancel`.
    - Still uncaptured, because they need new fixture data: a non-trial lesson booking, and the family self-booking pages.

### December 10 · Design system step 6d: Plushie (in progress; batches push to main as they pass)

- **Batch 1, booking flow frame and tokens (pushed to main Dec 10 as 450c001; demo after CI; production pending approval):**
  `scheduling/experience.css` has no colour literals left (72 replaced with tokens). The progress
  steps use `pt-steps`, so the step class is now `is-done`, including the party flow's
  `party-experience.js`. Errors use `pt-alert--danger`, and the paused-bookings notice uses
  `pt-alert--warning`. The selection thumbnail's inline CSS is now custom properties. The
  design baseline was tightened by 4 entries.
  - **Plushie config:** `branding.tokens` gains `accent` (#222222), `accent_hover` and `on_accent`,
    so Continue/Pay stay near-black. No other Plushie customer page uses accent.
  - **Owner-visible changes:** on phones, only the current step's label shows (the others stay
    available to screen readers), replacing the 10px labels. Step text is 13px instead of
    12px. Schools without an `accent` token get Pontora's default blue primary buttons, and
    the participant tab follows the school's brand colour instead of a hard-coded Plushie
    pink. Only Plushie uses the booking flow today.
  - **Verification:** 471 booking, checkout, party, workshop, Plushie and design-system tests and 20
    booking browser tests passed. Compared with the end of 6b, the bookings and shell captures
    changed only on the booking flow start and session pages (12 screens, all reviewed); every
    other screen was unchanged. The Plushie workshop and party pages were checked on the local
    preview server at 1440x900, 390x844, 768x1024 and 1024x768 (Chromium): no script errors,
    and the party step change marks step 1 done in Plushie's step colour. Party times were
    forced by script because the preview data has none. Physical tablet, Android Chrome and
    iOS: pending.
- **Batch 2, buttons, picker and payment choice (pushed to main Dec 10 as 4a4d582; demo after CI; production pending approval):**
  - Every button in the workshop and party flows (start, session, review, booking, party steps,
    party payment) is now `pt-btn` primary or secondary. The legacy `.button` and `.quiet` rules
    are gone from `experience.css`. The disabled "Choose your plushies" link relies on
    `aria-disabled`, and Pontora dims it and blocks clicks.
  - `catalog-picker.css` and `payment-choice.css` have no colour literals left. The selected design
    uses `brand-soft` with an ink outline instead of a hard-coded pink. `catalog-picker.js` sets
    custom properties and classes instead of inline styles, so the photo-art rules now live once
    in `catalog-picker.css`. The design baseline was tightened by 3 entries.
  - **Form controls:** the flow's inputs keep their element-level styling, now with token radius,
    and use 16px text on touch screens (iOS Safari zoomed into the old 15px fields). They did not
    move to `pt-input` because `PartyInquiryForm` is shared with other schools' public party
    pages; that adoption belongs with those pages.
  - **Fixes:** on phones, participant name and age stack, so the age select no longer reads
    "Choose ag" (this was already broken before the change). The Plushie party calendar's
    "today" outline uses the brand colour instead of the shared date picker's blue.
  - **Shared side effect:** the party inquiry, guest list and workshop follow-up pages load
    `catalog-picker.css`. Only the swatch border and the empty-preview "?" change colour slightly
    (captured on party inquiry).
  - **Verification:** 541 booking, checkout, party, workshop, follow-up, Plushie and design-system
    tests and 20 booking browser tests passed. Compared with batch 1, only the booking flow start
    and session pages and the party inquiry page changed (12 screens, all reviewed); no new
    accessibility findings, small targets or overflow. On the 8002 preview server, Plushie
    buttons are #222, 44px tall and 14px semibold, and fields are 16px on touch, at 1440x900,
    390x844, 768x1024 and 1024x768 (Chromium), with no script errors. Physical devices: pending.
  - **Left for the staff batches:** `date-picker.css` (shared with staff reservation forms) still
    hard-codes blue. On Plushie's party calendar, the hover, selected and today states are branded.
- **Weekend colour (owner decision Dec 10, pushed to main as c301d55):** weekends are no longer red in the
  shared date picker (Plushie party calendar and staff date fields), so every day uses the same
  text colour. The CSS rule and the script hook that tagged weekend days were removed. 262 date
  picker, party and design-system tests and 20 browser tests passed; on 8002, enabled and
  disabled weekend days match weekdays.

- **Batch 3, bookings dashboard (pushed to main Dec 10; demo after CI; production pending approval):**
  `scheduling/workspace.html` now uses `pt-page-header`, `pt-stats`/`pt-stat` (the payment follow-up
  count turns warning-coloured when it is not zero), `pt-card` for the agenda and activity, a
  `pt-segmented` Dashboard/Calendar toggle, `pt-badge` statuses, and a `pt-card` setup checklist.
  It reuses `school_admin/home.css` for the stat links and the activity feed (shared with the
  school dashboard); the agenda, checklist and layout live in a new token-only
  `scheduling/booking-dashboard.css`. The cards no longer carry `color`/`accent`/`icon` fields.
  - **Removed:** the `dash-kpi-*` and `dash-greeting*` rules in `dashboard.css` (the bookings
    dashboard was their last user) and the agenda, setup-checklist, attention-list and
    workspace-role rules in `workspace.css` and `admin-theme.css`. These classes are now in the
    audit's legacy list. The baseline was tightened.
  - **Shared fixes:**
    - `admin-theme.css` set every bookings `h1` to 20px and every `h2` to 16px bold with an
      18px bottom margin, overriding Pontora titles. Those rules now skip `pt-title-*`
      headings, so bookings settings titles become 24px like school admin (6b had kept 20px),
      and Pontora dialog, team and billing card titles on bookings pages lose a stray margin.
    - `home.css` stats now sit 2x2 on a portrait tablet instead of 3+1 (school dashboard
      too).
  - **New icons:** `layout-dashboard` and `calendar-days`, copied from the bundled Lucide.
  - **Tests:**
    - New `scheduling/tests/test_booking_dashboard_browser.py` (desktop mouse, both tablet
      orientations and phone on touch): stats, agenda, checklist disclosure, view toggle,
      fit, accessibility, target sizes, and stat labels at most two lines. It replaces the
      CSS-string check for `.dash-kpi-label`'s 10px phone font.
    - `test_admin_navigation` and `test_dashboard_locations` assert the new markup.
    - It caught one issue that is now fixed: the role line failed contrast on the page
      canvas.
  - **Verification:** 421 dashboard, navigation, parity, workspace, layout and design-system tests;
    47 browser tests (both dashboards, settings, billing, bookings regression, notification and
    payment settings). On 8002 the real Plushie dashboard renders at 1440x900, 390x844, 768x1024 and
    1024x768 (Chromium) with 4 stats, no overflow, no small targets and no script errors.
    Captures, compared with batch 2 for bookings and shell and with the end of 6b for school and
    admin, all reviewed:
    - Bookings: the dashboard (both roles), the calendar's view toggle, and the settings pages
      (24px title, team card title) changed.
    - School layout: Programs and Staff access changed (the shared settings title and team card
      title).
    - Shell: the bookings admin and settings pages changed.
    - Admin: one 1px underline anti-aliasing difference on the Overdue tab (phone); that page's
      CSS did not change.
    - A first capture showed school-layout headings shrinking: the `:not()` exclusion raised
      the legacy rules' specificity. Fixed with `:where()` before the push.
- **CI fix (CI #383/#384):** `test_customer_booking_refresh.assert_review_actions` still expected the
  `quiet`/`button` classes that batch 2 replaced. It now asserts `pt-btn--secondary`/`pt-btn--primary`;
  all 34 tests in the file pass, including the checkout steps the failing check had hidden. My batch 2
  search only matched class strings in markup, so it missed this parser-based check.
- **CI fix 2 (the JS step after CI #384, still failing on fdd3310):** six node tests in
  `scripts/tests/` asserted the old behavior. Two changes caused it:
    - The weekend day hook was removed from `date-picker.js` (owner decision). The test now asserts that
      no day is marked or disabled.
    - Batch 2 moved `catalog-picker.js` from inline styles to `--art-*` custom properties and
      `photo-art--*` classes. The tests now assert those, with the same image and framing expectations.
  The JS suite was not in my local checks for batches 2 and 3. It now passes locally (354 tests),
  and so do the 14 visual-contract tests. This step stopped the job, so the Python coverage gates
  after it were skipped from 4a4d582 onward. CI on 0eed599 is green (owner-confirmed), including those gates.
- **Calendar (step 6d, slice 1):**
    - `calendar.css`: 96 colour literals become tokens (the calendar event tokens from step 1), and `--dash-*` becomes `pt-*`.
    - `calendar.js`: 5 inline styles become `--tip-*`/`--menu-*`/`--fill` custom properties.
    - The heading moves to `pt-page-header` (retires `booking-dashboard-heading`).
    - Two new inventory states: `bk-calendar-session` and `bk-calendar-new`.
    - Tests: 354 JS and 417 Python passed.
    - Captures against step6d-dash3:
        - Bookings: only the calendar ×4 changed (header layout, chip tokens). The new states were compared with a capture of the pre-change code: token-level shifts only.
        - School (SBMC, language, maple schedules): 0–3 px, from the segment link's computed colour.
        - Shell and admin: unchanged.
- **Reservations, party details, Studio Prep, setup and settings (step 6d, slices 2–4, one batch at the owner's request):**
    - Markup in about 80 Plushie-reachable staff templates moves to Pontora. A scripted conversion, with each exception reviewed by hand:
        - `.button`/`.primary` and class-less text buttons become `pt-btn` primary/secondary; icon-only controls become `pt-icon-btn`.
        - `.notice.error`/`.warning` become `pt-alert--danger`/`--warning`. Plain `.notice` renders green today, so it becomes `pt-alert--success`.
        - `.muted` becomes `pt-small` (same 13px muted text); `.back-link` becomes `pt-back`.
    - Left out on purpose:
        - Lessons, visits, appointments, camps, credits and family screens (6c / other schools).
        - Customer pages: `party_inquiry`, `party_experience*`, `participant_fields`, `booking_policies`.
        - `.section-heading`: feature CSS styles its headings, so swapping it changes layout.
        - Dialog-close chrome and the rich-text toolbar.
    - Studio Prep:
        - The heading uses `pt-page-header`. Party and Today tags use `pt-badge`: the Party tag changes from purple to the calendar's amber party colour.
        - The swatch is a custom property.
        - The Hide prepared switch keeps its size (a `pt-switch` swap would change 36×22 to 40×24).
    - CSS tokens: these stylesheets are now literal-free:
        - studio-preparation, preparation-print, booking-document
        - email-settings (shared with enrollment email screens)
        - date-picker, staff-notification, materials, location-editors, integrations/accounts
      `session-editor.css` keeps 3 SBMC format category colours (6c).
      `integrations/preview.css` and `options.css` keep the customer-site mock colours.
    - JS:
        - The reservation, team-location menus and notification preview no longer use inline styles.
        - `reservation-workspace.js` looks for `.pt-alert--danger`.
        - `date-picker.js` (flatpickr writes its own inline position) and `email-preview-size.js` (deliberate `all:initial` measuring box) keep their inline styles.
    - `admin-theme.css` gains a Lucide icon-size rule for Pontora controls on booking pages. It moves when 6e retires the file.
    - Inventory adds `bk-reservation-actions` and `bk-reservation-record-payment`.
    - The design audit moves from 787 to 539 colour literals and from 19 to 12 JS inline styles.
    - Fixes from browser tests:
        - Settings screens darken muted text (`--dash-muted: #586174`) for contrast. `pt-small` keeps that ink there; it failed contrast on the Square account warning.
        - The room inline form squeezed its name field, because the Pontora Save/Cancel buttons are wider. The capacity field slid 15 px off its heading. The actions column is now 206 px and the form's tracks are fixed, so the field lines up exactly at 768, 1024 and 1280 px.
        - The room form's error alert spans the full row again (the `.notice` selector now also matches `.pt-alert`).
        - The location-editing halo stays blue (`--pt-accent-soft`); the token pass had made it grey.
        - The Delete button in saved-message confirmations is now `--pt-danger` (`#b91c1c`, was `#b42318`). The browser test now expects the new value.
    - Fixes from the capture review:
        - `settings.css` styled every settings-form button with a legacy rule of specificity (0,2,0), so Pontora primary buttons there rendered white: Save template on the bookings and enrollment email-template screens. The legacy rule now skips `pt-*` buttons, using the same guard as `admin-theme.css`.
        - `booking_document.html` (statements and receipts) and the Studio Prep print sheet are standalone pages. They loaded no Pontora tokens or components, so their newly tokenized colours resolved to nothing. Both now load `pontora_tokens` and `pontora_components`. Checked: no other page loads a changed stylesheet without tokens.
        - `party_materials.html` and `guest_list.html` are shared with customer party pages, so they are back to their legacy markup (customer pages stay out of this step).
    - Captures (step6d-s24 against step6d-cal):
        - Bookings: 108 changed and 8 pending (the two new states, which have no earlier capture). All are the intended Pontora changes:
            - buttons are now 44 px, so the materials and stock rows are taller;
            - back links, page headers and alerts are Pontora;
            - catalog-settings rows drop from 57 to 48 px; the edit buttons are still 44 px.
          The calendar's day headers are one step darker: `date-picker.css` styles `.booking-calendar button`, and its `#4b5563` became `--pt-ink-secondary`.
        - School: SBMC unchanged. The language and maple schedules have the same day-header change (230 px).
        - Shell: unchanged. Admin: the 3 shared email-template screens. This was the Save template bug above, and it is now fixed.
        - The new states were reviewed by eye: the actions menu, and the record-payment dialog on desktop and phone.
        - Not recaptured after the late fixes. These were checked on 8002 instead: the documents, the print sheet, the Save button, and a sweep of 90 Plushie pages for every primary and secondary Pontora button colour.
    - Tests: 354 JS, 14 visual-contract, 49 browser (6 files) and the affected Python files all pass.
    - Pushed as 761b526. `regression-20261210-step6d` (started 21:32 UTC on 761b526, clean tree apart from the local-only files) FAILED.
        - 4 tests in application-2 still expected the old markup: `test_admin_navigation` (Studio Prep `<h1>`) and 3 in `test_calendar_actions` (class-less Cancel / Keep reservation buttons). Behaviour was unchanged. I had not run these 2 files locally.
        - The test-inventory step failed only because of those 4 failures.
        - Everything else passed: application-1 3901, application-2 3897, browser 122, migrations 38, JS, visual JS, coverage 92.05%.
        - Fixed in the follow-up commit; both files pass (84 tests). CI on 761b526 is expected to fail on the same 4 tests. No full re-run yet.

### December 10 · Design system step 6b: shared staff pages (pushed to main Dec 10 as e36c26d; regression-20261210-step6b passed, 7959 tests; demo after CI; production pending approval)

- **Batch 1, settings (done, uncommitted):** `school_admin/settings.html` (all panels),
  `shared/email_recipients.html`, the tag manager, the school admin section tabs, the shared
  settings heading and frame, and the shared team panel and dialogs (school admin Team and
  bookings Access). No inline styles, style blocks or colour literals remain in them; the
  design baseline was tightened (8 entries, including a dead `.school-team` block in
  `dashboard.css`).
  - **Bug fix:** recipient validation ran on blur. The error line pushed Save down under the
    pointer, so the first click on Save did nothing. It now validates on submit, focuses the
    first invalid field, and re-checks a flagged field as it is edited. The same script now
    also runs on the branded email workspace, which previously had no client-side check.
  - **Bug fix:** settings panels were hidden until JavaScript ran (`.settings-panel {display:none}`);
    the server now renders the requested section.
  - **Accessibility:** labels tied to the Stripe key and team-add fields (they had none), named
    Edit/Delete/Reactivate buttons, inactive programs and templates no longer faded with
    `opacity` (contrast), plan features say "Included"/"Not included" to screen readers.
  - **Owner-visible changes:** "Remove" in the member dialog reads "Remove from team"; settings
    titles are 24px in school admin. Bookings settings pages keep their 20px title; their
    subtitle uses secondary ink (about 1px shorter). The team table on bookings Access is now
    `pt-table` but keeps bookings' table density until bookings migrate.
  - **Shared side effect:** `.pt-input.pt-mono` now renders monospace, so the resume link on
    submission and lead details changes font (intended).
  - **Verification:** 624 settings, team, tag, email, program, role and design-system tests
    (exit 0, one combined run on the final code), new `core/tests/test_settings_browser.py` (4 cases: mouse and touch, 1280 and 390), and 45
    related browser tests including bookings' browser regression, all passing. Captures
    (admin, bookings, school, shell versus end of 6a): changes only on settings, email
    workspace, team and the mono field; no new accessibility findings or overflow; phone small
    targets down (admin 53 to 51, school 68 to 67, shell 136 to 135). Not yet checked on a
    physical tablet or Android Chrome.
  - **Inventory:** added `adm-settings-team-add`, `adm-settings-team-member`, `bk-access-add`
    (all four viewports).
- **Process change (owner, Dec 10):** per-batch before/after captures dropped; browser tests per
  batch and one comparison per slice before the push.
- **Batch 2, billing (done, uncommitted):** `school_admin/billing.html` (style block, 19 inline
  styles and 56 colour literals removed; new token-only `school_admin/billing.css`),
  `billing_pending.html`, `billing_base.html`, `includes/agreed_billing.html`, the bookings
  billing card (`shared/settings_billing_base.html`, `admin/billing-settings.css`) and
  `feature_disabled.html`. The plan cards' price buttons are one shared include
  (`includes/billing_price_options.html`) instead of three copies. Forms, `price_id`/`offer_id`
  values and checkout/portal URLs are unchanged. Baseline tightened (7 entries); 14 class names
  retired in batches 1 and 2 were added to `LEGACY_CLASSES` so they cannot return.
  - **Owner-visible changes:** plans are `pt-card`s; the current plan has an accent ring and a
    "Your Plan" badge instead of a coloured border, and the Pro card loses its purple accent.
    "Back to settings" and a page header replace the old title row. The plan names are now
    `h2` headings (each card is labelled by its name).
  - **Feature-disabled page (403):** it was a bare standalone page; it now renders inside the
    staff frame (app bar and navigation) as a centred card with "Upgrade plan" and "Back to
    Dashboard". It still returns 403.
  - **Flagged, not changed:** `templates/billing.html` (the Django-admin-mounted page at
    `admin/billing/`, redirected for most schools) was not migrated; it is a removal
    candidate under the no-Django-Admin rule. "Save 17%" and `mailto:ketan@mypontora.com` are
    hardcoded in the billing template; they were already there and now live in one place each.
  - **Verification:** 1322 tests across billing, plan gating, reports, trial, pricing,
    bookings platform billing and workspace, settings and design system, including the
    browser suites (new `core/tests/test_billing_browser.py`: Starter plan cards, price
    buttons, axe, fit at 1280 and 390, mouse and touch; reports gated page with Upgrade
    link), exit 0 on the final batch-2 code.
  - **Not captured:** the feature-disabled page is reachable only when an operator switches a
    feature off for a school (no plan below Starter gates reports or leads), and no visual
    fixture school has that override. It is verified by `test_billing_browser.py` only; a
    capture needs a fixture decision (an extra admin-fixture school with an override).
- **Batch 3, reports and dashboard (done, uncommitted):**
  - **Reports** (`templates/reports.html`, `admin/reports.css`, new `admin/reports.js`,
    `school_admin/includes/report_program_bar.html`): 49 inline styles, a style block and 20
    template colour literals removed. `pt-page-header`, `pt-segmented` date range (links with
    `aria-current`), `pt-stat` tiles, `pt-card` sections, `pt-table` with `th scope=row` and
    right-aligned numbers, `pt-badge` scope and change badges. The program bars are one
    partial instead of four copies. The unused school brand-colour `<style>` (`--rp-accent`,
    read by nothing) was removed.
    - **Bug fix:** the chart used `preserveAspectRatio="none"`, so on phones its axis text
      was squeezed to about 40% width. It is now drawn at its real width and redrawn on resize.
    - **Bug fix:** program bar values wrapped onto two lines on phones.
    - **Chart colours:** the design system has no data colours, and its status tokens are text
      inks (as fills, warning and danger are almost the same brown-red). The five established
      fills stay as report-local custom properties, checked with the dataviz palette validator
      (colour-blind separation passes; green and amber are under 3:1 on white, so every bar has
      its value beside it and the table lists them). Pending is now solid blue and declined
      solid red (they were 55–60% opacity), with a 2px gap between stacked segments; lead
      source bars are blue (were purple). **Decision for the owner:** add data tokens to the
      Design System artifact, then replace these five values.
  - **Dashboard** (`dashboard.html`, `dashboard/_*.html`, new `dashboard/_queue_table.html`,
    new `school_admin/home.css`): `pt-stat` KPI cards, an "At a glance" card (`dl`), the work
    queue as a real tablist (arrow keys, Home/End) with one shared table partial instead of
    three copies, `pt-empty` states, Recent Activity list. The shared `.dash-grid` layout and
    the scheduling agenda stay as they are (bookings markup, 6d).
    - **Accessibility:** the "Overdue / Needs Follow-Up" definition was a hover-only tooltip; it
      is now a "What counts?" disclosure (click, tap, keyboard). Row actions are named
      ("Review Ava Lindqvist"). The empty leads card placeholder is gone.
    - **Owner-visible:** KPI cards lose their coloured icon tiles and red/amber top bars
      (the overdue count turns amber when above zero instead).
  - **Shared scripts:** new `pontora/tabs.js` (any `role=tablist`); broadcast now uses it instead
    of its own copy. `pontora/copy.js` is now loaded by the school admin frame; the settings copy
    buttons use it, replacing a second copy handler added in batch 1 that reported "Copied!" even
    when the browser refused the clipboard (it now says "Copy failed").
  - **Regression found and fixed before reporting:** the dashboard CSS clean-up removed
    `dash-kpi-card--*`, `dash-kpi-icon--*` and `dash-kpi-link--*`, which the bookings workspace
    (Plushie) builds dynamically (`dash-kpi-icon--{{ item.color }}`), so a usage search missed
    them. The capture comparison showed bookings' KPI cards losing their accent bar and icon
    tiles; the rules were restored byte for byte and a re-capture shows the bookings dashboard,
    scheduler, workspace, menu and phone nav unchanged from end of 6a.
  - **Baseline correction (owner approved, Dec 10, option A):** the audit baseline for
    `static/admin/dashboard.css` had been tightened to 33 colour literals while those rules were
    wrongly deleted; it is set to the true count, 47 (HEAD: 62). The 14 bookings KPI colours move
    to tokens with the bookings slice (6d).
- **Verification (batches 1–3):** final combined run, 1534 tests across settings, billing,
  reports, dashboard, broadcast, workspace, journey policy, navigation, design system and the
  browser suites (dashboard, reports, settings, billing, broadcast, pricing, bookings browser
  regression, payment/notification settings, trial journey), exit 0, working tree unchanged
  during the run. That run predates the KPI rule restore and the inventory correction; after them,
  321 affected tests (dashboard, reports, settings, broadcast and billing browser tests, bookings
  browser regression, workspace, navigation, views, settings layout, design system) ran with one
  failure, the expected `test_design_debt_never_grows_and_paid_debt_is_recorded` (baseline item
  above; passes after the approved correction, design-system tests 101/101), and the visual harness
  tests pass 14/14. Captures versus end of 6a: admin 18
  screens changed (settings, email workspace, billing, dashboard, reports, and the record
  details' mono field), school 7, shell 12 (school admin dashboard, settings, billing and the
  bookings settings heading), bookings 7 (settings heading and team chrome only); no
  accessibility findings, no overflow, every capture healthy. New pending screens:
  `adm-dashboard-queue-overdue`, `adm-dashboard-define`, plus batch 1's three. Physical tablet,
  Android Chrome and iOS checks: pending.
- **Full regression:** `test-results/regression-20261210-step6b` passed (7959 tests, exit 0, source
  unchanged during the run, fingerprint 296e06b1). CI for e36c26d: pending at push time.
- **Remaining in 6b:** the regression result and the owner's review. Flagged follow-ups: `templates/billing.html` and `admin/reports_hub.html` (Django-admin
  mounted, removal candidates); about 30 already-dead classes in `dashboard.css`
  (`dash-insight-*`, `dash-bar*`, `dash-form-*` and others) predating this step. Bookings section tabs
  and the email workspace (`email-settings.css`) move with the bookings slice (6d).

### December 9 · Design system step 6a: school admin cleanup (pushed to main Dec 10 as 290c88b; regression-20261210-step6a passed, 7942 tests; demo after CI; production pending approval)

- **Status:** the school admin's own screens are on `pt-` components with no inline
  styles, style blocks or colour literals: forms (lead, submission, program, session,
  session generation, password, email template and token delete), the submissions and
  leads lists, submission and lead details, broadcast compose, sent history and preview,
  and bulk print. **Moved to 6b:** `settings.html` and the billing pages. Their chrome
  (`shared/settings_base.html`, `admin/settings.css`) and `billing.html` also render for
  bookings, so converting only the content now would leave a half-converted page between
  slices.
- **Forms (batch 1):** FormField markup throughout. `ui/forms/input.html` is a new partial
  for views that validate by hand, and `core/forms_account.py` renders the password form
  through `PontoraFormRenderer`. The email-template editor's token picker moved into a
  shared `static/admin/email-template-editor.css`, which the bookings editor uses too.
  - **Bug fix:** the legacy template editor's link field (`type="url"`, inside the
    template form) kept its leftover `https://` and blocked Save with no visible message.
    It is now `type="text" inputmode="url"`.
- **Lists (batch 2, `records.css`):**
  - Search card; column menus driven by the shared `column-filters.js` (keyboard,
    Escape, focus return); `aria-sort` on sorted headers; row names as `th scope=row`.
  - The bulk bar uses `hidden`. The leads checkboxes gained the labels they lacked.
  - The empty state's "Clear filters" is now a button, not a small inline link.
- **Details (batch 3, `record.css`):** header card with pipeline, two-column grid, and
  the editor on `pt-` toolbar buttons.
  - **Bug fix:** the link-preview popover never worked. Its markup came after the script
    that looked it up, so every click in the document threw. The markup now precedes the
    script on both pages.
  - **Bug fix:** an empty message's invalid highlight was cleared by the same focus that
    revealed it. It is now set after focus and cleared on input.
- **Broadcast and bulk print (batch 4, `broadcast.css`, `bulk-print.css`):**
  - New-message and Sent use a real tablist (arrow keys).
  - **Bug fix:** sent broadcasts could not be opened from the keyboard (a click-only
    `div`). The sent history is now a list with a labelled toggle button per message.
    On phones it no longer scrolls sideways.
  - **Bug fix:** program, status and merge-field buttons used inline `onclick` with the
    value inside a JS string, so a program named with an apostrophe ("Kids' piano")
    broke them. They are now `data-` attributes with one delegated listener.
    Status chips show the status label, not its code.
  - **Bug fix:** the subject, CC, BCC and message fields had `outline: none` and no
    replacement. Their row now underlines on focus.
  - Added a page `h1`. Fixed 4 colour-contrast violations on the preview page.
  - Bulk print: token colours, a `pt-btn` toolbar, `dl` instead of `label` for read-only
    values, and a proper heading order.
- **Shared component changes (`components.css`):**
  - `[hidden]` is re-asserted for `pt-` classes.
  - New `pt-chips` / `pt-chip__remove`, now used by the lists and broadcast. The remove
    target covers the chip's full height: 32×36 with a mouse, 44×44 on touch.
  - Icons `rotate-cw` and `inbox`, copied from the bundled Lucide 0.468.
- **Touch-policy change (owner-visible):** migrated pages size dense controls by pointer,
  not width: 36px with a mouse at any width, 44px on touch screens. The legacy school
  admin rule, `(max-width: 1024px), (pointer: coarse)`, now applies only to `.dash-main`
  pages; `.bc-page` was removed from it.
- **Status badges unchanged (owner decision, Dec 10):** statuses are part of each school's
  workflow configuration, so 6a leaves `dash-badge` plus `status_css` as they are.
  Submission colours are matched on hardcoded English names (`_STATUS_CSS`), so any
  school-defined status that is not on that list shows gray. Lead colours follow the
  fixed stored values and work for every school. Recommended later change (not
  started): an optional per-school grouping of statuses into funnel groups (new, in
  progress, waiting, won, closed), each mapped to one Pontora tone in one place.
  Schools without groups keep today's colours, and filters stay per status.
- **Sent history queries:** the sender (`created_by`) was fetched once per broadcast (up
  to 50 queries). It is now joined with `select_related`; the recipients were already
  prefetched.
- **Tests:**
  - New browser tests: `test_record_pages_browser.py` (record pages, plus bulk print at
    1280 and 390 in screen and print media), `test_broadcast_browser.py` (compose,
    history and preview; mouse and touch at 1280 and 390) and
    `test_school_admin_forms_browser.py`.
  - Updated the list keyboard and bulk-bar checks in `test_admin_buttons_browser.py`.
  - Pinned markup assertions were updated to the new classes; none were removed or
    loosened.
- **Inventory:** added `adm-broadcast-audience` (popover open) and
  `adm-broadcast-sent-open` (message expanded). `submission-bulk-print` is pending: the
  page is POST-only and opens in a new window, so captures cannot reach it; the browser
  test above covers it. Physical printing is unverified.
- **Follow-ups:**
  - **Next part of the revamp (owner, Dec 10):** the message composer is two copies of
    the same markup and JS (submission and lead detail; the lead copy prefixes its ids
    with `lead-`). Extract it into one include and one script that both pages use.
  - Remaining design debt in the school admin is 6b only (`settings.html` and the
    billing pages), plus `column-filters.css`/`.js`, which bookings also uses.
  - `dash-form-grid` CSS is now unused, and `test_settings_layout.py` still pins it
    (remove both in 6e).
  - Browser tests log a 404 for `/schools/<slug>/admin/select-controls.css`. This
    predates 6a and comes from a relative `@import` somewhere.
- **CI #379 fix (failed on `82f1f08`):** `test_notifications_saved_messages_delete_and_resend`
  tapped Delete on the saved-message editor before the deferred `email-editor.js` had
  attached its handler. The CI trace shows the tap at 147,888 ms and the script still
  downloading until about 147,939 ms; every request passes through the browser fixture's
  Python route, which slows script loading on CI. The test now waits for the editor URL
  and for the rich editor to be visible: the script reveals it in the same run that
  attaches Delete. No assertion was removed or loosened. Verified by delaying
  `email-editor.js` 1 s on the live server: the old test fails at all 4 viewports with
  CI's error, the new one passes 4/4, the whole file 10/10 with the delay and 10/10
  twice without it.
- **Broadcast audience order fix:** `core/views_broadcast.py` built recipients from
  unordered querysets, so the first recipient, and which name won for a duplicate
  email, depended on database storage order. Submissions are now ordered by id and
  leads by newest first (their model order, with id as tie-breaker). There is 1 new
  test, which fails without the fix; all 87 broadcast tests pass.
- **Capture coverage:** 5 new admin screens (broadcast preview from a seeded draft,
  session generation, email branding and delivery tabs, Willow's pending-activation
  billing page) at desktop and phone. There is also a contract test that every admin
  screen uses seeded data and cannot sign out or post. Baseline: `admin-base6a-*`.

### December 9 · Design system step 5: simplified school layout (pushed to main Dec 9: demo after CI; production pending approval)

- **Scope:** the simplified school layout (SBMC, Brigitte and ERD shapes): calendar,
  instructors, rooms, session editor, trial and lesson bookings, family access and the
  school-layout enrollment admin, plus the booking calendar shared with Plushie. The
  branded public trial page stays exempt (owner decision, like the enrollment forms).
  No view, permission, form or data behaviour changed.
- **Changes:**
  - Contrast: calendar context band, cancelled compact sessions, payment-total labels,
    the duration "min" label, teacher week blocks and Plushie's dashboard heading and
    inactive Calendar/Dashboard toggle use secondary ink.
  - Calendar accessibility: EventCalendar's table roles are flattened after each render
    (events are labelled buttons, not table cells); grid-position attributes removed.
  - **Calendar on tablets (Plushie included):** the week view had a fixed 760px minimum.
    On a tablet in portrait (718px of calendar) Saturday was cut by 42px with no scroll
    hint; with Plushie's two locations, Saturday's Pasadena workshops were a sliver. Now
    all seven days fit (91px columns). Phones scroll the week inside the calendar with the
    time labels pinned. On touch screens the gap between simultaneous sessions is 2px and
    phone columns are at least 96px, so each stays ≥44px wide (44.3px tablet portrait,
    47px phone). Desktop and tablet landscape are unchanged. Cost: compact school chips
    truncate slightly more on tablet portrait, and "Tue · Today" wraps.
  - Keyboard focus behind sticky save bars (WCAG 2.2 AA 2.4.11): on the instructor and
    room forms (phone, tablet landscape) and in the calendar's session editor dialog
    (1024×768) tabbing put fields entirely behind the bar. The page reserves the bar as
    scroll padding; the dialog measures its bar (`--save-bar-space`).
  - Teacher and room week charts are hidden from assistive technology as a whole (they
    repeat the hours, time off and Sessions list); blocks stay clickable, out of tab order.
  - Family access history table is a focusable, labelled scroll region.
  - Removed dead calendar rules (`.ec-resource-timeline` does not exist in EventCalendar
    v5) and a day-range override that only cancelled the old minimum width.
  - `?v=` strings bumped to `20261209-school-a11y` for every changed CSS/JS file (the two
    room templates had none).
- **Fixtures:** new `school` visual fixture (Harbor Strings, Linden Language, Maple
  Learning; 39 screens, desktop/phone, Harbor calendar on both tablets). Cedar's
  submission/lead seeding was extracted for reuse (admin captures proven identical,
  60/60). The bookings fixture turns `calendar_enabled` on and adds `bk-calendar` (4
  viewports).
- **Step 3 evidence gap:** step 3 never captured Plushie's calendar (`calendar_enabled` was
  off in the bookings fixture), so its tablet clipping and contrast went unseen until now.
- **Evidence (Chromium emulation; WebKit for the calendar and focus probes):**
  - School fixture (80 captures; two "before" runs pixel-identical): axe nodes 121 → 2
    (contrast 62, aria-required-children 24, aria-prohibited-attr 22, target-size 10,
    scrollable-region 1). The 2 left are the instructor form's Thursday sliders under the
    sticky bar at the capture's scroll position; centred they pass (verified). Phone
    small targets 95 → 95, overflow 0.
  - Bookings fixture (132): only `bk-calendar`, `bk-dashboard` and
    `bk-dashboard-scheduler` changed. axe 48 → 16 (the 16 `nested-interactive` are
    pre-existing). Small targets 90/90/90 (phone/tablets) before and after.
  - Admin 60/60 and shell 70/70 pixel-identical to step 4.
  - Tap-steal probe (390×844, 768×1024, 1024×768) on both calendars, teachers, rooms,
    instructor form and family access: nothing stolen except the instructor-hours slider's
    own two handles (pre-existing; the "2–6 pm" button beside each is a 104×44 control
    opening exact 44px time fields).
  - Focus probe: 0 fields fully hidden on focus after the fix, in Chromium and WebKit;
    with the fix disabled the hidden fields return.
- **Known, not fixed:**
  - Plushie's day view (resource timeline) is 1060px wide at 1024×768: the last hour slot
    needs an 88px swipe (`slotWidth` floor of 88px in `calendar.js`). Unchanged by this
    step; changing it changes the day view's density, so it needs an owner decision.
  - Three or more simultaneous sessions in one day column are still under 44px each.
  - `<article role="button">` calendar events trip axe's best-practice `aria-allowed-role`
    (not WCAG); 16 `nested-interactive` nodes on Plushie screens (pre-existing).
  - The school fixture has no cancelled lesson state.
- **Tests (Dec 9, `24554dc` + working tree):** 34 targeted scheduling files plus the
  design-system tests: 949 passed, 2 skipped (browser stage), then those plus trial
  journey, location inline, browser regression and school calendar with the browser
  plugin: 94 passed. JavaScript: `calendar_editor` 12/12, `booking_calendar` 51/51 (three
  new tests fail against the previous scripts), visual JS 13/13. Design-debt baseline
  tightened (1 entry). Full regression `regression-20261209-step5-school-layout` (Dec 10,
  00:07–00:23 UTC, on `24554dc` + working tree, fingerprint 1dbf00ff…, source unchanged):
  PASSED. Application 3,901 + 3,901, migrations 38, browser 87, all 0 failures;
  JavaScript, visual JavaScript, test inventory, migration drift and the module coverage
  floor passed. Only this tracker entry changed after the run.
- **Not verified:** physical phones and tablets, Safari on iPad.

### December 9 · Design system step 4: enrollment school admin (pushed to main Dec 9: demo after CI; production pending approval)

- **Scope:** the enrollment school admin (dashboard, submissions, leads, programs and
  sessions, templates, broadcast, reports, settings, billing, password). Same approach as
  step 3: stylesheet-level contrast, touch-target and accessibility fixes, plus labels on
  unlabelled form fields. No form, view, permission or JavaScript behaviour changed.
- **Changes:**
  - Contrast: canvas text uses secondary ink; status colours (KPI links, report deltas,
    required markers, sent/skipped counts) use status tokens. Report session and past
    rows use classes instead of row opacity, which failed contrast.
  - Touch (≤1024px or coarse pointer): 44px controls and link hit areas (see
    `docs/design-system.md`). Link rows in detail tables are 44px tall on touch; the copy
    icons keep their size with a hit area.
  - The Team settings page no longer widens the phone page to 609px (table scroll box
    now contains its visually hidden "Actions" header).
  - Status pipeline CSS moved from two templates into `dashboard.css`. Unavailable steps
    are dashed, readable text instead of 35% opacity.
  - Labels: status selects, template/message fields, lead interest and notes, internal
    notes, and settings inputs now have accessible names.
  - KPI link and generic touch rules moved from `admin-theme.css` into `dashboard.css`
    (shared). Bookings captures are pixel-identical to step 3 (see evidence).
- **Bug fixes found while capturing (app code):**
  - Reports: programs and sources with equal counts were listed in database order;
    now ordered by name (`core/views_school_common.py`, 2 tests).
  - Plushie Studio Prep / reservation prep: reserved materials were listed in database
    order, which can reshuffle after updates; now sorted by the displayed (frozen) name
    (`scheduling/reservation_workspace.py`, 1 test that fails without the fix).
- **CI #377 fix (failed on `a47e854`):** `test_location_inline_browser` read the room
  form error's `text-align` once with `getComputedStyle`, before `location-editors.css`
  had applied (the CI trace shows it arriving after `admin-theme.css`). It now uses
  Playwright's retrying `to_have_css`. The assertion is unchanged, not loosened. Locally
  the file passes 6/6.
- **Local test setting:** `testing/settings.py` now serves source static files. The local
  `staticfiles/` folder (Nov 15) was stale, so earlier local browser runs, including step
  3's, styled pages with old CSS. CI was unaffected (it has no `staticfiles/`).
- **Evidence (Chromium emulation):**
  - New `admin` fixture: 30 screens × desktop/phone = 60 captures;
    two "before" runs were pixel-identical. Before → after: axe nodes 191 → 0
    (contrast 118, select-name 36, label 28, target-size 7, aria 2); phone controls
    under 44px by visible box 216 → 102 (the rest are text links with hit areas, checked
    with `elementFromPoint`); horizontal overflow 1 → 0.
  - Tap-steal probe on the local server (school admin pages, 390×844, 768×1024,
    1024×768): no visible control loses taps to another's hit area. The only reports were
    fields inside closed `<details>`, identical before and after.
  - Bookings fixture (128 captures): identical to step 3 except one screen whose
    material order was random (fixed above). Bookings hit probe: 495 misses before and
    after, 0 new.
  - Shell fixture: axe 41 → 0; all 23 changed captures are school-admin frames (44px
    controls on phone, token colours); bookings, teacher, ops and public frames unchanged.
- **Known, not fixed (pre-existing):**
  - `_settings_url` sends program list/save redirects to the General tab for schools
    with DB programs but no scheduling (`core/views_school_programs.py:41-49`).
  - The staff submission form has no radio branch: radio questions render as text
    inputs.
  - `STATICFILES_STORAGE` in `config/settings.py` has been ignored since Django 5.1, so
    production static files are not hash-named; cache busting relies on the `?v=` strings.
    A production config change; needs approval.
  - Other one-shot `getComputedStyle` assertions remain in
    `test_staff_notification_browser.py` (passing, but the same race pattern).
  - Bookings tables keep the shared 44px link hit areas without the row height fix used
    here; whether adjacent bookings rows overlap has not been measured.
- **Tests (Dec 9, `a47e854` + working tree):** 40 targeted Python files (school admin,
  leads, broadcast, reports, programs, sessions, tags, roles, inventory, reservations)
  passed; 4 preparation files passed; 4 browser files (37 tests) passed; design-system
  tests passed after the debt baseline was tightened (17 entries paid down).
  Full regression `regression-20261209-step4-school-admin` (Dec 9, 21:57–22:13 UTC, on
  `a47e854` + working tree, fingerprint 09a2bdf9…, source unchanged): PASSED.
  Application 3,901 + 3,901, migrations 38, browser 87, all 0 failures; JavaScript,
  visual JavaScript, test inventory, migration drift and the module coverage floor
  passed. Only this tracker entry changed after the run; the local-only design-review
  middleware (`config/settings.py`, `core/local_design_review.py`) is not committed.
- **Not verified:** physical phones and tablets, Safari.

### December 9 · Design system step 3: Plushie staff screens and booking flow (pushed to main Dec 9: demo after CI; production pending approval)

- **Scope (owner decision):** Plushie tests on demo (main); UI changes are fine if
  functionality is preserved; tablet verification is required. Plushie's screens were
  already Pontora-shaped, so step 3 fixes contrast, touch targets and accessibility at the
  stylesheet level, without changing template structure, JavaScript hooks or forms.
  Moving the markup to `pt-` classes and deleting legacy CSS remains for step 6.
- **Changes:**
  - `--dash-*` variables are aliases of the Pontora tokens. Same values, so no visual
    change, confirmed on school-admin captures.
  - Bookings workspace text on the canvas uses secondary ink; KPI links use status
    tokens.
  - Touch-only 44px targets: hit areas for text links without moving layout; control
    height for back links, filters and menu items.
  - Scrollable preparation and stock tables are labelled, keyboard-focusable regions.
  - The session-prep roster link is underlined (`pt-link`).
  - Booking flow greys (steps, eyebrow, availability, preview note) and the guest
    remove button use tokens or 44px on touch.
  - The Plushie seed command's workshop setup moved to
    `scheduling/experience_demo/workshop_setup.py`, shared with the new fixture.
    Behaviour is unchanged.
- **Evidence:**
  - New `bookings` visual fixture: 32 screens × 4 viewports = 128 captures; two "before"
    runs were pixel-identical. Before → after: axe nodes 394 → 16; non-inline tap targets
    under 44px at tablet 99 → 1 (a checkbox wrapped in its label); overflow 0 → 0;
    style leaks 0.
  - A touch probe hit-tested 111 enlarged links at 768×1024, 1024×768 and 390×844:
    all pass.
  - Page heights change only where intended, on touch: back links +26/27px, small
    disclosure headers, filter pills, guest remove buttons.
  - Shell fixture (70 captures, all schools): axe 108 → 41, no new findings. Its
    school-admin diffs were only the wall-clock `timesince` text, now pinned.
- **Known, not fixed:** the inventory catalog's "Edit design" link sits inside its
  `<summary>` (axe nested-interactive, 4 rows). Moving it needs a layout change that was
  not safe to rush; low-traffic settings screen.
- **Tests (Dec 9, `50964f1` + working tree):**
  - 53 targeted Python files passed after the design-debt baseline was tightened
    (debt paid down in 4 stylesheets).
  - Design-system tests passed. JavaScript 351/351.
  - Full regression `regression-20261209-step3-plushie` (Dec 9, 20:02–20:18 UTC, on
    `50964f1` + working tree, fingerprint d271a2e1…, source unchanged): PASSED.
    Application 3,900 + 3,899, migrations 38, browser 87, all 0 failures; JavaScript,
    visual JavaScript, test inventory, migration drift and the module coverage floor
    passed.
- **Not verified:** physical iPad/Android tablets and Safari (Chromium touch emulation
  only). Plushie should check on their own tablet after demo deploys.

### December 9 · Design system step 2: page frames on `pt-` components (pushed to main Dec 9: demo after CI; production pending approval)

- **Staff:** one AppHeader (`ui/app_header.html`) for Ops, school admin (incl. settings and
  billing), bookings, school-layout scheduling and teachers; account menu rebuilt as a
  `pt-menu` popover (password, workspaces, Ops/Django admin for superusers, sign out);
  demo-session, overdue, grace-period and trial banners are `ui/alert.html` notices
  (`{% school_notices %}`); Django messages render as `pt-flash`. Header date removed
  (owner decision). "Studio Prep" nav label is now "Studio prep" (in-page text: step 3).
  Plushie's white logo keeps its dark backing through `logo_backdrop` in its YAML.
- **Customers:** every Pontora-hosted family page (public request/party/visit pages,
  school public pages and trial booking, family schedule, workshop/party booking flow,
  public schedule) shows the school's logo and `branding.tokens.brand` bar (plain white
  when the school sets no colour); Pontora appears only as "Powered by Pontora" in the
  footer (owner decision; `show_powered_by: false` removes it). Party pages repeat "Our
  workshops" in the footer because the header's left link is hidden on phones.
- **Sign-in and password reset** (5 pages) share one AuthCard; the expired-link page
  says "Link expired". Fixed: Django's view `title` leaked into alerts as a heading; all
  67 alert/badge includes now use `only`, enforced by a test.
- **Security/bug fixes:** strict `private_page` responses blocked the school's logo and
  brand colour (trial booking showed a broken image); `core/csp.py` now admits exactly the
  rendered logo origin and `<style>` hash, header-safe host validation, Stripe
  `form-action` kept intact. A base-template variable named `notices` had blanked the
  lesson booking confirmation history; base variables are now `shell_`-prefixed.
- Retired header CSS deleted (dashboard.css −164 lines, admin-theme, teacher-workspace,
  workspace, school-journeys, trial-booking, experience); legacy element rules guarded so
  they cannot restyle `pt-` components; 33 retired classes added to `LEGACY_CLASSES`;
  design-debt baseline tightened; `pontora-wordmark-nav.png` moved to the local status
  tool, its last user.
- **Evidence (fixed shell fixture, 70 captures: desktop, phone, tablets for bookings):**
  `local-artifacts/ui-baselines/shell-before-vs-final-…` all 70 changed as intended;
  axe-flagged elements 127 → 120 (all remaining in page content, steps 3–5); small tap
  targets 539 → 414, none left in the new frames on touch; overflow 0 → 0; style leaks
  into frames 0; CSS deletion proven pixel-neutral (70/70 unchanged). Ops re-captured:
  only the avatar initial changed (now from the name). 320px checked for booking, public
  schedule, party and auth pages. The valid set-password state is captured for the
  first time (the fixture's reset token was always stale).
- Tests (Dec 9, on `a7e698e` + working tree): 2,851 targeted Python tests passed (87 files
  touching the frames, plus design-system, auth and CSP tests). All 12 opt-in browser
  files: 100 passed, 4 failed. All 4 came from a nested `<main>` in school admin pages,
  now fixed by restoring their original landmarks (22 admin captures pixel-identical).
  After that fix: those 15 browser tests, 205 notice tests and 970 school-admin tests
  passed. JavaScript 351/351 with coverage gates met (97.9% lines); visual contracts
  13/13.
- Full regression `regression-20261209-step2-page-frames` (Dec 9, fingerprint 4c96a341…,
  source unchanged during run): FAILED. Both application partitions and migrations
  passed. Two real defects were found:
  - Browser: horizontal overflow at 390px on school-admin submissions. A long school
    name widened the AppHeader brand past the viewport, because a `justify-self: start`
    grid item sizes to its nowrap text. The failure was intermittent only because the
    test's school name was random. Fix: the brand gets `max-width: 100%` and the logo
    does not shrink, so the name truncates with an ellipsis. The test now pins a long
    name: it fails 4/4 without the fix and passes 8/8 with it.
  - Module floor: `booking_policies.py` was at 85.71% because of a dead
    `customer_booking_copy` tag. The tag was removed.

  The test-inventory step failed as a consequence of the browser failure.
- Full regression `regression-20261209-step2-page-frames-2` (Dec 9, 18:05–18:21 UTC, on
  `a7e698e` + working tree, fingerprint b22812d0…, source unchanged): PASSED.
  - Application: 3,900 + 3,899 tests. Migrations: 38. Browser: 87. All with 0 failures.
  - JavaScript, visual JavaScript, test inventory and migration drift passed.
  - Per-module coverage floor met. JavaScript line coverage 97.93%.
  - The tested tree included the local-only, uncommitted workstation files (design
    review middleware, `.gitignore` line, engineering audit). GitHub CI is the check
    for the exact committed revision.
- Tooling note: two captures stalled while the laptop slept (pmset log); long local
  captures should run under `caffeinate`.
- Not verified: physical phones/tablets (Chromium emulation only); a school with no logo
  (name fallback unit-tested only); WebKit/Firefox. Customer pages now read the school
  YAML once per request (it is not cached).
- **Production promotion scope** (owner asked for every intervening change): last
  recorded production revision `6ebf7fe` (Render audit, Dec 6; re-check before
  promotion). 29 commits to `a7e698e` plus this step: booking emails/branding, recurring
  scheduling, notifications, SBMC unified scheduling, trial activation gate, tags and
  broadcasts, program catalog, light-only UI and retired demos, Ops redesign. Migrations:
  core 0069–0087 and scheduling 0059–0078 (39 new). **0087 drops `AdminPreference`**
  (saved theme choices are lost; reversible only as an empty table). `core/0052` was
  edited (backfill `.only()` fix); production has already applied it, so it will not
  re-run. Not committed or pushed.

### December 9 · Design system step 1, part 2: Ops portal on `pt-` components (pushed to main Dec 9 with step 2: demo after CI; production pending approval)

- Every Ops template now uses `pt-` components and tokens: 0 inline styles, 0 `<style>`
  blocks, 0 colour literals, no inline event handlers. New shared shell in
  `templates/ops/base.html` (app header, phone/tablet menu, account menu, skip link).
  Ops forms render through `PontoraFormRenderer` (`OpsForm`); the same switch applies to
  the pricing, trial activation, booking calendar and booking payment forms shown in Ops.
  `templates/ops/_form_fields.html` and `static/admin/visual-baselines.css` removed.
  Design-debt baseline tightened.
- **Security fix:** the diagnostics page rendered Claude's analysis with
  `{% autoescape off %}`; it is escaped now.
- Behaviour changes operators will notice: filter dropdowns no longer auto-submit (use
  Filter); confirm() prompts became confirm dialogs (deactivate user, reset password,
  remove school access, remove school admin, delete click rows, expire checkout); audit
  rows expand with a button instead of a row click; incidents open from the title link;
  "Hide page views" survives filtering; Convert always shows trial length ("Used only for
  the Trial plan"); every table row's name links to its detail page; labels are sentence
  case ("Convert to customer", "Save incident").
- `OpsIncident` colour methods replaced by `severity_tone()`/`status_tone()` (no migration).
- New components/behaviour: `ui/badge.html`, `disclosure.js`, `copy.js`, dialog
  `data-pt-dialog-validate`, layout primitives, `--pt-font-mono`, icons menu,
  external-link, copy, log-out. Component fixes: contrast of tabs, pagination status and
  selected list captions; scroll wrappers clip screen-reader text (it widened phone
  pages); tick hit area corrected from 42px to 44px; 44px table/value links on touch.
- Capture tooling fixes: sign-in detection now needs a `current-password` + username form
  (copy and create-user forms caused false "inaccessible"); `click` capture actions
  refuse links and submit buttons. Inventory: 3 new states (remove-admin dialog,
  deactivate dialog, audit row expanded) → 42 Ops states, 83 captures.
- Before → after (fixed fixture, same 77 captures): axe-flagged elements 635 → 0;
  controls under 44px 1,294 → 653 (desktop mouse targets; on phone only the 44px-hit
  ticks and one inline-link gallery sample remain); phone overflow 8 → 0. Report:
  `local-artifacts/ui-baselines/ops-before-vs-after-2026-12-09T04-27-46-399Z`
  (69 changed, 8 non-comparable = the old overflowing phone widths, 6 new states pending).
- Tests: 675 targeted Python tests and 12 visual contract tests passed. Phone (390px),
  tablet 768×1024 / 1024×768 and desktop checked in Chromium emulation against the dev
  server; physical phone/tablet checks pending.
- Full regression `test-results/regression-20261209-ops-pt-migration` **failed** (4 tests):
  the Cancel-link styling check did not know `pt-btn`; two opt-in pricing browser tests
  (a button overflowing at 320px, and a native confirm() the dialog replaced); a dialog
  script test whose fake ignored the attribute name. Fixed: `pt-btn` may wrap but never
  shrinks beside a field (all 83 Ops captures pixel-identical at 1280/390), test
  updates, and new tests for dialog validation, `disclosure.js` and `copy.js` (100%
  coverage; copy now reports "Copy failed"). Re-run
  `test-results/regression-20261209-ops-pt-migration-2` **passed** (7,776 application, 87
  browser, 38 migration tests; JavaScript and visual contracts) on `7917863` plus the Ops
  working tree (fingerprint `5c6c4e5a…`, unchanged during the run). Committed afterwards
  as `a7e698e` at the owner's request. Pushed to main on Dec 9 together with step 2.
- Not yet reflected in the design-system artifact: mono font token, the four new icons,
  `ink-secondary` for tabs/pagination. No SBMC, Stripe, enrollment or school-facing
  behaviour changed.

### December 9 · Design system step 1, part 1: Ops "before" baseline (local only)

- Fixed-data visual capture for Ops: 39 screens and states in
  `tests/visual/inventory.json` (`"fixture": "ops"`) at desktop 1280px and phone 390px,
  77 full-page captures. Seed: `tests/visual/ops_fixture.py` (fictional `.test` data).
  Capture: `tests/visual/capture_ops.py`. Server and browser clocks are frozen at
  2026-11-10 18:00 UTC; GitHub, Google Sheets and report sources are stubbed. Runs in
  the disposable test database (flushed first) and refuses to run during a regression.
- Commands: `node scripts/visual_compare.cjs --fixture ops --label before|after` and
  `--compare <run> <run>` (see `docs/design-system.md`). Reports record axe-core
  WCAG 2.2 AA results, tap targets under 44px and phone overflow per capture.
- Determinism: two independent captures compared 77/77 unchanged.
- Baseline kept locally: `local-artifacts/ui-baselines/ops-before-2026-12-09T01-42-19-614Z`
  (not committed; open at `/ops/ui-baselines/`).
- Before-state findings (to fix in part 2, not fixed here): 635 axe-flagged elements
  across 4 rules (color-contrast, label, select-name, scrollable-region-focusable);
  1,294 controls under 44px; phone overflow on the dashboard (625px wide), demo school
  (480), user detail (431) and incident form/edit (393).
- Also: "Design system gallery" link at the top of UI Baselines, with a link back from
  the gallery (local only). The comparison contract tests (`tests/visual/*.test.cjs`)
  now run in CI and in the regression runner; previously neither ran them.
- Chromium emulation only; physical phone checks pending. No migrations or data
  changes; no SBMC, Stripe or enrollment behaviour touched. Not committed or pushed.

### December 8 · Light-only UI and retired demos (decisions 1 and 3)

- Theme switching removed everywhere: account-menu Clean/Midnight/Mint, its CSS,
  `admin_theme_switching_enabled`, the Django-admin theme picker/API and
  `AdminPreference` (migration `0087_remove_admin_preference` drops the table and its
  saved choices; reversing recreates an empty table). **Visible change:** Django admin
  moves from dark (darkly) to light (flatly); staff who chose Midnight/Mint now see Clean.
- Removed Beverly Hills Gymnastics, DUC Learning Center, World Famed Masters, Young
  Minds LA and Multi-Form Demo: YAML, `/demo/` pages, form CSS and seed commands. KidWorks
  kept (signed customer). Their School rows remain; `/demo/<slug>/` and public apply/lead/
  trial pages now 404. Fixed the trial page, which crashed (500) for a school without YAML.
- Added `manage.py retire_school_rows <slugs> [--apply]` (dry run by default; refuses
  configured, non-demo, Stripe-linked or payment-protected schools). **Not run anywhere.**
- Multi-form tests now use a test-owned fixture config; TS e2e specs retargeted to
  `maplewood-learning` but not run. Committed with step 0 as `7917863`. Full regression
  `test-results/regression-20261208-design-foundation` passed on that revision (7,898
  Python tests, coverage 91.99%, JavaScript 97.88% lines). Pushed to main; CI run
  48189204941 passed; demo serves the new static files (checked December 9 ~01:50 UTC).
  Production remains pinned; promotion needs separate approval.

### December 8 · Design system step 0 (foundation, no visible change)

- Added Pontora tokens/components (`static/pontora/`, `core/design_system/`,
  `templates/ui/`, `pontora` template tags), opt-in form renderer, ops-only
  gallery at `/ops/design-system/`, and `manage.py design_system build|check|audit`
  ratchet (baseline in `core/design_system/baseline.json`). Guide: `docs/design-system.md`.
- Plushie brand colours and Jakarta fonts moved from scheduling CSS into
  `configs/schools/plushumi-demo.yaml` `branding:`; scheduling pages load them via
  `{% pontora_brand %}`. Plushie start/party/time pages pixel-identical at desktop,
  phone, 768x1024 and 1024x768 (Chromium emulation only; real devices pending).
  Staff pages HTML-identical apart from dynamic data/tokens.
- No migrations, no data changes, no SBMC changes. Local 8002 server restarted on the new
  code and the theme menu, Plushie pink bar and gallery re-checked.
- Owner approved deleting 4 unreferenced files found by the audit:
  `static/scheduling/integrations/inline-overview.png`, `static/scheduling/pencil.svg`,
  `templates/dashboard/_insights.html`, `templates/school_admin/programs.html`.
  Baseline tightened; program/dashboard tests (667) pass.

### December 8 · Local design-system approval review

Reverted approval-driven portal styling locally. The 18 saved decisions and screenshot comparisons remain available for review. Removed the retired prep-print partial, Chart.js bundle and unused school lockout helper/template. No data migration or deployment.

### December 7: Approved Email History and Browser Cleanup Push

- `regression-20261207-browser-cleanup` passed in 15m51s: 7,888 Python tests
  (7,763 application, 87 browser, 38 migration), JavaScript, migration drift,
  inventory and all coverage gates. Source remained unchanged; current tree
  matched `b0b8f7cbb86798514a159e2812204a590a64df8405f52b59cbca80326b2b63bc`
  before this release-record addition. Focused/repeated verification is below.
- Owner approved push on success and requested CI/demo deployment verification.
  CI and demo verification pending. Production remains pinned; hosted catalog
  mapping/activation is not part of this release. Unrelated worktree excluded.

### December 7: Browser Request Cleanup Fix and Fresh Regression

- `regression-20261207-email-history-startup` finished failed in 15m11s with
  unchanged source. Email-history scenarios passed. A staff-composer test's final
  checkbox change scheduled a debounced preview request; database flushing raced
  its server handler and deadlocked. Failed cleanup then caused a duplicate-school
  setup error in the next case; inventory correctly rejected the incomplete run.
  Application, migration, JavaScript and coverage stages passed. No push occurred.
- The composer test now waits for the final preview response and cleared status.
  The shared browser fixture tracks this live server's Django request lifecycle,
  closes the browser, and waits up to 15 seconds for active handlers before test
  database cleanup. Timeout reports pending request paths; signal handlers are
  disconnected even on failure. No blanket sleeps, retries or suppressed failures.
- Added unit coverage for waiting, bounded failure, listener cleanup, other-server
  isolation and preservation of original test errors. 34 focused lifecycle/composer/
  notification browser tests passed; 11 lifecycle/composer tests passed again under
  coverage. Evidence: `test-results/browser-cleanup-targeted.xml` and
  `test-results/browser-cleanup-repeat.xml`. No production application code changes
  beyond the separately recorded email-history fix; no new UI states in this step.
- Owner requested another full regression. Launching detached into
  `test-results/regression-20261207-browser-cleanup/` with revision/fingerprint,
  durable stage logs/status and bounded sleep prevention. Results pending the
  owner's next status check. No push/deployment; keep this source snapshot stable.

### December 7: Email History Fix Regression Requested

- Owner requested a fresh full regression for the email-history startup fix.
  Launching the established detached runner into
  `test-results/regression-20261207-email-history-startup/`, recording revision,
  source fingerprint, stage logs/status and bounded sleep prevention.
- No competing local test runner was active. Results remain pending until the
  owner requests a status check. No push or deployment; preserve tested source
  until the run completes.

### December 7: Email History Startup Race (Local Fix)

- CI for `19e65f4` failed the 768x1024 notification browser scenario: a native
  email disclosure opened before the deferred history script initialized, so its
  toggle event was missed and details/Resend never loaded. CI trace confirmed a
  full-page filter fallback before script startup, not the intended AJAX path.
- Shared initialization now loads already-open disclosures, retaining existing
  loading/deduplication and authorization behavior. Updated the asset version.
  No notification policy, delivery service, payment or business-record changes.
- Added deterministic delayed-script browser coverage at 1440x900, 390x844,
  768x1024 and 1024x768, plus a JavaScript regression test. Both reproduced the
  failure before the fix. Existing filtering test now explicitly waits for loaded
  scripts and verifies the asynchronous response instead of accepting navigation.
- Verification: 89 targeted application/browser tests and 12 JavaScript tests
  passed; phone/tablet captures inspected for loaded preview and Resend. Browser
  tests verify actual queued state. Physical devices and hosted acceptance remain
  unverified. Evidence: `test-results/email-history-startup-fix.xml` and browser
  captures/traces. No full regression rerun, push or deployment for this fix yet.
  Earlier full-regression success does not cover this follow-up. Rollback is the
  scoped script/template reversal; no data migration is involved.

### December 7: Approved Shared Program Compatibility Push

- Full regression `regression-20261207-shared-program-review` passed in 15m32s:
  7,881 Python tests (7,760 application, 83 browser, 38 migration), JavaScript,
  migration drift, inventory and all coverage gates passed. Targeted tests: 313
  passed. Source remained unchanged throughout the full run.
- Before this release-record addition, the current tree exactly matched the run
  fingerprint `d2843470972a211eb41ec180923b267fc7cdc90058a6ed40952fa8d34886858e`.
  Owner approved push to main on success. CI and automatic demo deployment are
  pending; production remains pinned. This push does not apply hosted program
  mappings or activate SBMC's catalog. Hosted migration and acceptance remain
  separate pending steps. Unrelated nested-worktree changes are excluded.

### December 7: Shared Program Regression Requested

- Owner requested full regression after the critical self-review and 313 passing
  targeted tests. Launching the existing detached runner into
  `test-results/regression-20261207-shared-program-review/`, with revision,
  working-tree fingerprint, per-stage logs/status and bounded sleep prevention.
- Results pending owner-requested status check. No push, deployment or hosted
  migration authorized by this run. Preserve this source snapshot until completion.

### December 7: Shared Program Compatibility References (Local Only)

- Critical self-review found and reproduced two additional edge cases: an
  unchanged instructor edit added a redundant compatibility assignment, and an
  inactive internal reference could trigger a duplicate-name error. Fixed both:
  unchanged selections preserve exact links; retired references are reused without
  reactivation. Both regression tests failed before the fixes.
- Post-review targeted verification: **313 passed in 3m02s**, including eight
  browser journeys and repeated scheduling on/off checks. Evidence:
  `test-results/shared-program-self-review.xml`. Second code-review pass found no
  further blocking issue in the changed paths; `git diff --check` passed. No UI
  presentation changed in this pass; earlier manual viewport checks remain the
  manual evidence, not a new hosted verification. Ready for full regression,
  which has not been started. Hosted migration/acceptance remains pending.
- Read-only hosted inspection confirmed eight SBMC lesson services (regular/trial
  pairs) targeting four Forms programs; all program references were null and
  catalog activation was off. The prior one-service-per-program rejection prevented
  this explicitly requested shape. No hosted data was changed.
- Mapping now accepts explicitly reviewed many-to-one entries and reports grouped
  references in its dry run. Existing services, instructor links, series, snapshots,
  offers, bookings and payment records are not rewritten by the command. Stale,
  foreign, missing, duplicate-ID and conflicting mappings remain rejected;
  production/non-demo restrictions and local-only activation guard remain intact.
- Shared selectors show each program once; existing editors retain their original
  compatibility reference. Instructor validation/filtering and trial grouping use
  program identity only for activated catalogs. Teacher edits retain existing
  references for selected/archived programs. Legacy schools retain exact-service
  behavior. No new editable catalog, customer-name branching or schema migration.
- Final targeted run: **312 passed in 3m04s**, including eight browser journeys
  covering single/multiple references, customer checkout (controlled Stripe/SMTP),
  confirmation/calendar evidence, competing claims and expiry/late payment.
  Tests also cover repeatable dry run/apply, preserved history, private/group
  editors, school isolation, permissions, deactivation and bounded instructor
  picker queries. Evidence: `test-results/shared-program-migration-final.xml`.
- Repeated automated scheduling on/off checks cover both catalog configurations,
  blocked scheduling/editor routes, intact records, Forms programs and external
  booking handoff. Manual local SBMC off/on check confirmed Schedule navigation
  disappears, Forms/Add Program remains available, and Instructors returns on
  re-enable. Local scheduling was restored ON; no sample bookings were saved.
- Chrome manual checks: local SBMC trial program/instructor selection on desktop
  and 390x844 phone; Plushie calendar/filter/session details on desktop, phone and
  approximately 768x1024 / 1024x768 tablet emulation (zoom rounds one axis to 767).
  Physical-device checks remain pending. Viewport overrides were reset.
- Existing catalog documentation and visual inventory updated. No push, deployment
  or full regression started for this change. Hosted dry-run/apply/activation still
  requires review and approval. Do not reuse local service IDs on hosted demo.
  Rollback before activation is source-only; after activation, turn the catalog
  gate off before reverting these compatibility-aware callers, without deleting
  links/history. Production and Plushie configuration remain unchanged.

### December 7: Approved Push of Compact Actions and Editor Gate Fix

- Owner approved pushing these fixes to main. Regression
  `regression-20261207-admin-catalog` passed in 15m29s: 7,866 Python tests
  (including 79 browser and 38 migration tests), JavaScript, inventory and all
  coverage gates. The pre-release-record tree exactly matches its fingerprint
  `d9a94e747c6cdb993502ce8f61d5641cc98db99f86491ce69bfb589ac71ffcc7`.
  Only this release-record addition follows the verified tree.
- CI and automatic demo deployment remain pending. Production stays pinned.
  This push does not apply program mappings or activate the hosted SBMC catalog;
  the read-only mapping inspection still needs Render shell access. Hosted
  Instructor workflow and full trial journey acceptance remain release blockers.

### December 6: Compact Actions and Editor Activation Boundary (Local)

- Standardized opted-in school-admin Search, Tags, list actions and Forms program
  actions using shared compact styles: 30px desktop mouse controls and 44px
  phone/touch targets. Removed conflicting per-button geometry and refreshed CSS
  asset versions. Existing booking-admin controls remain unchanged.
- Calendar actions, agenda links and the session editor now share one activation
  check: both the editor preference and migrated catalog must be enabled. Inactive
  catalogs retain existing destinations instead of receiving editor links that 404.
  No catalog activation, mapping, business data or publication/payment changes.
- Targeted verification: 212 application tests passed, including eight desktop/
  phone and mouse/touch browser journeys; another 30 visual-tooling and test-safety
  tests passed. Evidence: `test-results/ui-catalog-targeted.xml` and
  `test-results/ui-verification-tools.xml`. Activation tests exercise all four
  preference/catalog combinations and follow generated destinations.
- Manual Chrome checks: SBMC and Enrollment Request list controls, Tags/Columns
  menus, SBMC Forms programs, Instructor dashboard/dedicated edit and unsaved trial
  modal. Plushie calendar filters and session details checked on desktop, phone and
  tablet portrait/landscape emulation. No records saved. Physical devices remain
  unverified. Temporary viewport overrides were reset.
- Private paired captures are in
  `local-artifacts/ui-baselines/2026-12-06-compact-actions/` for the existing local
  Ops baseline viewer. All 14 comparisons are explicitly non-comparable, not
  passes: Chrome's local/demo zoom differs, with additional record/configuration
  differences. Named-control evidence and reference images remain available;
  thresholds and masks were not weakened to manufacture visual matches.
- Hosted Instructor restoration remains blocked: demo catalog activation is off;
  external database and existing SSH access are unavailable. Render shell access is
  required for the approved read-only mapping dry run. No mappings were inspected
  or applied, and no hosted activation was performed. Demo is not ready for Emily.
- Full regression requested, launching detached into
  `test-results/regression-20261207-admin-catalog/` with revision/tree fingerprint,
  durable logs/status and bounded sleep prevention. Results pending owner check.
  No push/deployment. Rollback is scoped source reversal; no database rollback.

### December 6: Hosted Verification of 43168e6

- CI run 47760883952 passed all four Python partitions and the final test gate:
  https://github.com/ketangan/student_enrollment_portal/actions/runs/47760883952.
  Demo web deploy `dep-dcb50icipgvc73b3u4sg` became live at 10:22 PM Pacific;
  maintenance `dep-dcb50ikipgvc73b3u5og` at 10:21 PM. Both run
  `43168e6fcf92c6b550fe036200efd27dd66274f4`. Production web and maintenance
  remain live on `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`.
- Hosted SBMC repairs verified: Forms displays all four Programs; the former
  scheduling Programs route redirects to Forms; Schedule and Instructors load
  without the prior room-policy 500. Calendar/List switching displays the same
  four current-week lessons, and next week displays 16 events. Leads Search is
  29.5px high again, its Columns menu opens/closes, and Submissions loads.
- **Not ready for Emily:** lesson details and New Trial open a modal error.
  Render logs confirm 404 responses for private occurrence 84 and new Trial at
  10:23 PM Pacific. `school_workspace` supplies editor links based on the workflow
  preference, whereas `session_editor.require_editor` additionally requires
  `unified_program_catalog`. Hosted activation remains off: the older Instructor
  setup/Lesson types screen is visible and Rooms is disabled. This caller/endpoint
  gate mismatch must be corrected; do not bypass activation merely to hide it.
  Reviewed mappings/activation and the hosted trial checkout/email/calendar
  acceptance journey are still pending. Public Trials redirects to the lead form;
  its instrument options load, but no new lead was submitted in this check.
- Plushie smoke checks passed on the deployed revision: selectable Dec 12 workshop
  time, design/color selection, adding a second unsaved participant, calendar
  location/day drill-down, session details modal, workshop filter menu, Studio Prep,
  and an existing party reservation/guest/materials view. No booking, payment,
  notification, preparation status or hosted configuration was changed.
- Chrome responsive checks used 1280x900 desktop, 390x844 phone, and Plushie
  768x1024 / 1024x768 tablet viewports. Screenshots are retained privately in
  `test-results/demo-verification-43168e6/`. Physical devices, printing, real
  checkout and Emily's exact school-admin role remain unverified; operator access
  and responsive emulation are not substitutes for those checks.
- Verification record only; no new application edits, push or deployment.

### December 6: Approved Main Push - SBMC Repairs and Local Baselines

- Owner approved pushing the accumulated repair and visual-baseline tooling changes.
  Regression `regression-20261206-navigation-scope` passed in 15m09s: 7,854 Python
  tests (including 71 browser journeys), 336 JavaScript tests, migrations, inventory
  and coverage gates. The pre-commit tree matched its recorded fingerprint
  `16ebab145e09b01792d0e4a188bc02ee3c03142fbe9447ed36d5670144e30e94` exactly.
  Only this release-record addition followed that verification.
- Main push triggers CI and then demo deployment. CI/deployment and hosted smoke
  verification remain pending; this is not approval to share the demo with Emily.
  Production web/maintenance remain pinned and unchanged.
- UI Baselines remains restricted to local DEBUG/loopback superadmins. Captures,
  authentication state and local account credentials are excluded from the commit.
  Existing Plushie availability repair history and the separate nested worktree
  are preserved. No catalog activation or hosted account changes are part of push.

### December 6: Program Navigation Scope Correction (Local)

- The prior regression finished in 15m10s with three Enrollment Request Demo
  navigation failures (7,845 Python passes). Its inventory gate also failed because
  a partition contained failures; migrations, browser, JavaScript and coverage gates
  passed. Source remained unchanged during that run.
- Fixed the over-broad program-field-based redirect rather than weakening those
  three tests. Added validated operator navigation preference `programs_in_forms`,
  default false, enabled only in SBMC review YAML. Catalog activation still implies
  Forms placement; navigation preference alone never activates catalog migration,
  trial booking, room management or payments. Existing Schools/Plushie/Enrollment
  Request defaults stay unchanged. Program create/edit return links use the same
  placement helper. No database changes or new editable catalog.
- Focused run: 345 passed, including the three original failures unchanged, strict
  configuration tests, activation boundaries and program-form return navigation.
  Evidence: `test-results/sbmc-navigation-scope-targeted/`.
- Chrome desktop 1280x900 and phone 390x844 checks confirmed Enrollment Request's
  Programs page stays reachable and SBMC's old route goes to Forms with Programs
  visible. Visual inventory now explicitly includes Enrollment Request navigation;
  paired hosted capture for that new scenario is pending (not a visual match).
- Fresh regression requested and launching detached into
  `test-results/regression-20261206-navigation-scope/`. Results pending owner check.
  No push or deployment. Rollback requires only scoped source/config reversal;
  do not change catalog activation or remove historical records.

### December 6: SBMC Baseline Repairs (Local, Awaiting Regression)

- Restored the existing Forms -> Programs controls independently of scheduling
  and catalog activation. The old Programs destination redirects to Forms when
  the Forms placement is configured or catalog activation is complete; it no longer
  supplies a duplicate tab for that configuration (see scope correction above).
- Room policy now follows the existing open-trial activation gate: valid YAML can
  arrive before catalog activation without crashing shared scheduling context.
  Until activation, legacy room behavior remains; new room-management controls
  stay unavailable. Invalid configuration still fails validation. No catalog
  migration, mappings, availability, publication or payment records were changed.
- Enrollment admin no longer loads the scheduling journey stylesheet. Scheduling
  keeps its existing styles, while Leads/Submissions/Forms use the shared admin
  styles. Reused existing permission checks, program forms, room policy and routes;
  no new catalog, school-name branch or alternative scheduling service.
- Owner requested local `admin` Ops access. Configured and authenticated only in
  the verified existing preview database; verified the Ops baseline returns 200.
  Hosted credentials and permissions are unchanged; credentials are not stored here.
- Focused verification: 151 passed, evidence in
  `test-results/sbmc-baseline-repairs-targeted-final/` (revision, matching before/after
  fingerprints, log and JUnit). First attempt had an outdated navigation assertion,
  corrected to assert the existing Forms buttons and then rerun successfully.
- Chrome checks: six affected SBMC screens at 1280x900 and 390x844; Programs visible,
  old route redirects, scheduling/instructors load, compact desktop Leads controls.
  Plushie booking/calendar/Studio Prep also loaded without document overflow at
  desktop/phone and 767x1024 / 1024x767 tablet CSS sizes. Physical touch-device and
  full booking/payment journeys were not repeated in this repair pass.
- Retained new local-versus-demo evidence at
  `local-artifacts/ui-baselines/20261206-sbmc-repairs/`, accessible from local Ops.
  Hosted reference failures and different record/configuration states remain
  explicitly flagged. The earlier production/demo baseline is unchanged.
- Full regression requested: launching detached with the established runner into
  `test-results/regression-20261206-baseline-repairs/`; results pending owner check.
  No push/deploy authorized. Hosted demo still needs these code repairs and reviewed
  catalog activation before it can be declared ready. Production remains pinned.
- Rollback: revert these scoped source changes if needed; no schema or business-data
  rollback required. Do not deactivate an already migrated catalog or delete history.

### December 6: Local UI Baseline Audit (Not a Demo Release)

- Scope: read-only production/demo audit and local comparison tooling. No push,
  deployment, migrations, seeds, hosted settings changes or business-record writes.
  Baseline: production `6ebf7fe` versus demo `9d81ae2`; both web/maintenance revisions
  checked through Render. Existing port 8002 preview restarted with the same settings,
  database and Stripe-test flag to load the local Ops routes.
- Local Ops: `/ops/ui-baselines/` (superadmin, DEBUG, loopback host and client only).
  Saved runs live in ignored `local-artifacts/ui-baselines/`, separate from disposable
  test output; reference captures are
  retained, with redacted PNGs and diffs served through an allowlist. Reports contain
  private application information and must not be published or committed. No auth
  tokens or credentials are included. Raw captures are not exposed by the Ops route.
- First baseline: `20261206-sbmc-audit/index.html`, 64 screenshots: 11 equivalent
  SBMC screen pairs at desktop 1280x900 and phone 390x844, four demo scheduling
  entry points at both sizes, and three Plushie reference screens at those sizes
  plus tablet 768x1024/1024x768. Initial viewport only, not full-page visual coverage.
- Confirmed blockers: Schedule, Programs and Instructors each raise the same
  `Room management requires the shared program catalog` exception. Render tracebacks
  at December 7 04:12:38-39 UTC correlate all three routes to `_context`/`room_policy`.
  Forms hides Programs under simplified scheduling without catalog activation.
  `school-journeys.css` also enlarges unrelated admin controls: desktop Leads Search
  30px -> 44px and Columns 26px -> 44px. These are not ordinary record differences.
- Approved tags, Broadcast and email-branding additions are classified separately
  from regressions. Team/Email workspace restructuring needs explicit review;
  a different navigation layout is not proof that the underlying action disappeared.
  Production has no scheduling equivalent; Plushie has no SBMC production counterpart.
  Missing details/dialogs, exact school-role permissions, local scheduling-off and
  physical-device checks remain pending, not matches. This is not demo-readiness approval.
- Targeted verification: Ops permission/host/path tests and comparison tests only;
  test artifacts under `test-results/visual-baseline-*`. Anonymous public local/demo
  Playwright run produced four unchanged and four changed viewport comparisons;
  other inventory entries remained pending. No full regression started.
- Final focused run: 11 Python tests and 6 JavaScript tests passed, with revision,
  working-tree fingerprints, logs and exit codes in
  `test-results/visual-baseline-final/`. Verified local Ops access and report images
  in Chrome at 1280x900 and 390x844 CSS pixels; no horizontal document overflow.
  The report records 10 changed, 26 non-comparable, 6 failed and 10 pending
  screen/viewport cases. The six failures are three broken routes at two sizes,
  not six separate defects. No business-regression fixes were made by this audit.
- Commands (repository root; existing servers only):
  - Full visual inventory: `node scripts/visual_compare.cjs`
  - Selected scenarios: `node scripts/visual_compare.cjs --screens enrollment,submissions,calendar`
  - Rebuild the retained audit report: `node scripts/visual_compare.cjs --report local-artifacts/ui-baselines/20261206-sbmc-audit`
  - Default reference is deployed demo, candidate is local. Set `VISUAL_DEMO_REVISION`
    to the checked deployment revision, otherwise it is explicitly unverified.
    Staff capture needs existing authenticated Playwright storage-state paths in
    `VISUAL_DEMO_STORAGE_STATE` and `VISUAL_LOCAL_STORAGE_STATE`, outside source/report
    folders. Without them staff scenarios are pending, not silently skipped as passes.
    Production is excluded by default; only an authorized audit uses
    `--reference production --candidate demo --allow-production-readonly`.
  - Reports print their output path and appear in local Ops. Exit 1 means changes,
    failures or pending comparisons require review; exit 2 is a tooling failure.
- The separate runner does not reuse the seeded E2E global setup, start servers,
  create databases or change records. Its request guard blocks business POSTs and
  destructive GET destinations. Existing auth helper is Django-admin-specific,
  so this runner consumes explicit operator storage state rather than changing roles.
- Deployment/rollback: local only. No production promotion authorized. Removing the
  local routes/nav/tool files disables access without changing school data; archived
  screenshots can remain locally. Step 5 release enforcement is not wired into CI.
- Owner approved a separate `local_ops_review` superadmin account after the supplied
  local login failed. Created only in the existing preview database; no existing
  account or hosted permissions changed. Credentials are not in source or reports.

### December 6: Plushumi Hosted Demo Availability Restored

- Read-only hosted diagnosis found booking enabled but zero future workshop
  sessions. Pasadena's last session started December 4 at 10 AM local; the
  other four studios' last sessions were November 1. The public studio picker
  derives its options from bookable sessions, so expired sample dates produced
  an empty picker. This was reproduced on prior revision `344aa2f`; it was not
  introduced by the SBMC release. The exact first empty-page request is unknown.
- Restored 20 demo-only sessions using the existing `workshop_schedule.save`
  preview/apply service, normal permissions, validation and audit logging:
  four Saturdays, December 12 through January 2, at 10 AM in each location's
  timezone. Reused existing offering prices, rooms, capacities and durations.
  No application behavior, payment settings or production records changed.
- Dry-run job `job-dcb1smh7lnhs73d97s20` and repair job
  `job-dcb1t57lk1mc73c0qjn0` succeeded. Created session IDs 74-93; transaction
  checks preserved all 73 pre-existing sessions and 56 reservation rows and
  confirmed 20 bookable sessions. To roll back availability, review these IDs
  through normal cancellation/impact handling; never delete subsequent bookings.
- GitHub CI run `47735045239` passed; demo web and maintenance both deployed
  `9d81ae2`. Targeted workshop schedule, experience and hosted-isolation tests:
  134 passed in 110.33s on that revision, with no application source edits.
  Result: `test-results/plushie-availability-20261206.xml`.
- Hosted browser verification: all five studio selectors show times; Pasadena
  date/time selection opens participant/design choices; age and design/color
  selection work. Desktop 1280px, phone 390x844 and tablet 768x1024/1024x768
  responsive checks performed; no document horizontal overflow. Physical
  tablet/touch and a new hosted Stripe payment were not performed in this check.
- Readiness checks must include future **bookable** session counts per intended
  studio, not just green tests or successful page loads. This finite sample
  schedule ends January 2, 2027 and must be replenished before it expires.
  No automatic publishing/refresh policy was introduced. Existing seed preserves
  old dates intentionally; rerunning it alone does not refresh an expired schedule.

### December 6: Approved Main Release With Trial Activation Gate

- Owner authorized pushing the accumulated SBMC/shared scheduling changes and
  the separate booking-audit/Square diagnostics work to main after regression.
- Final regression `test-results/regression-20261206-activation-gate` passed in
  15m01s: all 7,830 Python and 336 JavaScript tests, migration drift, inventory
  and coverage gates. Source stayed unchanged with fingerprint
  `179d86805aef02df0807c64a9fc2c1668af71a4331c55e6fe8e83e2b9b983552`.
  Pre-commit working tree matched that fingerprint; only this release note and
  trailing-blank-line cleanup in two files followed. Prior focused verification passed 276 tests including the
  desktop/mobile trial journeys. GitHub CI must check the committed revision.
- Main triggers demo web/maintenance deployment only after CI passes. Production
  promotion is not authorized and production remains pinned. Hosted catalog
  activation, mappings, sample sessions and end-to-end acceptance remain pending
  the explicit setup/verification steps in the activation-gate entry below.
- Include core migration 0086 and scheduling migrations 0070-0078 in order;
  retain historical booking/payment records. Do not reverse schema or delete
  data as a rollback. Keep the activation gate and prefer forward corrections.
  Square diagnostics remain disabled by default; no school preference is enabled
  by this release. The unrelated nested worktree is excluded from the commit.

### December 6: Trial Activation Gate Before Main Release

- Owner approved including the separate booking-audit/Square diagnostics work in
  the main release. Its December 3 entry remains separate; diagnostics stay off
  by default. No push or hosted activation has yet been performed.
- Pre-main regression `test-results/regression-20261206-pre-main` passed:
  7,817 Python tests (including 71 browser and 38 migration tests), 336 JavaScript
  tests, inventory, migration-drift and coverage gates. Duration 15m25s; unchanged
  fingerprint `281516e0e6989d327b1962b394e8ed00e3f46df2ac191522a9856c3658c90922`.
- Subsequent release inspection found YAML could switch an unmapped hosted
  school to session-only trials. The shared workflow policy now requires both
  `open_trial_booking` and the school's database `unified_program_catalog` flag.
  All existing callers reuse that effective policy; no customer-specific branch,
  extra settings source, availability-based fallback or data migration added.
- Before activation, legacy catalog/selection/booking remain available. Existing
  payment links and settlement survive activation changes. Activated schools with
  no open sessions stay empty rather than falling back to legacy offers. Legacy
  offer retirement also remains blocked until activation.
- Final targeted run `test-results/trial-activation-gate-release-20261206`: 276
  passed, including four browser trial journeys (desktop 1440px and phone 390px;
  controlled Stripe/SMTP transport), unchanged fingerprint
  `75d37fce647546ae9355ae4c53a2821d023f9ad72d0a338eced53e126ef378ab`.
  Earlier failures were test setup/status assertion errors and remain logged.
  Manual in-app browser checks on local port 8002 at 1280x720 and 390x844 verified
  trial choices and selectable times, with no horizontal phone overflow or saves.
  Hosted flows and physical devices were not checked. Full regression has not
  been rerun after this gate; the earlier passing run is baseline evidence only.
- Deploy code/schema to demo through main/CI, retaining hosted catalog activation
  off. Before activating, back up and inspect hosted program mappings, dry-run
  and apply reviewed mappings, prepare eligible open trial sessions, then explicitly
  activate and verify hosted checkout/email/calendar. Do not reuse local record
  IDs. Production stays pinned. Prefer a forward fix; do not remove this gate as
  a rollback or reverse booking migrations/delete history. Existing session-based
  booking data requires review before reverting a school's activation.

### December 6: Regression Review and Admin Test Correction

- Full run `test-results/regression-20261206-modal-navigation` completed in
  15m11s with an unchanged source fingerprint. Of 7,813 Python tests, 7,812
  passed and one operator-admin test failed; 336 JavaScript tests and their
  coverage gates passed. Python module coverage, migration drift and all 38
  migration tests passed. Migration testing was the longest worker (14m51s).
- The admin test omitted the required `trial_fee_cents` field from its POST.
  Updated the test to submit the displayed fee and verify both default and
  custom fees survive scheduling activation. Added missing/out-of-range fee
  rejection checks, asserting no profile change or audit entry is saved.
  No application code, validation, payment policy or customer data changed.
- The full-run inventory gate also failed because one partition failed. Separate
  inspection confirmed all 7,813 collected tests were assigned exactly once and
  executed. The gate remains unchanged; the original run remains marked failed.
- Targeted admin, session trial catalog, open trial booking and checkout tests:
  80 passed in `test-results/regression-admin-fix-20261206`, exit 0, unchanged
  fingerprint `d8f3b68d8187e5e970ecf9c5cc7a21b07d7bef24b9633526aa95dcee9d20377a`.
  Only this documentation entry changed afterward. No UI change or new manual
  browser check. No second full regression, push or deployment performed.
- Test-only correction requires no activation or data migration; rollback is
  limited to the test edits. Full-suite verification of the corrected tree has
  not been rerun; retain normal CI/release approval checks.

### December 6: Dashboard and List Modal Actions (Local Review)

- Upcoming Dashboard lessons use the existing session editor and shared dialog
  assets under the existing `session_editor` configuration and edit permission.
  Dashboard changes refresh its agenda only after a confirmed save. Calendar/List
  retain their existing in-memory refresh behavior; no new scheduling engine.
- Dashboard modal entries and Schedule List titles/Details are buttons, not links
  to legacy series pages. Normal/modified clicks open the modal; these controls
  have no link target for new-tab navigation. Existing past/cancelled read-only
  enforcement, permissions and other configurations remain unchanged. Direct legacy
  URLs and non-modal workflows are not removed by this change.
- Verification: 199 server tests passed in
  `test-results/modal-actions-server-final3-20261206` (fingerprint
  `9410efe96ea610cab8d0838ffa81198cd048be4bb5a197491c0622e1b595a766`).
  68 JavaScript checks passed in `test-results/modal-actions-js-20261206`;
  subsequent edits only corrected the server test's configuration and its inspection
  of List HTML embedded in event data. Earlier setup/assertion failures remain logged.
  Both runs record revision, fingerprints, logs and exit status.
- Manual Chrome desktop 1837x996 and phone emulation 390x844 (also 487x1055):
  Dashboard Trial/Private modals, keyboard activation, Cancel/Escape, List title and
  Details buttons, past-session disabled fields, Command-click, and Calendar/List
  switching checked. No lesson records saved or cancelled during UI checks.
  Physical devices and local Plushie UI remain unverified; its local profile is
  unavailable. Shared calendar compatibility is covered by targeted tests.
- Local port 8002/assets refreshed only. No migration, push, deployment or full
  regression. Any deployment requires separate approval. Roll back these scoped
  UI/agenda changes and refresh assets/server; no data rollback is required.

### December 6: Consistent Session Navigation (Local Review)

- Existing `session_editor` configuration now routes instructor/room session cards
  and their deletion-impact links through one calendar deep-link helper. Links
  select the location-local date and highlight/focus the exact occurrence, not
  every occurrence in its series. Other configurations retain their destinations.
- Calendar and in-memory List rows use the same protected editor. Past/cancelled
  lessons and groups render that form disabled, retain historical resource/student
  selections, omit save/cancel-session actions, and reject write/validation calls.
  Dated Calendar/List feeds include cancelled items for this workflow only;
  availability/capacity and instructor overview queries remain unchanged.
- Verification: 190 server tests passed in `session-navigation-final2-server-20261206`
  (fingerprint `9eece4119268cccbaa39bdcf2640c85a28bac9853cdbb3de36ae962f30527cd1`).
  Final keyboard-focus adjustment and asset version then passed 66 JavaScript
  checks in `session-navigation-final-focus-js-20261206` (fingerprint
  `2158689f421c7768dd176ac826290adc730776024d50a514da2a5cf1fb2f8e4b`).
  Each run records revision, log, exit status and unchanged-run fingerprints.
  Earlier failures identified missing cancelled feed rows and an incomplete JS
  DOM stub; corrected before the successful runs above.
- Manual Chrome: desktop 1837x996 and phone emulation verified at 390x844 CSS
  pixels, plus 487x1055. Checked all four source links, exact highlighting,
  Calendar/List modal opening, disabled past values, Close/Escape and final focus.
  No manual saves or deletions. Cancelled sessions covered by targeted tests;
  physical devices and local Plushie UI remain unverified (existing local profile
  unavailable); shared-calendar compatibility tests pass.
- Port 8002 server/assets refreshed only. No migration, customer data changes,
  full regression, push or deployment. Deployment requires separate approval.
  Rollback this navigation/read-only change and refresh assets/server; no data
  rollback needed. Do not revert unrelated accumulated local changes.

### December 6: Open-Slot Program Labels

- Shared compact calendar titles now use `Trial <program> slot` and
  `Private <program> slot`, preserving the catalog name verbatim. Assigned
  participant titles, group class titles and noncompact calendars are unchanged.
  Narrow cards retain existing ellipsis, full tooltip and tap-to-editor behavior.
- `calendar-open-program-20261206`: 46 JavaScript checks passed, unchanged
  fingerprint `a74e0cd429bb6ca9915e49126c2767ab3e6e3e7754dbbd8d5ce4e2383a6cdca8`.
  Checked Chrome desktop 1837x996 and phone emulation 390x844; opened/closed
  an open Trial editor without saving. Physical-device checks remain pending.
  Local assets/server refreshed only; no data changes, push, deploy or regression.
  Rollback: revert this title expression/cache version and rebuild static assets.

### December 6: Conditional Calendar Scrolling and Local Examples

- SBMC local review alone enables `calendar.display.scroll_outside_hours_only`.
  Day/week grids use natural height when all visible events fit 9 am-6 pm.
  An earlier/later event enables the bounded scrolling container; filtering it
  away or navigating back restores full height. Month and other-school defaults
  remain unchanged. The shared event delivery/cache path controls this, without
  extra requests or changing booking rules. Page scrolling and phone horizontal
  week navigation remain available.
- Added 18 local session occurrences through existing editor validation/save
  services, after a rolled-back dry run: all four programs with open trials and
  private sessions, assigned trials, recurring assigned private lessons, recurring
  open trials, simultaneous sessions in separate rooms, 30/45/60-minute durations,
  and draft groups at 0/2, 1/2 and 2/2. Four explicitly fictional enrolled students
  were added for Cello/Viola using `.invalid` emails; existing students reused where
  eligible. No instructor hours, room limits or existing records were changed.
- Main examples: December 7-13, 2026. Early trial: December 17 at 8:30 am, to
  exercise conditional overflow in the following week. No notifications or paid
  transactions; group assignment uses existing zero-value internal roster orders.
  Fixture ID manifests: `/private/tmp/calendar-review-samples-20261206.json` and
  `/private/tmp/calendar-review-parallel-20261206.json`. Local scripts refuse the
  hosted database and repeated application. Do not deploy these fixture scripts.
- Verification: `calendar-scroll-server-20261206` 72 passed;
  `calendar-scroll-js-final-20261206` 45 passed. Fingerprint unchanged during both:
  `5ec2ce073abd3b8f509acd2a3499f53b672a6111f98f8fd5e399638223498bc7`.
  Chrome 1837x996: normal grid client/scroll height 704/704; outside-hours week
  599/740; filtering to Piano restores 704/704. Phone emulation 390x844: normal
  921/921 and outside-hours 598/969, no document horizontal overflow. Opened and
  closed the partial-group editor without saving. Physical-device checks pending;
  fresh manual Plushie remains unavailable as previously noted.
- Local assets/server refreshed; no push, deployment or full regression. To undo
  presentation, disable the new flag and rebuild assets. Sample cleanup requires
  reviewing the manifest IDs for subsequent user bookings/edits first; use normal
  cancellation/archive flows rather than deleting student/payment history.

### December 6: Program Tooltips and Calendar Display Hours

- Supersedes the tooltip heading below: use the shared program name (service/title
  fallback for legacy unmapped records), then local start/end time and participant
  names. Lesson programs are joined in the existing query, without per-row queries.
- SBMC review YAML alone sets `scheduling.calendar.display` to 9-18 hours and
  36px half-hour slots (previous desktop density: 22px). Validated operator config,
  not booking-hour restrictions. Shared calendar retains flexible limits for
  outside-hour sessions and at least 48px phone slots. Other defaults unchanged.
- Reused existing event projection, tooltip, renderer and responsive slot sizing;
  no new forms, persistence, delivery, payment or permission paths. No data edits.
- Targeted runs: `calendar-program-grid-20261206` 95 passed;
  `calendar-program-grid-js-20261206` 44 passed. Both source fingerprints unchanged:
  `b36101fc4cde7e2f83524943824599af934cac34bea8ffb35bde2f1865326aa0`.
  Chrome desktop 1837x996 and phone emulation 390x844 checked: program tooltip,
  taller grid, editor open/close without saving, no phone document overflow.
  Physical-device and fresh Plushie UI checks remain pending as noted below.
- Local assets rebuilt and existing port 8002 server refreshed. No push/deploy or
  full regression. Rollback this display configuration and tooltip changes,
  rebuild assets and restart local server; no database rollback required.

### December 6: Session Participant Tooltips

- Local SBMC review on port 8002 only, through the existing compact-calendar
  opt-in. Shared tooltip shows `Private/Trial/Group · start–end time`, followed
  by comma-separated occurrence participant names or `No participants`.
  Times use the scheduling location timezone. Names are rendered as plain text,
  wrap without truncation, and come from batched roster reads, not per-event calls.
- Canceled/removed assignments are excluded. Saved legacy participant names are
  preserved rather than substituted with purchaser names. No schema/data writes,
  booking, payment, publication, occupancy or List-view behavior changes.
- Hover and keyboard focus reveal the tooltip; Escape dismisses it. Focus-driven
  scrolling keeps it positioned. Phone taps retain the existing session editor.
- Verification: `calendar-tooltip-final-20261206`: 122 passed in 20.01s;
  `calendar-tooltip-js-final-20261206`: 52 passed. Durable results under
  `test-results/`; both final runs report unchanged source fingerprint
  `da54e37cfe42d5b162c1f7cf3ab80b97f2354556869c055ac47156c297d68041`.
  `git diff --check` passed. No full regression, push or deployment.
- Manual Chrome: desktop 1837x996 and phone emulation 390x844 CSS pixels;
  checked two-line text, multiple names, empty roster, keyboard focus/Escape,
  and phone editor open/close without saving. Physical-device checks remain
  pending. Fresh Plushie manual checks remain blocked by the missing local
  profile noted below; shared noncompact rendering is covered by automated tests.
- Rollout requires approval. Rollback removes only tooltip presentation/metadata
  and rebuilds static assets; preserve unrelated pending work and all saved data.

### December 6: Calendar Format and Occupancy Presentation

- Local SBMC review, port 8002 only; no push/deploy or full regression. Reused
  the shared calendar renderer and existing `compact_schedule` opt-in (only the
  SBMC review YAML enables it). Other calendar defaults and List table remain.
- Private/orange, Trial/purple and Group/blue are distinct from occupancy:
  dashed Open, partial count/bar, filled Full. Single-student formats cannot be
  partial. Existing active reservation totals and occurrence assignments/claims
  supply counts in bounded queries. Awaiting-payment and payment-review states
  cannot be highlighted as open; canceled events retain their existing visibility
  policy and gray styling when present. Past empty events are not bookable.
- Highlight open spots is a client-side emphasis toggle, not a filter or publishing
  switch. Open indicates assignment capacity, not customer publication eligibility.
  Existing draft status remains available in details/accessible descriptions.
- No schema, data, notification, payment, publication or capacity-policy changes.
  Short desktop events use one unclipped line with full accessible/hover details;
  phone cards retain secondary details. Shared edit/detail and cache invalidation
  paths are unchanged. Refreshed local collected assets and asset cache versions.
- Verification: `calendar-occupancy-final-20261206`: 220 passed, 1 migration test
  deselected, 94.93s; source unchanged during run, fingerprint
  `79e7fc560b5229592a60aa21a064a4c300c7c36cba88bd912d32f3e5071545af`.
  `calendar-occupancy-browser-unit-20261206`: 51 shared calendar/editor JavaScript
  checks passed. Includes query scaling, isolation, roster capacity/cancellation,
  claims/payment review, cache refresh and legacy/Plushie compatibility.
- Manual Chrome: desktop 1837x996 CSS pixels; phone emulation 390x844 (also
  checked 487x1055). Verified all formats, open trials, held checkout, 1/4 group
  bar, highlight checkbox, keyboard editor activation/close, Day/Week/Month and
  original List table. No document horizontal overflow at 390px. Not physical
  device/touch hardware verification. Fresh manual Plushie desktop/phone/tablet
  remains pending: local `/bookings/plushumi-demo/` returns profile-not-found;
  its automated compatibility checks passed. Did not alter/reseed it.
- Rollout requires separate approval and exact-revision CI; no migration is
  needed for this presentation change. Roll back only these presentation/metadata
  changes and rebuild static assets, leaving unrelated pending work intact.

### December 6: Session-Only Trials and Retired Trial Settings

- Local SBMC review on port 8002 only. The existing `open_trial_booking`
  capability now derives public choices from open Trial occurrences and their
  actual program, instructor, room, location and duration. It does not read old
  offer publication, room mapping, notice or booking-window settings. Existing
  scheduling, conflict, signed-quote, claim, checkout and confirmation services
  remain shared. The new adapter is a read-only projection, not an editable catalog.
- Stripe sandbox checkout remains required. `SchedulingProfile.trial_fee_cents`
  defaults to 3000; no new settings screen. Removed the redundant review seed fee.
  Orders and claim snapshots preserve the agreed amount when defaults change.
  Matching instructor/program/location/duration choices combine times from
  different series/rooms; each signed quote and claim targets its actual session.
  Room-specific conflict snapshots remain separate and are reused within a request.
- Old offer editor writes are rejected for this workflow; provisioning no longer
  creates offers. Instructor/room impact checks ignore obsolete offer mappings in
  this mode. Other schools' legacy booking/family workflows retain their services
  and models, including historical offer consistency checks on enrollment links.
- Applied additive migration 0078 locally: nullable booking offer reference and
  profile fee. New bookings have no legacy offer dependency. Ran
  `retire_trial_offers --school south-bay-music-review` dry-run then `--apply`:
  removed four unreferenced rows (6, 8, 9, 10); retained four historical rows linked
  to five previous bookings. Backup: `/private/tmp/sbmc-retired-trial-offers-20261206.json`.
  Verified all 10 bookings, 150 orders, 139 ledger entries and three other-school
  offer records were byte-for-value unchanged by cleanup. No historical deletion.
- Verification: `session-catalog-verified-20261206` passed 539 targeted checks,
  including legacy, enrollment, room/instructor and Plushie checkout compatibility.
  After the final instructor grouping and seed-fee cleanup,
  `session-catalog-grouping-20261206` passed 227 affected checks, including four
  desktop/phone browser journeys, cross-room selection/conflicts, retries,
  competing customers, expiry/late payment and captured confirmation delivery.
  `session-catalog-migration-20261206` passed the historical payment/student
  preservation migration test. Runs have durable logs/status under `test-results/`,
  unchanged source fingerprints; last two use
  `735f87589ec3a5d22199f4007fdde66b8bfbd6bd19ca70be470914622c788f52`.
  No migration drift; whitespace check passed. Full regression was not started.
- Manual: in-app Chromium desktop 1280x720 and responsive 390x844, plus existing
  Chrome admin session. Verified Benton next-open summary points to Dec 10 10:23
  in Studio 1; customer choice appears once and offers both that time and 11:00
  in Studio 4 at $30. Selected both times on phone without claiming either.
  One synthetic inquiry `session-settings-check@example.invalid` remains locally.
  No payment was submitted in this pass; browser E2E controls Stripe transport and
  captures email rather than proving inbox delivery. Physical phones and fresh
  manual Plushie verification were not performed. Viewport overrides restored.
- Future demo deployment requires separate approval, backup, migration 0078, then
  cleanup dry-run review and explicit apply for that demo only. Confirm available
  sessions, $30 sandbox checkout and original calendar occurrence after payment.
  Production remains pinned; no push or deployment performed.
- Rollback: stop new bookings using `lesson_self_booking: false` (preserving the
  configured MakeMusic fallback), retain current code/schema for existing payments
  and receipts. Do not merely disable `open_trial_booking`: that would reactivate
  retained legacy offers. Do not reverse 0078 with null-offer bookings, or 0077
  with multiple claims per series. Restore retired configuration from backup only
  under an approved legacy-workflow recovery; never delete payment history.

### December 6: Integrated School Account Menu Consistency

- The school header already reused the shared account-menu component, but booking
  context leaked Workspaces/Enrollment admin links into integrated Schedule pages.
  Scope that header's menu to its school, including the school password destination.
  Standalone booking and instructor portals retain their existing menu behavior.
  No customer branches, permission changes, migrations or scheduling changes.
- 299 targeted tests passed in `test-results/account-menu-consistency-20261206/`;
  includes dashboard/schedule/instructor menu parity with themes enabled/disabled,
  portal permissions, integrated demo and standalone Plushie booking compatibility.
  Exit 0, source fingerprint unchanged. Chrome desktop and 390x844 responsive
  checks verified matching menu items and reachable phone navigation/sign-out.
  No actual password/theme/logout changes; physical-device testing not performed.
- Updated existing readiness notes to distinguish resolved local issues from
  pending hosted checks. No new documentation files, full regression, push or
  deployment. Rollback: restore the account-menu context in the shared school
  header only. Hosted promotion still requires approval; production remains pinned.

### December 6: Regression Repairs and Complete Trial Journey

- Checked the December 5 run: 20m45s, not a clean pass. Application workers
  took about 1222s and 566s; count-based partitioning left an uneven workload.
  Repeated YAML parsing amplified review-fixture cost. Use the equivalent safe
  C YAML parser when available, with SafeLoader fallback, no mutable config cache,
  all-school parser parity/security/freshness tests. Two slow seed tests now took
  10.99s/9.60s versus approximately 94s/61s in the full run; differing run conditions
  mean this is not proof of a 12-minute full-suite runtime.
- Repaired stale navigation/terminology expectations, isolated two rollback tests
  into the migration partition, and corrected historical-model fixture state.
  Only the fixed disposable migration-worker DB is rebuilt on regression startup
  to avoid PostgreSQL's accumulated dropped-column limit. No application migration
  or production database change was introduced in this repair.
- Shared room/program widget replacement now preserves field choices; configurable
  instructor terminology is loaded once per field. No customer-specific branches,
  competing booking implementation, new catalog, or altered payment policy.
- Four real-browser journeys use the existing editor, intake, claim, checkout,
  reconciliation and notification services: desktop webhook settlement, phone
  return reconciliation, competing families, and expired checkout followed by a
  late payment. Cover retry/deduplication, one calendar occurrence, one confirmation,
  changed-instrument form preservation and retained student after Cancel change.
  Stripe responses and SMTP transport are controlled in automation; neither is a
  real external delivery assertion. Added boundary/authorization/conflict tests.
- Verification: `targeted-final-20261206` 590 passed, 2 migration tests deselected;
  `migration-repairs-20261206` 37 passed, one fixture failure subsequently repaired;
  `targeted-followup-20261206` 7 passed including that migration and four journeys;
  `journey-final-ui-20261206` final four journeys passed after stylesheet versioning.
  All evidence is under `test-results/`, with exit status/revision/fingerprints;
  source unchanged within each run. Six previously failing module floors now
  range from 94.63% to 100% combined statement/branch coverage; gate passes.
- Manual Chrome: real Stripe sandbox checkout from staff-created open Cello trial
  to family confirmation and the same booked calendar occurrence (122), Dec 19,
  12:30 PM local. Second family cannot select that occupied slot; instrument-change
  preserves details. Synthetic payment evidence retained. Local confirmation is
  queued, not externally mailed. Desktop and 390x844 responsive confirmation/editor
  checks included Change/Cancel; fixed long-email action wrapping in shared CSS.
  Physical phone/tablet and hosted inbox delivery remain unverified.
- Local port 8002 restarted with the existing DB and Stripe test configuration;
  scheduling remains on. No push, deploy, or new full regression. Full-suite green
  status remains pending. Before release, rerun the exact candidate and verify hosted
  Stripe/email delivery; production stays pinned. Roll back only this repair's
  parser/widget/terminology/style changes and runner/test changes if needed, not
  unrelated local work or retained payment evidence. No data rollback required.

### December 5: Full Regression After SBMC and Navigation Changes

- Owner requested a detached full regression of the current working tree, including
  local uncommitted changes. No other test runner was active at launch.
- Run evidence: `test-results/regression-sbmc-navigation-20261205/`; runner records
  revision, source fingerprint, partition logs, coverage and final exit status.
- Checked December 6: failed (four application assertions; migration failures/errors;
  six module coverage floors; downstream inventory gate). Browser and JavaScript
  partitions passed. See December 6 repairs above; the original run is not green.
  Existing fixed local partitions and bounded idle-sleep prevention were used.
- No push/deployment; local SBMC scheduling remains enabled.

### December 5: Consistent Back Navigation

- Audited template and JavaScript back controls across scheduling, school admin,
  public booking, operations and demo screens. Added missing left arrows and
  removed school-layout conditions that hid existing arrows. Kept destinations,
  labels, Cancel actions, permissions and all business logic unchanged.
- Reused existing text-arrow and Lucide presentation; text arrows also work on
  public/error shells without icon initialization. New decorative arrows are
  hidden from screen readers. No new configuration or navigation implementation.
- Added a template audit guard, both-layout rendering checks and configurable
  instructor terminology/destination checks. 140 targeted checks passed, including
  instructor deletion safeguards, staff/public navigation, family access and credits.
  Logs/fingerprint: `test-results/back-navigation-20261205/`. After a whitespace-only
  template tidy, final navigation/prototype checks passed 27/27, exit 0, recorded
  separately in `test-results/back-navigation-final-20261205/`. Tested source stayed
  unchanged during both runs; only this results note was updated afterward.
- Manual Chrome: SBMC instructor deletion back link visible at desktop and 390x844,
  keyboard Enter/click returns to the same selected instructor; deletion remains
  blocked by its scheduled session. No record deleted. Plushie storyboard back link
  checked on desktop, 390x844, 767x1024 and 1024x767 CSS pixels, including return
  navigation. Viewport sizes reflect existing browser zoom; overrides reset.
  These are representative responsive checks, not physical-device testing or an
  exhaustive manual pass through every school/page. Full Plushie operational
  tablet workflows remain unverified locally; navigation tests cover shared shells.
- Local only: no push/deployment or full regression. No migration; rollback is
  limited to these template arrow additions. Existing scheduling state stays on.

### December 5: SBMC Scheduling On/Off Verification

- Disabled only the existing local SBMC review SchedulingProfile.enabled flag;
  left bookings/configuration intact and scheduling off for owner inspection.
- Fixed the review's empty MakeMusic redirect mappings, reusing existing booking
  URL overrides. When scheduling is off, standalone/embedded trial forms use the
  configured external handoff; when on, internal booking takes precedence. Schools
  without an external destination retain their inquiry-only confirmation.
- Fixed fresh review provisioning: explicitly opt into the unified catalog before
  seeding scheduling, require exact program-code mappings, reject ambiguous existing
  services, and keep trial duration on the offer rather than duplicate Piano etc.
  Explicit trial examples use the existing session editor and open-slot inventory.
  Existing local records were not reseeded or changed.
- Five local OFF/ON/OFF/ON/OFF cycles checked all four instruments, embedded and
  standalone forms, navigation and calendar access. Booking/series/occurrence/offer
  records remained unchanged; temporary inquiry checks rolled back, no emails sent.
- Chrome desktop and 390x844 responsive checks covered Forms, public trial form,
  mobile menu, calendar access, keyboard navigation and document overflow in both
  states. Physical devices remain untested; phone screenshot capture was scaled,
  so responsive interaction checks are not complete visual/device signoff.
- Ignored sample data differences as requested (capacities, email/AI flags,
  templates/tags). Team Access, public-form visibility controls and email layout
  are existing shared UI changes, not scheduling leakage; not reverted. Production
  already has Sessions/Cohorts, application fee controls and a Broadcast Sent tab.
- Initial audit: 30 passed, 3 setup errors. Follow-up targeted run: 165 passed,
  1 obsolete test lookup failed; corrected to inspect booked occurrences directly.
  Logs/status: `test-results/sbmc-toggle-fix-second-20261205/`. Follow-up setup/
  other-school run: 40 passed, 1 failed because the first test correction also
  used an incorrect relationship (`sbmc-toggle-fix-final-20261205`). Corrected
  against the model's `self_bookings` relation; final focused rerun passed all
  3 checks (history preservation, repeated toggles/overrides, inquiry-only default).
  Final log/status: `test-results/sbmc-toggle-correction-check-20261205/`, exit 0,
  unchanged fingerprint `80f3f20d0b6b34be272ea560702074b0c2bfaad8c970adb4650496b97c829a35`.
  Only this results note changed after that run. No unresolved test failures from
  these targeted runs; no full regression or claim of whole-application coverage.
- Consolidated the standalone scheduling-off audit into this entry. No claim of
  complete parity: email delivery, all roles/destructive actions and hosted demo
  remain outside this local check. Production comparison was read-only.
- No push/deploy/full regression. Production and hosted demo unchanged. Restore
  the local enabled flag only when requested; do not reseed to re-enable it.

### December 5: Restore Original Schedule List Presentation

- Corrected the unrequested vendor List-view replacement. Restored original agenda
  table, columns, status badges and Details routes. Extracted its unchanged row
  markup into one autoescaped template used by both fallback and event payloads;
  no independent row renderer or duplicated scheduling rules.
- Retained containing-window reuse, short-lived cache and save invalidation.
  List/Calendar still switches in place. Restored 50-row pagination with page state
  retained across switches and in return URLs. No orange vendor-list cards.
- 59 targeted Python tests passed (shared calendar, query counts, scope/permissions,
  original row-template equality and escaping). JS tests cover cache reuse and
  table/pagination behavior. Final run records: `sbmc-original-table-final-20261205`
  and `sbmc-original-table-js-final-20261205` under `test-results/`.
- Manual Chrome desktop: table screenshot, Next/Previous, page retained through
  Calendar/List, Details navigation and Back. 390px responsive layout: original
  table scrolling remains contained; physical-phone visual/touch signoff pending.
  Plushie manual preview limitation remains as recorded below; default calendar
  behavior is covered by targeted tests. No push, deployment or full regression.
- No migration/data changes. Roll back this presentation correction separately
  from cache logic only if explicitly approved; it supersedes the vendor-list
  presentation described in the preceding entry.

### December 5: Shared Schedule View Data Reuse

- School Calendar/List now switches the existing calendar component in place.
  Reuses containing initial data and a 30-second page-local event window;
  coalesces identical pending requests, invalidates after save/retry, and fetches
  uncovered/expired windows. No persistent or cross-school client cache.
- Retained server list fallback (`static=1`) and unbounded upcoming-list scope.
  List details include session times and wrap on phones. Booking dashboard/
  Plushie navigation is not opted into List switching; defaults preserved.
- Targeted final runs: `test-results/sbmc-calendar-reuse-release-check-20261205/`
  (Python) and `test-results/sbmc-calendar-reuse-js-release-check-20261205/` (JS).
  Earlier focused runs passed 58 Python / 40 JS tests; an initial new fallback test
  failed because it concatenated the route twice, corrected before passing reruns.
- Manual Chrome desktop: switching, keyboard, date navigation, program filtering,
  direct List reload and session editor open/close. Phone 390 CSS px: switching,
  356px-wide wrapping rows, 100px row heights, no document overflow. Screenshot
  capture scaling limits phone visual signoff; physical devices remain untested.
  Plushie manual/tablet check pending: no scheduling profile on its local preview.
- See `docs/calendar-view-data-reuse.md` for behavior, scope and rollback. No DB
  migration, policy/data changes, full regression, push or deployment. Port 8002
  restarted with Stripe test mode retained. Hosted/production unchanged.

### December 5: Month Events Hidden After List/Calendar Switching

- Reproduced 61 loaded events with all month labels hidden behind overflow links:
  compact school labels used three lines and did not fit the bounded month cells.
  Use a single time/name line in compact Month view, retaining existing colors,
  accessible event details and day drilldown. Shared workshop rendering unchanged.
- Calendar/List range preservation was working and was not changed. Manually
  verified Month and Week round trips and overflow navigation to the correct day
  in local Chrome. Desktop 1470px: 48 of 61 month labels visible, remaining events
  reachable via overflow. Responsive 390px: same visible event count and no page
  width overflow; screenshot capture was unusually scaled, so physical-phone
  appearance/touch verification remains pending.
- Targeted calendar JS suite: 35 passed, including compact month regression.
  Durable run: `test-results/sbmc-calendar-month-overflow-20261205/`.
- No records, policies, migrations, push, deployment or full regression. Local
  review only. Rollback the month-label condition in `static/scheduling/calendar.js`;
  no data rollback needed. Hosted demo/production remain unchanged.

### December 5: Calendar View-Control Placement

- Removed compact calendar's three-dot List menu and its unused styles. Reused
  existing Calendar/List header navigation instead. Restored shared segment
  padding and removed the compact New-session auto-spacing so Day/Week/Month
  stays adjacent to New session at the right of the desktop toolbar.
- Local SBMC presentation only; no scheduling/payment/data changes or new controls.
  Plushie default markup and styles retained. No migration; rollback these
  presentation changes only. No push, deploy or full regression.
- 49 targeted shared/school-calendar tests passed with unchanged fingerprint in
  `test-results/sbmc-calendar-view-controls-20261205/`. Manual Chrome desktop
  1470px and phone 390px: screenshot checks, Calendar -> List -> Calendar with
  date/filter context preserved; no physical device check. Existing server
  restarted with Stripe test mode retained.

### December 5: Shared Calendar Header Alignment and Scheduling Health Checks

- SBMC local compact presentation now inherits shared framed toolbar/context band
  and blue active view styling instead of overriding them. Day/Week/Month markup is
  shared by both variants. Retained program/instructor/room/format filters, List
  access and session actions; did not add workshop/payment summaries or dashboard
  controls. Compact Calendar title is scoped; other school headings unchanged.
- Same `calendar_surface.html`, `calendar_scripts.html`, `calendar.js` and vendor
  calendar are reused. Domain event adapters and opt-in school presentation still
  differ; this is not accurately described as configuration alone. Removed styling
  overrides rather than creating another header component.
- 234 targeted Python tests passed across calendar actions, editors, recurrence,
  availability, room limits, concurrency, open trials, checkout and panel removal
  (`test-results/sbmc-calendar-header-health-20261205/`). 42 JS tests passed.
  Final title-scope refinement: 49 calendar tests passed, unchanged fingerprint
  `ced85b476a600ae1580026539a41f422ace013c5c3545be6a978f075b6d9d142`
  (`test-results/sbmc-calendar-header-scope-20261205/`). No full regression.
- Manual Chrome desktop 1633x885 and phone emulation 433x938: header/filters,
  session menu, Trial editor open/close. No physical-phone verification. Plushie's
  reference screenshot/source and automated shared-surface tests were checked;
  fresh Plushie desktop/tablet UI verification remains pending because its local
  preview route has no SchedulingProfile. No profile created as a workaround.
- Existing 8002 preview restarted with Stripe test flag retained. No settings,
  booking data, payment policies, push or deployment changes. Rollback presentation
  files only; no migration needed. Hosted/production remain unchanged.

### December 5: Remove Trial Settings from Open-Session Calendar

- Local SBMC review: omit the Trial settings panel and its offer-list query when
  the existing `open_trial_booking` workflow is enabled. No new customer-specific
  flag or name check. Legacy school settings screens remain unchanged.
- Reviewed schedule rendering, offer editor/permissions, public offer filtering,
  occurrence availability and checkout callers. Offers still control publication,
  eligibility and price; retained all records, direct permission-protected editor
  routes, payment evidence and booking behavior. This removes the calendar panel,
  not the underlying policy model or its remaining dependency.
- Legacy setup and offer-save/back links now return to the plain calendar for
  open-session schools instead of a removed anchor. No migration or data writes.
- Targeted: 61 passed in `test-results/sbmc-remove-trial-panel-20261205-verified/`,
  unchanged source fingerprint `ea8a1dd36601489e29faaeafc2a7c26aa5032e86d61db8e088bf0d624d5292f1`.
  Initial runs hit local DB access restrictions and malformed test configuration;
  corrected fixture placement without weakening configuration validation.
- Manual Chrome desktop 1633x885 and responsive phone 433x938 CSS pixels:
  panel absent, navigation/filters intact, Day selection works. Physical phone not
  tested. Restarted existing port 8002 retaining `--stripe-test`.
- No push, deployment or full regression. Rollback only this panel/context and
  return-link change; do not disable open booking or delete offer/payment records.

### December 5: Local Calendar Density and Stripe Preview Repair

- SBMC compact calendar now uses shared bounded height and slot-density rules,
  normal admin content width and smaller headings/event text. Short events use a
  single line instead of clipping vertically. Plushie default options unchanged.
- Local preview had been restarted without `--stripe-test`; the existing test key
  was present but deliberately not loaded. Restored that mode and explicitly linked
  SBMC's local test PaymentAccount to the existing platform sandbox and cards-only
  payment-method configuration. No Stripe configuration or hosted data changed.
- Browser verified fresh local intake -> Cello open occurrence -> $30 payment page
  -> Stripe sandbox card checkout. No payment submitted. The temporary hold follows
  normal expiry; local webhook forwarding and real email delivery remain unverified.
- Targeted Python run: 92 passed, unchanged fingerprint, recorded under
  `test-results/sbmc-calendar-local-stripe-20261205/`. After the final short-event
  rendering adjustment, all 34 JavaScript calendar tests passed.
- Manual Chrome desktop checked at 1633x885. Phone override did not apply to the
  calendar tab, so mobile recheck is pending, not claimed passed. Old Plushie preview
  URL returned 404; this turn's Plushie visual comparison remains pending.
- No push, deploy or full regression. Rollback: revert this density presentation
  change; stop the local preview and restart without `--stripe-test` to disable local
  checkout. Do not delete payment attempts or booking history.

### December 4: Open Trial Booking Integration and Instructor Completion

- Local SBMC port 8002 only. Opt-in `open_trial_booking` connects the existing
  calendar's open Trial occurrences to customer booking, preserving published
  offer audience/duration/payment gates. Other-school defaults remain unchanged.
- Migration 0077 preserves legacy bookings and adds per-occurrence claims for
  independent customers in a recurring Trial series. No duplicate calendar event.
  Holds/review remain visible; settlement, retries, expiry, late payment,
  rescheduling, cancellation, enrollment links and optional credits retain history.
- Instructor wording now covers remaining validation, old forms, selector
  placeholders and confirmation details through shared terminology configuration.
  Internal identifiers and historical saved text are not renamed.
- Final targeted run: 478 passed in
  `test-results/sbmc-open-trial-compatibility-20261204/`, unchanged fingerprint
  `31de32932fab05352a35eefa3a794639c0bee939b7e3919552ac624efa7eba3d`.
  38 JavaScript tests passed. Earlier missing calendar import fixed; original
  eight-query availability budget now passes without relaxing the assertion.
- Local migration preserved existing record counts. Manual Chrome desktop/phone
  check created one open Cello Trial (Dec 12, noon) and a fictional inquiry; the
  public picker offered that same time. Local sandbox credentials are absent,
  so no real checkout/payment was claimed verified. Controlled settlement and
  receipt rendering tests passed. No hosted or physical-device verification.
- Before Emily: fix review setup ordering and verify scheduling-off fallback;
  approve hosted rollout, migrate/seed a few open Trials, check actual sandbox
  payment/email/calendar and access link, then communications smoke checks.
- No push, deployment or full regression. At this checkpoint, the plan for
  deployment/rollback: disable the flag to stop this new path, retain schema/code
  for existing claims; do not reverse 0077 after multiple bookings share a series.
  Production remains pinned. Preserve unrelated audit/Square local changes.

### December 4: SBMC Readiness Audit and Configurable Instructor Labels

- Local only: shared validated scheduling terminology now supports singular and
  plural labels; SBMC review opts into Instructor/Instructors. Legacy defaults
  remain Teacher/Teachers. No model/permission rename, data migration or writes.
- Calendar, instructor management, session editors and public Trial labels updated.
  Older validation messages and confirmation-email detail labels remain pending.
- Audit confirmed open staff Trial occurrences are conflicts in public offer-based
  availability, not bookable inventory. Existing checkout creates a new occurrence;
  the claim model is not wired into this journey. This is a demo blocker, not fixed
  by the label work. Zero explicit open Trial occurrences exist locally.
- Targeted run: 173 passed, one query-budget failure (nine reads versus eight).
  Additional controls/intake run: 116 passed, then three fixture setup errors:
  room management requires shared catalog activation before review seeding.
  MakeMusic fallback verification was blocked by setup, not completed. Both runs
  exited; no full regression started. 42 JavaScript tests passed.
- Desktop Chrome and phone-emulated instructor/calendar/editor labels checked;
  no physical-device or fresh Plushie tablet check. Prior template syntax mistakes
  fixed and all-template compilation coverage added. No push or deployment.
- The local readiness review recorded evidence, outstanding checks,
  exact run fingerprints and rollback. Hosted rollout remains approval-gated;
  production stays pinned. This is not a declaration of demo readiness.

### December 4: Compact Shared Calendar (SBMC Local Review)

- Reused the existing calendar controller, event adapters and session modal.
  Existing validated `navigation.compact_schedule` enables the new presentation;
  only SBMC review currently opts in. No customer branching or new calendar engine.
- Full-width compact toolbar, visible program/teacher/room filters, format toggles,
  Week/Day controls and secondary Month/List menu. Private is orange, Trial dashed
  purple, Group blue. Event metadata includes room and occupancy; short events
  retain time/name and expose complete accessible labels. Existing cancellation
  visibility is unchanged (styling does not make cancelled records newly visible).
- Program and format filters combine client-side on the authorized date-window
  events and persist in URL/form state. Teacher/room filters retain existing server
  validation. Month uses these filters; the legacy List retains its existing
  teacher/room filtering semantics, not the new client-side format/program filter.
- Empty future slots prefill the existing editors through a parsed GET hint;
  authoritative save validation remains unchanged. No session/sample-data writes,
  automatic publication, payments or notification changes during verification.
- Final targeted run: 102 passed in
  `test-results/sbmc-calendar-layout-verified-20261204/`, unchanged fingerprint
  `fb3f9fbfe5fbd8be9cc19ed3391d96680df68260195a0271a6e1598f58212f4d`.
  42 calendar/editor JavaScript tests passed; `git diff --check` clean. Earlier
  JS run caught an unintended URL normalization for legacy callers; fixed before
  passing reruns. Documentation added after final code verification.
- Manual Chrome: desktop 1633px-wide viewport and 390x844 phone override (existing
  zoom gives 433px CSS width). Checked layout, trial/group/private styling, Day,
  Week, Month, secondary List link, program/format filtering, keyboard Space toggle,
  mobile scrolling and future-slot Trial date/time prefill. Restored viewport.
  Other-school defaults covered by automated tests; Plushie tablet/phone visual
  rechecks, physical devices and a crowded-overlap manual fixture remain pending.
- Local server 8002 refreshed. No push, deployment, migration or full regression.
  Rollback this presentation patch or disable compact_schedule to restore the
  prior shared toolbar; no saved-record rollback needed. Hosted activation needs
  separate approval and shared-school/device verification before promotion.

### December 4: Inline Session Validation (SBMC Local Review Only)

- Shared opt-in Trial/Private/Group Add/Edit now uses location-timezone date
  limits, read-only server form validation on blur/change, compact inline errors,
  accessible field associations and a Use today correction action. Typed values
  and selected students remain intact. End date stays beside Repeats.
- Existing no-backdating, future-time and 180-day rules remain authoritative on
  Save. Validation requests do not save records or send notifications. Fixed
  Group roster restoration when a room or capacity error occurs.
- Final targeted backend run: 115 passed, source unchanged, recorded in
  `test-results/sbmc-session-inline-validation-checked-20261204/`; fingerprint
  `5d8e90372d269b597c5650f8e7f7b4570d6fe2d22c0d87fc9659f579f9956e67`.
  Eight editor JavaScript interaction tests also passed. An earlier run had three
  assertion failures due to HTML-escaped apostrophes; assertions were corrected
  before the passing reruns. Documentation was updated after the final run.
- Manual Chrome desktop (1633x823) and phone viewport override (390x844, existing
  browser zoom produced 433x938 CSS viewport): all three Add forms, past dates,
  Use today, past time, invalid duration/capacity, reversed end date, correction,
  scrolling/footer reachability; Private Edit retained its student during errors.
  Keyboard Tab/field focus checked. Other format edits are covered by automated
  tests; physical phones and other-school manual checks were not performed.
- Refreshed existing local port 8002 only. No data migration, push, deployment,
  payment/publication changes or full regression. Roll back these editor changes
  without modifying saved records; retain existing capability gates and policies.

### December 4: Explicit Session Date Errors (Local Review)

- Identified the reported save rejection: November 2026 starts are in the past
  relative to the preview's December 4, 2026 date. Retain the existing no-backdating
  and 180-day rules; the opted-in Group/Trial/Private editor now identifies the
  offending Start/End date separately. Other SeriesForm callers retain their message.
- End date now sits beside Repeats with the same column width for all three formats.
  Shared Trial modal verified visually on Chrome desktop, including equal row
  position/width. Phone checks were not repeated for this narrow layout change.
- 109 targeted Python tests and 6 JavaScript tests passed. Run:
  `test-results/sbmc-session-date-errors-20261204/`; unchanged fingerprint
  `9f61c74544001812f6896198af1b9a5fc730a268a091a761b574d6f0b6a1d0b0`.
  Tests cover past starts, reversed dates and horizon limits across all formats.
  Local port 8002 refreshed. No push, deployment, migration or full regression.

### December 4: Session Repeat Controls and Save Investigation (Local Only)

- Shared opt-in session editor now has one Repeats control: Does not repeat,
  Weekly, Every two weeks. Removed the separate Repeat every input and derive
  its scheduling interval server-side. Existing legacy weekly+interval requests
  remain accepted. End date uses the same two-column width as Starts on.
- Targeted tests: 51 passed, 6 editor JavaScript tests passed. Run details:
  `test-results/sbmc-group-repeat-save-20261204/`, unchanged fingerprint
  `e873b78ecfb2f4c0820e3a5da729593a63635efb0685c069f3ee862167cef650`.
  Added browser-shaped POST coverage for one-off, weekly and biweekly Group saves
  with roster assignments and without the removed interval field.
- Manual Chrome desktop: one-off Group save succeeded (local unpublished class
  `Save verification`, December 12, 13:00, Benton Preciado, Studio 6, no students).
  Repeat options and identical date widths verified. Phone check not repeated.
  Owner's earlier HTTP 400 has not been reproduced; exact error message requested.
  Do not represent the reported save error as fixed until its cause is verified.
- Local preview refreshed. No schema/data migration, push, deployment or full
  regression. Rollback these presentation/form changes; no record rollback needed.

### December 4: Group Session Editor (Local SBMC Only)

- Group Add/Edit now uses the shared Trial/Private calendar modal, program selector,
  native date/time input, numeric minutes, teacher/room availability and recurrence.
  Adds occurrence-specific class name, capacity and staged multi-student roster.
  Student choices use verified program enrollment and show name/email; no inferred
  identity matching or enrollment-status changes. Empty rosters remain valid.
- Existing configuration gates activation (`session_editor`, schedule-only classes,
  unified catalog and native reservations). No customer checks, push, deployment,
  other-school activation, automatic publication, payments or new notifications.
- Reuses Session, Offering, WorkshopRequest, reservation/cancellation services,
  SlotCalendar and session-change impact review. New recurring rosters apply to all
  dates atomically. Edits retain the series link but affect only one occurrence.
  Booked programs remain locked; teachers can change after validation. Protected
  or unlinked historical bookings use View booking and existing cancellation.
- Additive migration `0076_group_student_links` adds Session.class_name and nullable
  RequestParticipant.student. Applied only to the verified local preview database;
  no historical data backfill/deletion. For a separately approved rollout, apply
  migrations before activation and verify tenant data. Rollback: disable the local
  editor capability, retain these columns and all new records; do not reverse the
  migration or discard identity links after use. No hosted rollout is authorized.
- Final targeted run: 165 passed, unchanged source fingerprint
  `5bd00e4f8a413a13ac33f803190c1e14845300e587b3518ebfa544033085efdb`,
  revision `344aa2f5c136b4a9f87cb9e162b1ad09ba593773` plus local edits.
  Log/status: `test-results/sbmc-group-editor-verified-20261204/`.
  Two earlier invocation attempts failed before tests due to import path/local DB
  access; the corrected run above completed. 58 targeted JavaScript tests passed.
  Model dry-run reports no missing migrations; database-history inspection in that
  dry-run was restricted. Local migration application succeeded separately.
- Manual Chrome desktop 1633x823 and phone emulation (433x938 CSS at current zoom):
  checked new/edit modal, first selected program, student name/email selection,
  staged count/removal controls, room capacity explanations, recurrence fields,
  saved legacy roster protection, scrolling and Cancel. Existing class data was
  not saved during manual inspection. Physical-phone touch/keyboard and a new
  other-school manual sweep remain unverified. No full regression was started.


### December 4: Shared Time Controls for Trial/Private (Local SBMC Only)

- Add and edit use the established TimeInput and inherited integer duration field,
  replacing fixed dropdown choices. Trial defaults to 30 minutes, Private to 60;
  existing duration limits (10-180), exact saved times and validation are preserved.
  Finish-time preview updates while typing. The shared minutes suffix leaves room
  for the native number stepper. No availability or booking records were migrated.
- Activation remains behind the existing local `session_editor` configuration.
  Other schools' controls, hosted demo and production were not changed. Rollback:
  disable that local capability to restore the existing legacy entry points; no
  data rollback is required. No push or deployment authorized/performed.
- Dropdown audit: `staff_workshops.py` and `booking_edits.py` select an existing
  Workshop time; `party_forms.py` selects an Available party time (with the public
  calendar enhancement where enabled). These are existing-slot selectors, not time
  entry, and remain unchanged pending owner review. No other free-entry duration
  dropdown found in the scheduling audit. Existing group/recurring time inputs,
  teacher sliders and numeric package duration controls were reused as references.
- Final targeted run: 104 passed, `test-results/sbmc-session-time-controls-final-20261204/`;
  revision `344aa2f5c136b4a9f87cb9e162b1ad09ba593773`, unchanged fingerprint
  `5cdd8c34de52b440c3c7ebea8d43731a35421eec612900c583a0faa5ec90252a`.
  JavaScript tests: 40 passed. Tests cover both formats, create/edit, precise values,
  invalid times/durations, permissions/isolation and existing scheduling behavior.
- Chrome desktop 1633x823 and phone emulation (433x938 CSS at current zoom): checked
  add/edit controls, retained existing values, live finish time (15:17 + 47 minutes
  = 16:04), compact suffix alignment and reachable actions. Existing bookings were
  not saved during inspection. Physical-device keyboards/touch remain unverified.
  No new other-school manual sweep or full regression; scope is the opted-in editor.

### December 4: Trial/Private Form Corrections (Local SBMC Only)

- New forms select the first catalog program; keyboard focus is no longer the only
  indication. Existing selections and validation errors retain their submitted values.
- Availability refresh keeps a currently selected unavailable teacher/room in the
  submission so server validation reports its conflict instead of an omitted required
  field. Other unavailable choices remain disabled. Empty students remain optional.
- Weekly recurrence has one End date control, not Ends plus Repeat through.
- Change student no longer clears the stored selection. Cancel change restores the
  displayed student; a replacement is committed only when another result is chosen.
- Picker includes Enrolled applications for the selected SchoolProgram even without
  a scheduling identity. Selection creates the explicit enrollment link in the same
  locked transaction as the session; failures roll it back. Existing links are reused.
  No name/email matching, bulk identity migration, status changes or production data
  changes. Unlinked applications remain distinct; duplicate annual identities still
  need explicit reconciliation, not automatic merging.
- Final targeted run: 225 passed in
  `test-results/sbmc-session-editor-fixes-final-20261204/`; revision
  `344aa2f5c136b4a9f87cb9e162b1ad09ba593773`, unchanged fingerprint
  `3df4773aa8cbfc3d9d726213f03b77ab3b7371322faabc4cd9b6c8379689e1e8`.
  JavaScript tests: 39 passed. Whitespace check passed. No full regression run.
- Chrome desktop 1633x823 and phone emulation (actual CSS 433x938) verified default
  program, populated program-filtered names/emails, Trial assignment, Private creation,
  weekly End date and Cancel change in both editors. Test sessions cancelled through
  existing review; history and the selected sample enrollment link remain. Physical
  device testing not performed. Shared legacy/calendar/checkout behavior covered by
  targeted tests, not a new other-school manual sweep.
- Existing local `session_editor` flag only; no push/deployment or hosted changes.
  Rollback: disable flag and restart local preview; retain enrollment links/history.
  Public open-Trial checkout integration remains a separate unfinished item.

### December 4: Shared Trial/Private Staff Modal (Local Review)

- Added the actual Calendar create/edit modal, using existing dialog lifecycle,
  SchoolProgram-backed choices, lesson planning, tenant locks, persistence,
  cancellation review and replacement history. Explicit workflow flag
  `scheduling.workflows.session_editor` defaults off; enabled only in the local
  SBMC review configuration. No hosted change, push or deployment.
- Optional students, per-occurrence Trial assignment and series-wide Private
  assignment; weekly/multi-weekday recurrence is all-or-nothing. Available eligible
  teachers/rooms are first; unavailable choices are disabled with reasons.
  Student results show name/email and require enrollment access and verified links.
- Desktop and phone-emulated Chrome checks exercised creation, expanded empty
  enrolled list, recurring preview and existing assigned Private editing. One local
  open Trial was created for the UI check; cleanup uses cancellation, not deletion.
  Browser checks found and corrected program-radio rendering, duplicate field IDs,
  missing initial room choices and compressed weekday labels. Final recheck passed:
  saved a changed time, reopened with room/time retained, then cancelled the test
  occurrence (115 replaced by 116) through the existing review flow. History retained.
  Chrome desktop 1633x823 and phone emulation (actual CSS viewport 433x938 at
  the existing browser zoom) checked; physical phone and tablet checks not performed.
- First focused run: 55 passed. Two broader runs had one failing new test because
  its Calendar fixture/request omitted required configuration/parameters; corrected.
  Final targeted run: 218 passed, `test-results/sbmc-session-editor-round4-20261204/`,
  unchanged source fingerprint
  `a2416269873b305c0e9104ca78e39908d116ab00b5a6d842fb8502865c4eb8a2`.
  Calendar/lesson-field JavaScript tests: 36 passed. No full regression requested.
- Not feature-complete: public open-Trial claim/payment integration is not connected.
  Current public trial flow remains on the existing path. No synthetic enrollment
  links were inferred for local sample students. Do not promote this work as a
  complete customer-booking feature or deploy without separate review.
- Rollback: turn `session_editor` off and restart the local preview. Keep migrations
  0074/0075 and all created rows/history; never reverse nullable assignments while
  open sessions exist. Existing shared-reader support must remain in place.

### December 4: Session Assignment Foundation (Incomplete Feature)

- Owner clarified independent student assignments for each Trial occurrence and
  series-wide assignments for Private lessons, then approved continuation. Added
  nullable series assignment, explicit format, occurrence student, verified
  enrollment links and per-occurrence claim schema. No new editable catalog.
- Additive migrations 0074/0075 applied only to `pontora_bookings_m1a_preview`.
  All 43 existing series retain legacy format and assignments; no claims, explicit
  sessions or enrollment links created. No public/staff workflow activated.
- Added bounded program-filtered student lookup (name/contact email only), using
  verified enrolled relationships; no matching by email/name. Open/assigned trial
  calendar readers and student conflict checks updated without changing legacy rows.
- Final targeted run: 239 passed in
  `test-results/sbmc-session-foundation-readers-20261204/`, revision
  `344aa2f5c136b4a9f87cb9e162b1ad09ba593773`, unchanged fingerprint
  `7b9c6d6d417d0a6b290721c5871568e8dfe42b24bbc8168617ed05fc680c8758`.
  Earlier foundation run: 144 passed. Migration consistency check passed with the
  pre-existing duplicate jazzmin template-library warning. Whitespace check passed.
- Existing Calendar and Rooms manually smoke-checked in local in-app Chromium
  after restart. New modal desktop/mobile verification remains pending because the
  editor, recurring writer, public booking/checkout integration and claim settlement
  are not yet implemented. This is NOT a feature-completion or release approval.
- This was a local session editor proposal. No push, deployment or full
  regression. Rollback must retain schema if any new assignments/claims are created;
  currently no new workflow is enabled and existing data remains on legacy paths.

### December 4: Trial/Private Editor Inspection

- Owner subsequently approved optional students, explicit formats and public
  booking from open Trial sessions. Further inspection found the existing
  one-booking-per-series and one-occurrence checkout assumptions. Requested
  approval for occurrence-level claims and a verified enrollment/student link
  before additional schema changes. Details are recorded in the plan below.
  Implementation and verification remain pending; no application/data changes.

- Requested shared Add/Edit modal and open sessions inspected. Current lesson
  persistence requires a student; trial format depends on a source booking, and
  enrollment-to-scheduling identity is not universal. This requires model/service
  extensions, not presentation changes alone.
- Proposed staged extension, migration concerns and verification checklist recorded
  in the local session editor plan. Awaiting owner approval under the command's
  explicit requirement to explain meaningful model changes before implementing.
- No application edits, schema/data changes, tests, push or deployment in this step.

### December 4: Room Timeline and Calendar Labels (Local SBMC)

- Removed Rooms' per-day View day buttons and their reserved grid space. Retained
  View on schedule and existing session links. No booking or availability changes.
- Set the existing calendar label override `recurring: Private lesson` only in
  the local SBMC review configuration. Recurrence functionality and other school
  labels are unchanged. No migration or data writes required.
- Targeted run: 65 passed, `test-results/sbmc-room-calendar-labels-20261204/`,
  revision `344aa2f5c136b4a9f87cb9e162b1ad09ba593773`, unchanged fingerprint
  `360fdc0f0735f9f3270afe8018d336a8fb42514067fc6ae03588919303fdd7ba`.
- In-app Chromium: checked Rooms at 1440x1000 and 390x844, and opened Calendar's
  New menu to verify Private lesson. Physical-device checks remain pending.
  Existing port 8002 preview refreshed. No push, deployment or full regression.

### December 4: Rooms Management (Local SBMC Review Only)

- Implemented Rooms under the existing Schedule tabs, with searchable/filterable
  room roster, equipment/program/capacity details, actual weekly usage and room
  openings, session links and room-filtered calendar navigation. Add/Edit are
  dedicated compact pages reusing teacher controls and the existing room writer.
- Configuration: `scheduling.rooms.enabled`, opens 08:00/closes 22:00, only in the
  local SBMC review YAML. Capacity remains students/participants, as confirmed by
  the owner. No customer branches, hardcoded room catalog or equipment sample data.
- Additive scheduling migration 0073 applied to the existing local preview DB only.
  Existing program links remain empty/unrestricted, existing bookings/history and
  payment records unchanged. Program and capacity checks apply to new scheduling;
  deletion requires a clear impact review and retires instead of deleting history.
- Reuse review: existing Room/Location, SchoolProgram, RoomForm/save_setup,
  setup audit and revision tokens, staff location permissions, teacher dashboard
  styles, capacity_lessons/active_claims and shared calendar/conflict services.
  Room-only presentation adapter is necessary for room occupancy (not teacher
  availability); no second scheduling or editable program catalog was introduced.
- Initial targeted run found an audit serialization issue with the new program
  relation; fixed by serializing related IDs in the existing setup snapshot.
  Cross-flow run passed 315 tests before final navigation/filter refinements:
  `test-results/sbmc-rooms-cross-flow-20261204/`, revision
  `344aa2f5c136b4a9f87cb9e162b1ad09ba593773`, unchanged fingerprint
  `fccd6776a68cd30f9b0ed7606ab2aa80e755db7d7e072d8f5a35911c6eb9ceb2`.
  Final run passed 316 tests in `test-results/sbmc-rooms-verified-20261204/`
  on the same revision, unchanged source fingerprint
  `50ddcfffd5367d7e1811682fd8cd567899765369bd6908df13e402c4331e9550`.
  The preceding final run exposed a query-count test reading Django's cleared
  query log after another request; fixed by capturing the count immediately.
  Four `lesson_fields.test.cjs` browser-control tests also passed. Migration
  consistency check reported no missing migrations; diff whitespace check passed.
- Manual local in-app Chromium: 1440x1000 desktop and 390x844 phone emulation;
  Add required-field errors, create, edit capacity/programs, selected room details,
  clear removal review/Cancel and calendar room-filter navigation verified.
  No horizontal document overflow. Final Add/Edit active Schedule/Rooms tabs,
  program filter counts, room/day calendar links and populated weekly timelines
  verified. Studio 5 removal correctly blocked with nine impacts; no existing
  room removed. Temporary verification room 35 and its program links cleaned up
  after checking it had no schedule impacts; the original six rooms are intact.
  Physical-phone verification remains pending. Other schools' existing paths
  were covered by targeted tests, not a new manual cross-school browser sweep.
- No full regression, push, hosted deployment or production changes. Rollout and
  rollback caveats are in `docs/unified-school-programs.md` under Local Room
  Management. Do not drop the new schema or automatically enable another school.

### December 4: Standard Schedule Tab Styling

- Replaced the bespoke breadcrumb/icon/pill navigation with existing settings-tabs
  and settings-tab classes: the same typography, spacing and blue underline used
  by Settings. Removed the custom competing tab styles. Rooms remains disabled;
  routes, active states, permissions and opt-in scope are unchanged.
- Seven targeted navigation tests passed in
  `test-results/sbmc-standard-schedule-tabs-20261204/`; unchanged fingerprint
  `2e1d6a2a1d5d7b3f6f9df2bb435d57478d90e8c4d1d1aae496d999c387b318aa`
  on revision `344aa2f5c136b4a9f87cb9e162b1ad09ba593773`.
  Manually checked in-app Chromium desktop 1440x1000 and phone 390x844,
  Calendar/Teachers links and selected underline, 44px phone targets and no page
  overflow. Physical-device checks remain pending. No push/deploy or data changes.

### December 4: Schedule Section Navigation (Local SBMC Review)

- Added one shared Calendar / Teachers / disabled Rooms navigation partial for
  Schedule, Teachers and teacher Add/Edit/Delete review. Active states use
  aria-current; Rooms has aria-disabled and no link, route, count or behavior.
  Removed the redundant Teachers & availability button only when enabled.
  Existing Calendar/List controls, permissions, forms and calendar remain intact.
- New validated YAML presentation flag `scheduling.navigation.schedule_sections`
  defaults false; enabled only in the local SBMC review configuration. No customer
  name checks or database writes. No other school configuration changed.
- Targeted tests: 49 passed in `test-results/sbmc-schedule-navigation-20261204/`,
  revision `344aa2f5c136b4a9f87cb9e162b1ad09ba593773`, unchanged fingerprint
  `d27837146a6f6c7e07a0b6bbe5fce1b82a9ae46074c24a2ce51923587e584a7a`.
  Covered opt-in/default behavior, flag validation, active states and viewer
  permissions, with existing teacher-dashboard/calendar checks.
- Manual in-app Chromium checks at 1440x1000 and phone emulation 390x844:
  Calendar -> Teachers -> Edit/Add -> Calendar, keyboard Enter navigation,
  disabled Rooms and 44px phone link targets; no horizontal page overflow.
  Physical-device testing remains pending. No test data was created or changed.
- No full regression, push or deployment. Rollback: set/remove schedule_sections
  in the local review YAML. Hosted activation needs separate approval; production
  and Plushie retain existing navigation.

### December 4: Compact Schedule (Local SBMC Review)

- Added validated operator configuration `scheduling.navigation.compact_schedule`
  (default false); enabled only in the local SBMC review YAML. No customer-name
  branching, database changes, booking changes or separate calendar implementation.
- Reused the shared calendar, editor and filters. Scoped desktop CSS reduces
  spacing, typography and controls (40px), while the opt-in calendar uses 612px
  height and 22px half-hour rows rather than 680px/24px. Touch rows remain 48px;
  mobile controls retain existing 44px targets. No browser zoom or CSS scaling.
  Updated the calendar asset version to prevent cached scripts retaining old height.
- Final targeted Python run: 69 passed, `test-results/sbmc-compact-calendar-assets-20261204/`,
  revision `344aa2f5c136b4a9f87cb9e162b1ad09ba593773`, unchanged source fingerprint
  `e9d225c531e454740048b4e6a072ccece0b62272e3e5610e546244f275ae90d3`.
  Shared calendar/editor JavaScript: 40 passed, including default and touch sizing.
  Initial test-placement and view-switch height failures were fixed before these passes.
- Manual in-app Chromium: desktop 1440x1000 and phone emulation 390x844;
  day/week/month navigation, menu, filters, group-class editor and Cancel checked.
  Confirmed 612px loaded calendar, 44px phone New button, no page-wide overflow.
  Physical mobile checks remain pending; no tablet-specific styles changed.
- No full regression, push or deployment. Plushie and other schools retain default
  density. Rollback: remove/set false the review YAML flag; no data rollback needed.
  Any hosted activation requires separate approval.

### December 4: Teacher Removal Review (Local SBMC Only)

- Added the trash action beside Edit in the unified-catalog Teachers dashboard.
  Review highlights future/in-progress student lessons, held/review trials,
  unresolved checkout attempts, assigned group classes (including empty/draft)
  and hosted visits. Existing correction screens are linked. All dates are
  checked, with at most 100 rows of each type displayed per review.
- Delete is blocked until the schedule-impact check is clear. Final submission
  rechecks permissions and conflicts under the existing profile lock and validates
  a signed review revision. It marks the teacher inactive and unpublishes their
  offers atomically with an audit entry; it never deletes historical lessons,
  students, availability, payments or a separate staff login.
- Reuses existing capacity queries, active reservation claims, setup permissions,
  revision tokens, audit service and inactive-teacher eligibility rules. Only the
  already-enabled local unified-catalog school gets this screen/action. No schema
  migration, new environment flag, deployment, emails or existing demo record
  removal. Other schools' existing screens/defaults remain unchanged.
- Targeted verification: 82 tests passed in
  `test-results/sbmc-teacher-removal-complete-20261204/`, revision
  `344aa2f5c136b4a9f87cb9e162b1ad09ba593773`, source fingerprint
  `57c986e4742a9a9d366f5955117ab19caa2500a1c622139e0decd92e931fae08`.
  Earlier fixture failures are retained in the two preceding run directories;
  final source stayed unchanged during the passing run. No full regression run.
- Manual in-app Chromium checks: 1280x1000 and phone emulation 390x844,
  trash action (46x44 on phone), blocked review, correction link, Check again,
  clear review, checkbox and Cancel. No horizontal overflow. Successful removal
  and rollback are covered by automated tests, not a removal of existing demo
  teachers. Temporary unbooked UI-check teacher was removed after verification.
  Physical mobile-device checks remain pending.
- Local only: no push/deploy. Future deployment needs separate approval and data
  review. Rollback may remove the UI but must retain inactive records and audit
  evidence. Restoration requires explicit operator review of is_active and each
  unpublished offer; never republish automatically or delete history.

### December 4: Teachers Overview (Local SBMC Only)

- Replaced the locally unified-catalog school's teacher landing table with the
  supplied master/detail layout: searchable teacher cards, program filter counts,
  programs/formats, weekday-hour summaries, next trial slot, time off, weekly
  timeline and session links. Add/Edit retain the same dedicated compact page;
  no inline teacher editor or destructive delete action was introduced.
- Reuse audit: reads existing weekly_overview windows/closures, school agenda
  sources and detail URLs; delegates time-off writes to existing forms and
  conflict validation. Slot eligibility uses offers, day_slots and SlotCalendar.
  day_slots accepts an optional already-built snapshot to avoid repeated reads
  for each day; existing callers/default behavior are unchanged.
- Intentional distinctions from the mock: sidebar totals are working hours for
  the displayed week, not guaranteed bookable hours; next slot is explicitly a
  published public trial within the next seven days, accounting for notice,
  duration, horizon, teacher eligibility, room and existing booking conflicts.
  Weekly totals merge overlaps and honor effective dates/closures. No unsupported
  utilization percentage or generic per-day booking shortcut was fabricated.
  Session totals use the shared agenda and hide totals if its 500-row bound is
  exceeded. The full schedule remains the route to additional sessions.
- Activation reuses the existing explicit unified_program_catalog opt-in, enabled
  only on the local SBMC review. No config/data/migration changes in this step;
  Enrollment Request Demo, Plushie, hosted demo and production remain unchanged.
- Final targeted run: 94 passed in
  `test-results/sbmc-teacher-overview-complete-20261204/`, with unchanged source
  fingerprint. Covers search/filter counts, school isolation, permissions,
  closures/effective hours, constant reads as teacher count grows, trial/group
  distinction, room conflicts, snapshot equivalence and existing Add/Edit and
  booking tests (including retries/concurrency). Earlier added group fixture
  lacked its required lesson service; corrected before the final passing run.
- Manual in-app browser: desktop 1600x1050 and 1280x1000; phone emulation 390x844.
  Checked program filtering, teacher search, matching counts, no page overflow,
  dedicated Edit, existing time-off/Cancel, calendar teacher/date navigation and
  session detail links. No physical iOS/Android or screen-reader test claimed.
- Review `/bookings/south-bay-music-review/lessons/setup/` on localhost:8002.
  No regression, push or deployment. Hosted rollout requires separate approval.
  Rollback removes the dashboard routing/template/static adapter and optional
  slot-snapshot caller; retain all existing program/teacher/availability records.

### December 4: Teacher Daytime Slider Follow-up (Local SBMC Only)

- Add/Edit Teacher sliders now span 8 am-10 pm. Exact time entry still preserves
  hours outside those bounds; dragging never rewrites the untouched endpoint or
  crosses it. Removed the bottom location/timezone text, retaining the hidden or
  selectable location field and all timezone calculations.
- Browser-computed font family matches Teachers & Availability (system sans-serif).
  Aligned the heading to its 20px size; retained compact 14px desktop fields and
  16px phone inputs. No shared theme or school configuration changes.
- Seven slider tests passed (`sbmc-teacher-daytime-js-20261204`); 24 Python tests
  passed (`sbmc-teacher-daytime-python-final-20261204`) after updating the old
  full-day slider expectation. Logs/fingerprints are under `test-results/`.
  The subsequent heading-only CSS adjustment does not change tested behavior.
  Desktop 1280x1000 and phone emulation 390x844 verified; no physical-device claim.
- No data changes, migration, push or deployment. Rollback these scoped static
  files/template only; saved hours remain untouched.

### December 4: Compact Edit Teacher (Local SBMC Only)

- Edit links now open the same dedicated compact page as Add Teacher, prefilled
  with contact details, program assignments, formats and existing weekday hours.
  Reuses its CSS, sliders, exact-time inputs and Monday-copy behavior. Existing
  unified-catalog configuration scopes activation; no customer-specific branches.
- Reuses tenant locking, teacher forms and the history-preserving availability
  writer. Name-only edits leave hours untouched. Changes apply from a future date;
  existing open-ended hours retain an optional end date. Separate locations/date
  periods and split shifts remain separate selectable groups, not flattened.
  Revision checks reject stale edits; conflicts roll back teacher and all hours
  together, including earlier successful changes within the transaction.
- Targeted checks: 46 Python tests passed in
  `test-results/sbmc-edit-teacher-final-20261204/`; six shared slider JavaScript
  tests passed in `test-results/sbmc-edit-teacher-js-20261204/`. Both record an
  unchanged source fingerprint. Initial test collection failed on an unavailable
  optional parser; the test now uses the standard library. No full regression.
- Manual in-app browser checks: desktop 1280x1000 and phone emulation 390x844,
  prefilled values, exact quarter-hour entry, keyboard increments, validation
  errors and Cancel. No real-device touch or screen-reader verification claimed.
- Local testing: `/bookings/south-bay-music-review/lessons/setup/?view=list`, then
  Edit. No schema migration, preview data changes, push or deployment in this step.
  Other schools retain their existing editor. Hosted rollout requires separate
  approval; rollback restores the prior edit route/template links while retaining
  availability history and existing format columns. Never erase saved history.

### December 4: Compact Add Teacher Time Sliders (Local SBMC Only)

- Dedicated Add Teacher retains the existing scoped route, program catalog,
  permissions and availability writer. Reduced desktop inputs to 38px and body
  text to 14px, removed forced empty height, and replaced time dropdowns with
  native dual range controls. Phone inputs and touch areas remain at least 44px.
- Each weekday has independently labelled start/end handles, a time scale and
  a clickable range label opening the actual time inputs. Arrow keys move 30
  minutes; pointer changes snap to 30 minutes. Boundary clamping prevents crossing.
  Exact input and Monday-copy preserve minute values, including 15-minute times.
  Full-day bounds are 00:00 through 23:59, not the example's 8 am-10 pm restriction.
  Empty days remain unset; moving a handle also initializes the empty other end
  from the visible handle position. No values are saved until Add teacher succeeds.
- Server validation is unchanged. Invalid posted hours reopen the exact editor;
  without JavaScript the original time inputs remain usable. No schema, settings,
  booking, availability or payment data changed in the preview database.
- Manual in-app Chromium at 1280x1000 and 390x844: exact entry, keyboard arrows,
  pointer dragging, copy Monday, weekday disabling, invalid POST retention, Cancel
  and no page overflow. Mobile emulation is not a physical touch-device test;
  actual iOS/Android and screen-reader verification remain pending.
- Targeted tests and durable run records: `test-results/sbmc-teacher-sliders-20261204/`
  (30 Python tests passed). Final checks after accessibility/presentation polish
  passed under `sbmc-teacher-sliders-final-20261204` (30 Python tests) and
  `sbmc-teacher-sliders-js-20261204` (9 JavaScript tests), with unchanged source
  fingerprints. No full regression, push or deployment.
- Review on port 8002: `/bookings/south-bay-music-review/lessons/setup/teachers/new/`.
  Rollback restores the prior page CSS/JS/template and time widget; no data/schema
  rollback required. Other schools, hosted demo and production remain unchanged.

### December 4: Dedicated Add Teacher and Format Eligibility (Local SBMC Only)

- Add teacher now opens a dedicated page matching the supplied layout: contact
  fields, Forms > Programs choices, Private/Trial/Group formats, weekday hours,
  Monday copy control, required start/end dates and location timezone.
- Reuses TeacherForm, program adapters, existing availability forms/writers,
  tenant locking, permission checks and audit logging. Teacher and initial hours
  save atomically; invalid or duplicate submissions do not leave partial records.
  Email is contact information only, not a login or invitation.
- Scheduling 0072 adds contact email and three format flags. Applied only to the
  existing local preview DB. Existing teachers default to all formats, retaining
  prior eligibility; newly added teachers explicitly choose formats. Filtering
  uses program assignment plus format, including server validation. Existing
  lessons are not rewritten; rescheduling retains the current assigned teacher.
- Activation follows unified_program_catalog, enabled locally only for SBMC
  review. No automatic publishing, booking offers, payments or emails. Other
  schools retain existing UI and eligibility; no hosted access, push or deployment.
- Targeted Python run `test-results/sbmc-teacher-create-final-20261204/`: 159
  passed with unchanged source fingerprint. Earlier failures exposed a test
  multivalue encoding issue and missing full model validation on duplicate names;
  both corrected. No full regression requested or started.
  Six JavaScript checks passed in `test-results/sbmc-teacher-create-js-20261204/`.
- Manual in-app Chromium: desktop 1280x900 and phone emulation 390x844. Checked
  separate-page navigation, program/format choices, copy hours, disabled weekdays,
  date picker, retained values after invalid submission, Cancel and page overflow.
  Physical phone/virtual keyboard testing remains pending. No sample teacher was
  persisted during manual checks.
- Local review: `/bookings/south-bay-music-review/lessons/setup/teachers/new/`
  on port 8002. Further deployment requires approval and additive migration 0072.
  Preserve stored format choices on rollback; do not reverse/drop these columns.
  Old code ignores format restrictions, so prefer a forward correction if staff
  have begun relying on restrictions. Production remains pinned and untouched.

### December 4: Trial Settings Moved Into Schedule (Local SBMC Only)

- Existing Schedule now contains an expandable Trial settings table with the
  existing inline editor. Removed the Trial Booking tab from teacher setup;
  its former list URL redirects to Schedule. Program choices still come from
  Forms > Programs, and teachers are filtered by their program assignments.
- Reuses OfferForm, save_offer, edit-revision protection, the inline-editor and
  lesson-fields scripts. No new catalog, booking engine, payment flow or trial-
  only availability period. Existing publication and availability remain intact.
  Hidden family/make-up options are preserved on edit; new offers default off.
- Scoped through the existing unified catalog switch. Read-only local inspection
  confirmed only south-bay-music-review enabled, with its eight offers intact.
  No data migration or configuration write in this relocation. Enrollment Request
  Demo, Plushie, hosted demo and production were not changed or accessed.
- Targeted checks: 121 passed in `test-results/sbmc-trial-schedule-final-20261204/`;
  after responsive refinement, 181 passed in
  `test-results/sbmc-trial-schedule-ui-final-20261204/`. Eleven JS checks passed in
  `test-results/sbmc-trial-schedule-js-20261204/`. Each run stores revision,
  working-tree fingerprint, log and exit status. An earlier permission assertion
  expected 403 instead of the existing 404 and was corrected; a later command
  named a nonexistent plural test filename and was rerun with the correct path.
  No full regression requested or run.
- Manual in-app Chromium: desktop 1280x900 and phone emulation 390x844. Verified
  expansion, old-page redirect, existing/new inline editors, program/teacher
  filtering, defaults, validation, cancellation and removed teacher tab. Phone
  table scrolls without page overflow; editor is full-width, Save/Cancel are
  44px high. Physical phones/virtual keyboards and real checkout not tested.
- Local review: `/bookings/south-bay-music-review/school/schedule/` on port 8002.
  Deployment remains blocked pending approval. Roll back this UI relocation by
  restoring its navigation/view/template changes, retaining all offer records;
  do not disable the whole catalog or reverse schema migrations for this change.
  See `docs/unified-school-programs.md` for catalog dependencies and future rollout.

### December 4: Shared Program Catalog Ready for Local SBMC Review

- Supersedes the foundation-only status below. Activated only in the existing
  port-8002 preview database for SBMC review. No push, hosted deployment or
  production access. Enrollment Request Demo and Plushie switches remain off.
- Forms > Programs is the editable catalog. Teachers, regular lessons, trials
  and group classes reuse SchoolProgram identity through protected compatibility
  references. Legacy service editing and the separate Programs tab are hidden/
  blocked for the enabled school. Trial settings remain under Scheduling.
- Public-form visibility is separate from teacher assignment and published
  booking offers. New UI-created programs default to hidden on public forms.
  New regular lesson duration defaults to 60 minutes; trials retain their own
  duration. Existing times, snapshots, assignments and payment records remain.
- Applied core 0086 and scheduling 0070/0071 locally. Explicit four-service
  mapping is repeatable; subsequent dry-run reports zero changes. Before/after
  checksums match across programs, leads, submissions, teachers, series,
  occurrences, offers, bookings, sessions, reservations and payment orders.
- Targeted results: 436 passed in `test-results/sbmc-catalog-review-20261204/`;
  57 passed after field-order/label cleanup in `sbmc-catalog-polish-20261204/`;
  134 SBMC workflow/isolation checks passed in `sbmc-catalog-fallback-20261204/`.
  Three JavaScript teacher-picker checks passed. Each Python run records revision,
  working-tree fingerprint and exit status; no full regression was requested.
- Manual Chromium desktop 1280x900 and phone 390x844 checks covered Forms/programs,
  teacher editing, filtered teacher choices, trial offer editing, regular/group
  scheduling forms and public inquiry choices. Physical phone checks and real
  provider payment remain unverified; no payment or email was sent.
- MakeMusic routing remains unchanged for live-style SBMC configuration. Review
  YAML already has blank external redirects and shows inquiry success when its
  scheduling is disabled. Enrollment capacity/legacy warning behavior unchanged.
- Deployment/rollback instructions and explicit local mapping:
  [the local program mapping record](unified-school-programs.md).
  Hosted rollout needs a new inventory/mapping and separate approval. Disabling
  the switch is not a complete rollback after new adapters are created; review
  compatibility names/durations first. Never drop history or reverse migrations.
- Preserve the unrelated audit/Square changes and their separate release entry.

### December 4: Unified School Programs (Local Foundation Only)

- Owner narrowed scope to SBMC review only, local first and hosted demo after
  approval. Enrollment Request Demo is excluded. Plan: `docs/unified-school-programs.md`.
- Resolved the database mismatch: existing port-8002 server uses preview_settings
  and pontora_bookings_m1a_preview, not the default shell database. Do not reset it.
- Added nullable protected LessonService.program reference and explicit mapping
  command (dry-run by default, transactional/idempotent apply, rejects production,
  non-demo schools, stale/incomplete/conflicting or cross-school mappings).
- 13 targeted mapping and existing teacher-selection checks passed, source unchanged:
  `test-results/program-mapping-foundation-20261204/`. Migration 0070 applied only
  to the existing local preview; no data mapping applied. SBMC dry run correctly
  maps its four services to piano/violin/viola/cello programs. No schema drift found
  by makemigrations dry-run, though its database-history check lacked permissions.
- Unified UI, caller integration, full targeted workflow coverage and manual UI
  checks are still pending. This foundation does not enable a unified catalog.
  No push, hosted deployment, production change or activation performed.
- Preserve unrelated audit/Square changes and all production/Plushie defaults.

### December 4: Hosted Demo Trial Confirmation Delivery

- Diagnosis: paid demo trials created confirmation notices but their outbox rows
  remained draft with zero attempts because capture used the local-only preview
  transport. All nine active hosted demo schools already use external Resend;
  APP/DEMO/BASE URLs are `https://demo.mypontora.com`, not localhost.
  Read-only evidence: `test-results/demo-email-runtime-20261204.json`.
- Reused the existing outbox, per-profile locking, lease/attempt fencing, uncertain
  send protection, shared email connection and immutable branded rendering.
  Added only a scoped trial selector/receipt payload and bounded maintenance job.
  `demo_trial_emails` is an explicit operator preference requiring demo checkout;
  enabled only in the review-school YAML. Production is denied independently of
  configuration. Regular lesson notices and Plushie reservation defaults remain
  unchanged. No schema migrations or saved-template modifications.
- Hosted demo connection guard rejects console/locmem/dummy/file delivery and
  loopback SMTP. Absolute URL construction rejects local/non-HTTPS demo bases.
  No credential changes. Maintenance runs every five minutes on hosted demo.
- Owner approved push/deploy after targeted checks and specifically chose new
  bookings only. The two existing missed confirmations must remain untouched;
  no backfill or resend. Production web/maintenance must stay pinned.
- Targeted verification: 591 passed, unchanged source throughout, evidence in
  `test-results/trial-email-release-final-20261204/`. New trial delivery, command
  and hosted-email guard each have 100% statement/branch coverage. Covered paid
  settlement, duplicate webhooks/concurrent workers, gates, stale messages,
  uncertain/failed sends, historical drafts, late-payment review and existing
  SBMC/Plushie email callers. Earlier runs corrected test assertions and a missing
  browser-plugin invocation; final run passed. No full local regression started.
- Chromium receipt rendering inspected at 1280x800 and 390x844, with no overflow.
  Existing shared branding template reused unchanged; physical email clients not
  verified. Hosted deployment and a fresh paid-trial delivery remain pending.
- Initial release `c31da0e` was blocked by CI: the two new browser checks passed
  their layout assertions but failed saving screenshots because CI does not set
  `PONTORA_BROWSER_OUTPUT`. Corrected the test to use the established default
  output folder; no application behavior changed. All 35 focused checks passed
  with that environment variable explicitly absent, recorded in
  `test-results/trial-email-ci-browser-fix-20261204/`. A new exact-revision CI run
  must pass before demo deployment.
- CI's application partition additionally found two pre-existing hosted-demo
  fixtures that still used localhost URLs/in-memory delivery. Updated those
  fixtures to public HTTPS bases and a controlled SMTP connection with captured
  sends, retaining the real hosted-connection guard. Verified all 57 targeted
  provisioning, trial-intake, delivery and browser checks in
  `test-results/hosted-demo-email-fixtures-20261204/`. The remaining changes are
  test setup only; hosted guards are not bypassed and no application behavior was
  changed to accommodate tests.
- Released `344aa2f5c136b4a9f87cb9e162b1ad09ba593773`: all five CI jobs passed
  (run `47394078516`); demo web and maintenance both live on this revision.
  Evidence: `test-results/trial-email-release-verified-20261204.json`.
- Fresh hosted Chromium checkout completed using Stripe test payment for Morgan
  Ellis, recipient `kg.ketan@gmail.com`. Confirmation page showed the booked
  December 8, 4:30-5:00 PM PST piano trial and $30 paid in full. The normal
  maintenance worker sent exactly one branded confirmation (one attempt), using
  `anymail.backends.resend`, with no localhost in its rendered body. Provider
  acceptance is verified; recipient inbox arrival is not independently verified.
  Evidence: `test-results/new-trial-email-verification-20261204.json`.
- Both earlier missed confirmations remain draft, zero attempts, as requested.
  Production web and maintenance remain pinned to
  `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`, auto-deploy disabled; no production
  data/settings changed. Evidence: `test-results/trial-email-release-after-20261204.json`.

### December 4: Confirmation/Email Demo Deployment Verified

- Owner approved push and repeat verification. Released `203d13888cb49e7dafa89d6b8f81f3622e79987a`
  to main; excluded the separate local audit/Square implementation and its notes.
  All five GitHub CI jobs passed on that exact commit (run `47300564939`). Demo
  web and maintenance both reached live on it. Evidence:
  `test-results/sbmc-email-release-20261204.json` and
  `test-results/sbmc-email-release-{before,after}-20261204.json`.
- Hosted SBMC email editor verified at desktop 1280x720 and phone 390x844:
  original saved template links retain blue underlined preview styling, including
  phone links; sample first name renders as Maya and legacy `{Name}` raises the
  intended warning. Preview links deliberately do not navigate. No template was
  saved or test email sent. Phone page width matched its viewport.
- Earlier paid-trial URLs now return the protected family-access-unavailable
  screen because the browser no longer has the matching family session. No access
  control was bypassed. Fresh hosted Stripe checkout/confirmation and redirect
  timing were NOT reverified in this deployment; local rendered-state UI checks
  and exact-commit CI passed. This limitation remains explicit.
- Production web and maintenance remained on `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`,
  with automatic deployment disabled before and after the push. No production
  data/settings changes or new demo payment records were made.

### December 4: Requested Confirmation/Email Regression

- Owner requested a detached full regression of the current working tree after
  the confirmation/email targeted checks. Run evidence:
  `test-results/regression-20261204-confirmation-email/` (status, per-stage logs,
  revision and working-tree fingerprint). This includes all current local changes,
  including the separate audit/Square work; it is not a narrowly selected release.
- No active runner found before launch; coordinated with the audit/Square chat.
  Existing regression runner and fixed test partitions reused, with bounded
  idle-sleep prevention. Checked on owner's status request: PASSED in 11m59s,
  exit 0, source unchanged throughout. Python: 7,439 passed (7,338 application,
  36 migration, 65 browser); JavaScript, migration drift, inventory completeness
  and coverage gates also passed. Revision `957941a4f19911a89d88d543b9c79b887b80a996`,
  working-tree fingerprint `58d1f47a26e1ea45d842d2fd9435cb91b1218c57d4dcd17ce88d71cbb62d36d5`.
  No commit, push or production change authorized or performed.

### December 4: Confirmation and Email Link Fixes (Local Review)

- Owner approved the confirmation proposal. Reused the existing trial payment
  view, ledger totals and shared public branding: success indicator, date/time
  band, student/instrument/teacher/location and one paid-in-full row when net
  payment equals the positive order total. Refund, partial-payment, expired and
  manual-review states retain accurate messaging/totals. Removed the hold clock
  from copy, not the hold protection. No invented address, calendar action or
  claim that a confirmation email was sent.
- Extended the shared sanitized email renderer to retain recognizable inactive
  preview links and allow safe phone links. Enrollment test messages now retain
  saved website/contact destinations; booking action tests remain inactive because
  generated reservation actions must not be executable from sample data. Normal
  delivery, preview and test delivery reuse existing rendering services. Unknown
  legacy placeholders such as `{Name}` produce an editor warning, not a guessed
  parent/student substitution or silent template rewrite. Supported fields still
  show sample values. Saved template content/settings are unchanged.
- Payment investigation found no deliberate wait or inline SMTP delivery in
  the trial webhook. Settled bookings avoid another provider lookup (covered by
  a targeted test). No checkout verification or timing behavior was changed;
  hosted Stripe latency attribution remains pending.
- Targeted checks: 353 passed in
  `test-results/sbmc-confirmation-email-final-20261204/`; final UI/asset-version
  recheck: 85 passed in
  `test-results/sbmc-confirmation-email-ui-final-20261204/`. Both include durable
  status, log, revision and unchanged working-tree fingerprints. Two assertions
  from the initial run were corrected before these clean runs. No full regression.
- Manual checks: Chrome desktop 1440x900 and phone emulation 390x844 for actual
  rendered trial states; in-app browser 390x844 for the real email editor warning
  and its disappearance after selecting a supported field. Shared email rendering
  checked for SBMC/Plushie on phone and Plushie at 768x1024 and 1024x768. No clipping
  observed. Confirmation fixtures used fictional values and did not create paid
  bookings; temporary static fixtures were removed from deployable assets after
  inspection. Unsaved editor checks were discarded. Physical devices, actual
  email clients and hosted checkout timing remain unverified for this change.
- No migrations, feature activation, saved-template writes, customer email,
  production change, commit or deployment. Separate audit/Square changes and
  their release entry remain untouched. Ready for local review, not yet hosted.

### December 4: SBMC Demo Tags and Confirmation/Email Review

- Owner requested five useful tag examples. Applied only to hosted
  `south-bay-music-review` after an outer-transaction rollback dry run, using
  existing `manage_tag` and `bulk_update_submission_tags` services/audits.
  Added Piano students (Avery Morgan, Emery Brooks), Violin students (Blake
  Rivera, Finley Nguyen), Emily's studio and Monday lessons (Avery, Blake),
  and Recital interest (Avery, Emery, Blake). Assignments are additive and target
  only fictional `.invalid` records. Other-school tag/assignment fingerprints
  and this school's saved templates are unchanged. No default seed or migration
  was added; production untouched. Evidence:
  `test-results/sbmc-demo-tags-{dry-run,applied}-20261204.json`.
- Hosted Chrome confirmed Avery's assigned tags and all five Broadcast filters.
  Emily's studio plus Monday lessons returned two unique recipient addresses,
  with corresponding contact/student names; no broadcast or test email was sent.
- Owner requested a confirmation proposal before application changes. Prepared
  a standalone conversation mock: success indicator, highlighted date/time,
  student/instrument/teacher/location and one verified paid-in-full amount.
  No calendar button, invented address or unsupported email-delivery claim.
  No application template or payment behavior changed in this review.
- Read-only email rendering diagnosis: preview intentionally calls
  `clean_html(..., links=False)`, removing anchors and their visible link styles;
  template test delivery reuses this inactive preview. Normal delivery retains
  all stored HTTP(S)/mailto links, but drops two existing `tel:` anchors across
  the Second Trial Follow Up and Update payment method templates. `{Name}` and
  `[Student Name]` are manual legacy wording, not supported `{{token}}` fields.
  Follow-up must preserve template data, retain safe link appearance in preview,
  distinguish test/action-link safety from normal links, support safe phone links,
  and resolve greeting semantics rather than silently guessing parent/student.
- Hold logic is real: 15 minutes initially, extended to the checkout attempt
  expiry (35 minutes from attempt creation). Proposed wording can omit the clock
  without changing slot protection or expired/review states. Stripe documents
  up to a 10-second wait for Checkout webhook acknowledgement; exact hosted
  latency attribution remains unmeasured. Do not remove payment verification
  or claim a speed improvement without timing evidence. Application changes,
  targeted tests and any deployment remain pending after design agreement.

### December 3: Emily's Hosted Demo Review Access

- Owner requested a ready-to-send feature-summary email and passwordless access
  for Emily. The isolated hosted `south-bay-music-review` school had no existing
  demo token. Reused `generate_demo_link` for its existing school-only
  `sbmc_review_admin`, with an audit event; expires December 17, 2026 at 11:28 PM
  Pacific. No new account, permission expansion, production change or email send.
  The bearer URL is intentionally excluded from source control.
- Verified a separate HTTP session signs in without a password and reaches the
  correct dashboard. Submissions, Broadcast, Schedule and Settings return 200;
  another school's dashboard returns 404 and Ops redirects to login. Evidence:
  `test-results/sbmc-emily-demo-access-verified-20261203.json`. No application
  code changed or regression was started. The email distinguishes included
  tags/Broadcast/branding updates from the optional paid scheduling module and
  identifies teacher availability, student records and payments as demo data.

### December 3: Booking Audit Review and Square Diagnostics (Local Only)

- Reviewed main booking workflows against the existing enrollment/SBMC audit
  infrastructure. Reservation/session changes, notes, preparation, inventory,
  payment/refund evidence, setup, notification settings, team access and Square
  administration already use durable audits or ledger/message histories. Coverage
  map and operational instructions: `docs/booking-audit-diagnostics.md`.
- Closed the optional page-view gap by connecting authorized booking workspace
  responses to the existing school Activity Tracking preference, shared helper
  and AdminAuditLog. Successful GET HTML only; no POST, redirect, failed access or
  polling JSON events. No query strings or form content. No school preference was
  enabled, and existing enrollment/SBMC page-view callers remain unchanged.
- Added operator-only `PAYMENTS_SQUARE_DIAGNOSTICS_ENABLED`, default false.
  Square and OAuth transports emit metadata-only console records when enabled:
  normalized endpoint, environment/profile, elapsed time, HTTP status, allowlisted
  error codes and Terminal state. No raw payloads, credentials, customer/card data,
  provider object identifiers, amounts or exception details. Logging failure does
  not alter provider results. No retry, live-charge gate or settlement changes.
- Targeted verification: 740 passed in 127.78s, including existing SBMC activity
  and enrollment, tenant isolation, setup/booking/session edits, cancellation,
  preparation and Square connection/Terminal/payment-protection tests. New
  diagnostics and middleware each have 100% targeted statement/branch coverage.
  Evidence: `test-results/audit-square-broad.xml`, `test-results/audit-square-coverage`.
  Earlier focused run: 121 passed (`test-results/audit-square-targeted.xml`).
  `git diff --check` passed. No visible UI changes, full regression, real provider
  calls, physical Terminal test, hosted setting change or deployment performed.
- A separately authorized Demo chat is preparing an unrelated trial-checkout
  correction. These audit/Square changes must not be included in that narrow push.
  Shared test database released to that chat after the targeted run completed;
  no additional tests or main commits/pushes are being started here.

### December 3: Hosted SBMC Setup and Trial Checkout Correction

- Owner authorized installing `south-bay-music-review` on hosted demo and copying
  Emily's existing templates instead of the earlier sample-template choice.
  Production export used a repeatable-read, READ ONLY transaction: ten saved
  templates (name, subject, HTML body, active state) and eight custom-field
  definitions (key/label). No students, history, SMTP credentials, billing
  credentials or production settings were copied or modified.
- Reused deployed `provision_configured_school`, `seed_hosted_enrollment_demo`
  and `prepare_school_review`. The operator supplied an empty review-template
  seed list for this run, then imported the approved template snapshot exactly;
  no existing template was overwritten or deleted. A full outer-transaction
  dry run rolled back before applying the same plan to demo.
- Installed 24 fictional applications, 24 inquiries, six teachers, twelve
  regular lesson series / 48 one-hour occurrences, three 30-minute trial
  bookings and eight published trial offers. Teacher names/instruments are
  public faculty information; availability and students are fictional.
  Enabled the existing shared Stripe sandbox through PaymentAccountForm;
  automatic customer/staff email stays disabled. Other demo schools' settings,
  templates and scheduling-profile configuration matched their before hashes.
- Public trial entry:
  `https://demo.mypontora.com/schools/south-bay-music-review/lead/`.
  Chrome desktop (1633x885) and phone emulation (390x844 CSS pixels) verified
  instrument filtering, teacher choice, preserved intake on change instrument,
  calendar/time selection, and the $30 test-payment summary without overflow.
  One additional fictional Morgan Ellis inquiry/trial was created by this
  hosted check; no real charge or customer message was sent. Admin template
  previews and calendar show the copied content and distinct trial examples.
- **Hosted defect found before declaring checkout verified:** Stripe created
  one open `cs_test_` session, but the private-page CSP's same-origin-only
  `form-action` blocked its redirect in Chrome. Owner approved a narrow fix and
  another demo-only main deployment. Added an opt-in Stripe checkout origin to
  the existing privacy decorator, used only by trial payment. Default pages
  and unavailable/unauthorized trial pages retain same-origin-only form actions;
  no wildcard, script, frame, CSRF or payment-validation relaxation.
- Initial provisioning/trial targeted checks: **87 passed**, evidence
  `test-results/trial-checkout-20261203-224755.*`. Checkout-correction targeted
  checks: **165 passed**, clean rerun at
  `test-results/trial-checkout-20261203-230137.*`. Includes unchanged MakeMusic
  redirects, shared workshop/party checkout and default private-page policies.
  An earlier rerun stopped at database setup because another chat owned the test
  database; it is not counted as verification. Coordinated the clean rerun after
  that run finished. Unrelated Square/audit changes were excluded from the push.
- Released `957941a4f19911a89d88d543b9c79b887b80a996`.
  [CI run 47286147649](https://github.com/ketangan/student_enrollment_portal/actions/runs/47286147649)
  passed all five jobs on this exact revision: 7,373 Python and 298 JavaScript
  tests, migration checks and coverage gates; combined coverage was 91.19%.
  Demo web `dep-dc96id3rjlhs73fkpdng` and maintenance
  `dep-dc96idbrjlhs73fkpepg` are live on that revision. Maintenance subsequently
  succeeded at December 3, 11:21 PM PST. Production deployment IDs and revision
  remain unchanged, with both automatic-deployment policies off.
- Hosted retest completed Stripe sandbox checkout using its synthetic test card
  and the existing checkout attempt. Returned to the branded confirmation for
  Morgan Ellis, piano with Milaena Martinez, December 15 at 4:00-4:30 PM PST:
  $30 total, $30 paid, $0 balance. Refresh retained confirmation and removed the
  payment action. A read-only demo check confirmed one paid attempt, one ledger
  entry and a scheduled booking (`sbmc-demo-checkout-confirmed-20261203.json`).
  Inspected desktop and 390x844 phone confirmation; no horizontal
  overflow. These are Chrome responsive checks, not physical-device certification.
  Automatic messages remain disabled. No production write or real payment occurred.
  Evidence: `test-results/sbmc-checkout-release-20261203.json`, CI log, and
  `test-results/sbmc-checkout-final-deployments-20261203.json`.
  This completion record is a local documentation follow-up, not another release.
- Private, ignored setup evidence: `test-results/sbmc-template-export-20261203.json`,
  `sbmc-demo-setup-dry-run-20261203.json`, `sbmc-demo-setup-applied-20261203.json`.
  Template snapshot SHA-256:
  `f6b4c9a4dc67bffadd026c46c69aaf8cf78d50bec6ef17af175f4e69979bbd43`.
  Production web/maintenance remain pinned to `6ebf7fe`; no production promotion.
- Copied content intentionally retains Emily's existing live links and manual
  placeholders. Template presence does not enable automated trial emails.
  Review links/placeholders before any demo send or later live activation.

### December 3: Demo Release Verified (Production Unchanged)

- Pushed `612b449f40f0f770fd276de9ad5bc0bed2e0bc2b` to main.
  [CI run 47279312839](https://github.com/ketangan/student_enrollment_portal/actions/runs/47279312839)
  passed all five jobs on this exact revision: 7,373 Python tests, 298 JavaScript
  tests, migration drift, complete inventory and all coverage gates. Combined
  Python coverage: 91.19%. No tests failed.
- Demo web deployment `dep-dc95s960tbcc73d6u59g` is live on this revision
  (December 3, 10:33 PM PST); maintenance deployment
  `dep-dc95s9e0tbcc73d6u6f0` is also live on the same revision. Both retain
  automatic deployment after passing CI. Demo health endpoint returns 200.
- First scheduled maintenance execution after deployment succeeded at
  December 3, 10:35:51 PM PST. Production's routine maintenance also remains
  healthy on its unchanged, older revision.
- Read-only hosted Chrome smoke checks: Enrollment Request Demo submissions,
  General/Email Settings, Broadcast compose and existing Sent history; Plushie
  calendar loaded five existing events and its reservation detail roster/payment
  totals. Calendar menu and day-view interactions worked at verified CSS sizes
  768x1024, 1024x768 and 390x844, with no page-level horizontal overflow. Desktop
  was 1633x885 CSS pixels. Emulation only, not physical-device certification.
  No booking, message, payment, school settings or sample data were saved.
- Production web and maintenance retain their original deployment IDs and
  `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`; both auto-deploy policies are off.
  Production health, SBMC inquiry and trial pages return 200. No production
  deployment, migration, configuration change or data-copy operation was run.
- Runtime school activation remains separate: the local SBMC review school,
  its fictional schedules and demo flags have not been installed on hosted demo.
  Enrollment Request Demo retains its existing hosted feature settings/data;
  deploying code does not silently enable Tags or Scheduling. Real sandbox
  trial payment verification still requires that separate demo setup.
- Evidence: `test-results/release-20261203-{before,after,ci}.json`, CI log and
  watch log. This completion entry is a local documentation-only follow-up to
  the deployed commit; it is not a second code deployment.

### December 3: Main Release Authorized (Demo Only; Verification Pending)

- Owner authorized pushing the reviewed batch to main and verifying the demo
  deployment, with no production promotion. Includes shared calendar/availability
  and group-class UI, demo-only trial checkout, Tags/Broadcast, shared Settings
  and branding, guarded review-school provisioning and their targeted tests.
- Local full regression: 7,373 Python and 298 JavaScript tests passed; all
  migration, inventory and coverage gates passed. Evidence is under
  `test-results/regression-20261203-scheduling-toggle/`. No application source
  changed after that run before release preparation. Main was fast-forwarded
  from `91750d1` to `94a5c5b` to retain the independently merged click-tracking
  fix; CI must verify the combined release rather than attributing the previous
  local regression to this newer revision.
- Render read-only baseline: both demo services follow main after CI checks pass.
  Production web and maintenance both remain on
  `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`, with automatic deployment off.
  Evidence: `test-results/release-20261203-before.json`. No Render settings or
  production data were modified. The production SBMC YAML is unchanged.
- Migrations core 0080-0085 and scheduling 0068-0069 add tag, delivery, branding,
  trial-intake and group-teacher schema; no seed data or template rewrite runs
  during migration. Hosted school provisioning and sample data remain separate,
  explicit operations. This push does not create the local SBMC review school
  on demo or enable features in existing schools automatically.
- CI, demo web/maintenance deployment and hosted smoke checks are pending at
  commit time. Record their exact revision and results before calling this
  release complete. The unrelated dirty nested Claude worktree is excluded.
- Post-fast-forward targeted release checks: **167 passed** for click tracking,
  deployment isolation and SBMC enrollment/MakeMusic behavior. Evidence:
  `test-results/trial-checkout-20261203-220942.*`.

### December 3: SBMC Scheduling Restored (Full Regression Passed; Not Pushed)

- Restored `SchedulingProfile.enabled=True` only for `south-bay-music-review`
  in the existing local preview database. Six teachers and twenty lesson series
  remain intact; every other profile is unchanged. Verified owner schedule access
  and public demo trial booking access. Evidence:
  `test-results/sbmc-scheduling-on-local.json`. This supersedes the off-state
  preference recorded below; no hosted-demo or production settings changed.
- Clarified the two trial journeys: live SBMC retains configured MakeMusic
  redirects independent of Pontora scheduling. The isolated review YAML has no
  external redirect, so disabling its scheduler shows inquiry confirmation;
  re-enabling restores Pontora teacher/time selection. No redirect config changed.
- Added explicit checks for all four instrument redirects and the default URL,
  embedded/standalone forms, and scheduling enabled/disabled/absent. **30 passed**,
  exit 0, with revision/fingerprint/log/JUnit at
  `test-results/trial-checkout-20261203-213410.*`. Tests use disposable local data
  and do not submit requests to live SBMC or MakeMusic.
- Owner requested another detached regression to include the scheduling-off
  handoff fix and these redirect assertions. Evidence folder:
  `test-results/regression-20261203-scheduling-toggle/`. Checked at the owner's
  request: **7,373 Python tests passed** (7,272 application, 65 browser, 36
  migration), plus **298 JavaScript tests**; zero failures. Migration drift,
  inventory and all coverage gates passed. Combined Python coverage: 91.18%;
  trial checkout: 100%. Completed December 3 at 9:46 PM PST, about 12 minutes
  after launch. Tested source fingerprint remained unchanged throughout.
- No push, deployment or production changes. This completion update changes
  documentation only. CI and release/configuration review remain required before
  deployment or production promotion.

### December 3: SBMC Scheduling-Off Isolation Check (Local Only)

- At the owner's request, set only the existing local SBMC review profile's
  `enabled` switch to false. Local preview database: `pontora_bookings_m1a_preview`;
  school: `south-bay-music-review`. Six teachers and twenty lesson series remain
  intact, with capabilities and other preferences retained for re-enablement.
  All other scheduling profiles were compared and unchanged; Plushie stays on.
  Evidence: `test-results/sbmc-scheduling-off-local.json`. This is a local database
  preference, not a YAML default, migration, hosted-demo or production change.
- Found and fixed an actual dependency: the configured trial inquiry still
  redirected to an unavailable scheduler after module shutdown. Reuse the public
  booking-access guard before offering the handoff. When unavailable, retain
  inquiry validation/capture and the existing success screen, and label the action
  Send My Request. Enabled booking retains Choose a teacher. Live SBMC's external
  MakeMusic flow and schools without this configured handoff remain unchanged.
- Added off-state integration coverage for dashboard, submissions, leads, reports,
  settings, tags and broadcast audience resolution, blocked scheduling URLs,
  preserved records and re-enablement. Embedded and standalone inquiry cases cover
  module off, lessons off and missing lesson capability, without creating a trial
  intake or sending notifications.
- Targeted run before the final CTA adjustment: **403 passed**, evidence at
  `test-results/trial-checkout-20261203-205323.*`. Final affected form/enrollment/
  checkout rerun: **157 passed**, exit 0, unchanged tested fingerprint, evidence at
  `test-results/trial-checkout-20261203-205604.*`. The initial off-state tests
  reproduced two handoff failures before the fix. No full regression requested
  for this change; the earlier passing full run predates this fix.
- Manual in-app Chromium: SBMC desktop dashboard/settings/email preview at
  1440x900; phone navigation, broadcast tag audience (24 to 2 recipients), leads,
  submissions/detail tags, reports and inquiry form at 390x844. Enrollment form
  remained available. No new preview students, inquiries, messages or payments
  were submitted. Plushie calendar smoke check at its default desktop viewport
  (1280x720) still displayed the existing four events. Responsive emulation only;
  physical devices/virtual keyboards not tested. No shared calendar UI changed.
- Left scheduling disabled locally for owner review. No push or deployment.

### December 3: Regression Fixes and Coverage (Full Regression Passed; Not Pushed)

- Diagnosed all 20 failures from the pre-main run. School-admin posts opened
  before the new email-branding fields existed now preserve those omitted
  settings; current forms still accept explicit changes, including clearing the
  background checkbox. No templates or school settings were rewritten.
- Updated stale test expectations for the approved archived-tags surface,
  Classes heading and disabled-by-default demo trial checkout capability.
  Calendar composer tests now select the location's local date, with an explicit
  Saturday-local/Sunday-UTC fixture to prevent wrong-week failures. Production
  calendar, messaging and checkout behavior were not changed by these fixes.
- Added trial-payment coverage for invalid order scope, disabled profiles,
  checkout expiry/recovery, late payments, account mismatch, ignored events and
  concurrent duplicate settlement. Trial-checkout line and branch coverage is
  **100%**, above the unchanged 90% requirement.
- Final targeted run: **436 passed**, exit 0, including affected browser tests,
  SBMC enrollment/branding/workflow isolation and shared booking checkout.
  Evidence: `test-results/trial-checkout-20261203-202857.*` and
  `test-results/regression-fixes-trial-coverage.json`. Revision and working-tree
  fingerprint recorded; source unchanged through verification. An initial run
  passed 412 tests and failed one newly added fixture, corrected before this pass.
- Manual in-app Chromium: SBMC tag settings at 1440x900 and 390x844, including
  archived-tag search/disclosure; Plushie calendar cancellation composer at
  768x1024, 1024x768 and 390x844, with template selection, email preview,
  scrolling and reachable footer. Closed without canceling a reservation or
  sending email. Automated browser checks also cover 1440x900 desktop, phone and
  both tablet orientations. Responsive emulation only; physical devices and
  virtual keyboards remain unverified.
- Full regression checked at the owner's request: **7,336 Python tests passed**,
  including 65 browser and 36 migration tests, with zero failures. JavaScript,
  migration drift, test inventory and all coverage gates passed. Combined Python
  coverage is 91.17%; trial checkout remains 100%. Completed December 3 at
  8:44 PM PST, approximately 12 minutes after launch. Evidence folder:
  `test-results/regression-20261203-fixes-followup/`. Source fingerprint remained
  unchanged throughout the run; revision and exact working tree are recorded.
- No push, deployment, production data changes or new activation. Existing
  sample-duration approval remains pending separately. This results update is
  documentation only, after the full regression. CI and the release/configuration
  review remain required before deployment or production promotion.

### December 3: Pre-Main Full Regression (Failed; Push Blocked)

- Owner requested a detached full regression after the compact group-class
  update, ahead of a possible main push. Run evidence is recorded under
  `test-results/regression-20261203-pre-main-compact-class/`: status, revision,
  working-tree fingerprints, partition logs, JUnit and coverage results.
- Use the established regression runner and its fixed local test partitions;
  no other test run was active at launch preparation. Bounded macOS idle-sleep
  prevention is attached by the runner. Do not modify tested source or overlap
  another test run until this run completes or is explicitly stopped.
- Results checked at the owner's request: completed December 3 at 5:46 PM PST
  after about 12 minutes. **7,301 Python tests passed; 20 failed** (12 application,
  8 browser). Migration tests and migration-drift check passed; JavaScript passed.
  Source fingerprint remained unchanged throughout the run.
- Failures cover school-admin feature flags, archived-tag disclosures, shared
  program-table styling, workflow defaults and calendar notification composers
  at phone/tablet widths. Root causes have not yet been diagnosed. The inventory
  gate also rejects the failed partitions; trial-checkout module coverage is
  87.40%, below the required 90%. Do not bypass these gates or call this green.
- No main push, deployment or production promotion performed. Resolve failures,
  verify the resulting source revision and review pending migrations/configuration
  before a release. The earlier 87-test targeted pass does not supersede this run.

### December 3: Compact Group-Class Details (Local Review Only)

- Refined the existing group-class popup: class name, lesson type and teacher
  share one desktop row; description is collapsed behind Add a description.
  Existing descriptions and description errors open automatically. Phone fields
  stack; shared scheduling controls, saving and teacher filtering are unchanged.
  Styles are scoped to the existing class editor, with no school-specific logic.
- Final targeted run: **87 passed**, exit 0, log/JUnit and revision/working-tree
  fingerprint at `test-results/trial-checkout-20261203-173225.*`. Covers setup,
  shared calendar, recurrence saves and retained description/error rendering.
  Earlier runs exposed errors in new test assertions/context, corrected before
  this passing run. Only this documentation entry was added after verification.
- Manual in-app Chromium: group popup at 1440x1000 and 390x844; three-column
  alignment, qualified-teacher selection, weekly controls, description opening,
  closing and text retention, phone weekday selection and reachable footer.
  Phone page width remains 390px without horizontal overflow. Plushie session
  popup checked at 1440x1000, 390x844, 768x1024 and 1024x768, including recurrence
  switching: its original layout remains unchanged. Responsive emulation only;
  physical devices and virtual keyboards were not tested.
- Reused the existing local server/database; no sample records, payments,
  messages, migrations, full regression or deployment. Sample-duration approval
  remains pending independently of this cosmetic update.

### December 3: Group-Class Popup Layout (Local Review Only)

- Matched the approved class-detail/schedule composition inside the existing
  calendar dialog: two-column desktop fields, paired start date/time and
  duration/capacity, three-letter weekday checkboxes, repeat interval, end date,
  compact expandable date summary, and a sticky Create N classes footer. Phone
  fields stack without horizontal overflow. Room/visibility remain available
  under a collapsed disclosure; no payment controls were introduced.
- Reused OfferingForm, NewSessionForm, weekday/date controls, qualified-teacher
  filtering, SessionFields preview, calendar submission and the existing atomic
  recurrence/conflict writer. A split-start presentation option normalizes the
  existing date/time values for one-off classes; legacy form posts remain valid.
  The validated scheduling-only workflow selects this layout, not a school slug.
  Plushie and registration-request workflow form layouts remain unchanged.
- Final targeted verification: **138 Python passed**, exit 0, log/JUnit and exact
  revision/working-tree fingerprint at `test-results/trial-checkout-20261203-170935.*`;
  **39 JavaScript passed**, exit 0, at
  `test-results/class-layout-20261203-javascript.log` on the same source snapshot.
  Tests cover split-date one-off/weekly saves, missing date/time rollback, old
  submission compatibility, permissions, teacher/capacity conflicts, unchanged
  workshop recurrence, calendar behavior and class/workshop preview labels.
- Manual in-app Chromium: class popup at 1440x1000 and 390x844, teacher filtering,
  one-off/weekly switching, date picker, interval/day count, See dates, and a
  deliberately conflicting submission retaining all fields. No class was saved.
  Phone page width 390px, dialog content fits 356px, weekday targets 44px high.
  Plushie session popup checked at 1440x1000, 390x844, 768x1024 and 1024x768:
  original controls/styles and recurrence toggling retained. No messages or
  payments sent. Physical devices/virtual keyboards remain unverified.
- Updated asset versions to prevent stale shared controllers from breaking the
  new markup. Existing localhost:8002 reused. No migration, full regression,
  deployment or production activation. Prior sample-duration approval remains
  pending; this layout change does not move or resize existing lessons.

### December 3: Current Rescheduled Lesson Rows (Local Review Only)

- Simplified lesson details now resolve each original occurrence to its latest
  replacement, displaying the current date/time, room and actions after the
  existing inline editor reloads. Repeated moves and independently moved dates
  remain in the same list. Historical records are preserved; legacy lesson
  history pages and Plushie's session/reservation UI are unchanged.
- Resolution is school-scoped and batched per replacement depth, not per row.
  Current cancellations remain visible without invalid action buttons. No
  scheduling, cancellation, permissions or payment writers were replaced.
- Review configuration now specifies 60-minute regular lesson types and separate
  30-minute trial lesson types. The existing demo preparation command adds an
  explicit `--refresh-lesson-durations` operation for future fictional lessons,
  including their moved occurrences. It checks final availability/conflicts and
  rolls back on failure; existing trial bookings, prices/payment evidence,
  historical times, templates and other schools are preserved. Production is
  rejected. No schema migration or automatic live data update.
- Local duration dry-run found three overlaps: Avery Morgan with Milaena at
  3:45 PM on December 15, 22 and 29 overlaps Dylan's extended 3-4 PM lesson.
  No duration changes committed yet; awaiting owner approval to move Avery to
  4 PM before applying the update. Do not claim the local durations are updated.
- Targeted verification: **130 Python passed**, exit 0, with durable log/JUnit,
  revision and working-tree fingerprint in
  `test-results/trial-checkout-20261203-165829.*`. Covers replacement chains,
  current actions, preserved legacy history, tenant isolation, duration dry-run,
  idempotency/conflict rollback, trial bookings/payment preservation and existing
  reschedule/checkout guards. Initial run had two new-test assertion/lookup errors,
  corrected before the passing run. No full regression.
- Manual in-app Chromium at 1440x1000 and 390x844: saved a fictional Dec 12 lesson
  at 11:15, verified automatic refresh/new row/actions, then restored 11:00 via
  the same UI and verified repeated-move resolution. Opened/dismissed Cancel on
  the current row without canceling. Phone page width 390px, action targets
  44x44px, horizontally scrollable table and inline editor usable. Physical
  devices/virtual keyboards not verified. No emails/payments sent; no deployment.

### December 3: Scheduling-Only Group Class Popup (Local Review Only)

- SBMC review now explicitly selects `scheduling.workflows.class_setup: schedule`.
  This is a validated reusable policy, not a customer-name condition. Existing
  checkout/request defaults, live SBMC configuration and Plushie are unchanged.
- Reused `OfferingForm`, `NewSessionForm`, the shared calendar dialog and
  `new_session_fields.html`, recurrence/conflict planning, atomic setup writer,
  staff reservation creation and calendar roster. New > Group class now opens
  in the calendar popup. The class wrapper adds its name/description and requires
  a qualified teacher/service; it does not implement a separate scheduler.
- Scheduling-only intake omits prices/payment selectors and creates zero-value
  reservations through the existing capacity/retry-safe writer without requesting
  a payment connection. New reservations retain an explicit scheduling-only
  snapshot so later edits remain payment-free. Existing offering prices, orders,
  reservations and payment evidence are not erased/repriced. Trial checkout is
  separate and unchanged. Roster hides payment metrics/column in this mode and
  labels its assigned teacher explicitly.
- Removed `family_management` from the local review configuration. Students
  navigation plus direct list/create/edit routes are disabled; underlying student
  records and regular lesson selection remain intact. No global module removal.
- Manual phone checking found and fixed a missing-price-summary initialization
  error in the shared reservation controls; explicit scheduling-only forms now
  skip quote requests but retain seat validation. Added a JavaScript regression
  test. Fixed recurrence unit wrapping without shrinking weekday tap targets.
- Final targeted results: **235 Python passed**, exit 0, with log/JUnit/revision/
  working-tree fingerprint in `test-results/trial-checkout-20261203-165055.*`;
  **54 JavaScript passed**, exit 0, in
  `test-results/scheduling-only-20261203-javascript.log` on that source snapshot.
  Covers forged pricing inputs, recurring validation/rollback, duplicate booking
  retries, preserved prices, disabled student writes, capacity/teacher conflicts,
  old checkout workflows, shared modal controls and retained paid quotes.
- Manual in-app Chromium: SBMC popup/recurrence/teacher filtering/roster at
  1440x1000 and 390x844; phone Add Reservation, seat cap, Cancel and direct Students
  404 checked. Plushie roster and creation/booking controls checked at desktop
  1280x720/1440x1000, tablet 768x1024 and 1024x768, phone 390x844. Verified the
  unchanged $65 + $7.15 tax = $72.15 quote and no page overflow at checked widths.
  No booking/customer writes or emails/payments sent during manual checks.
  Physical devices, virtual keyboards and printing remain unverified.
- Existing localhost:8002 reused. No migration needed for this increment, no full
  regression, push, deployment or production activation. Prior migration 0069 is
  still required for the earlier group-class capability. Only documentation was
  edited after the final targeted run; `git diff --check` passed.

### December 3: Compact Shared Calendar and Scheduling Edge Checks (Local Only)

- School calendars now use 24px half-hour rows on desktop, matching Plushie's
  48px hourly density. Short lesson/trial/class events use a single title line;
  trials retain their explicit label and classes retain occupied/capacity counts.
  Phone widths and coarse-pointer devices keep 48px half-hours for touch. The
  existing shared calendar/controller handles both; Plushie's defaults are unchanged.
- Moved Calendar/List into heading actions and reused the existing teacher/location
  filter form inside the shared calendar popover. List and invalid-filter screens
  retain the inline form. No new filtering, persistence or booking implementation.
  Guarded the shared save handler for calendars without a Hide empty control.
- Empty scheduled group classes already render as 0/N seats and reserve teacher
  time. Teacher availability is not a class or booking; do not generate placeholder
  lessons for every free slot. An optional availability display remains a possible
  follow-up, not implemented or activated here.
- Targeted verification: **199 Python passed**, with revision, working-tree
  fingerprint, log, JUnit report and exit status in
  `test-results/trial-checkout-20261203-161408.*`; **37 JavaScript passed**, exit 0,
  in `test-results/calendar-compact-20261203-javascript.log` on the same source
  fingerprint. Earlier run 161151 had two new-test setup/assertion errors, corrected.
  No full regression. `git diff --check` passed.
- Added coverage for concurrent last-seat bookings, trial payment holds and expiry,
  DST-invalid recurrence times, snapshot teacher gaps and cross-location travel,
  empty drafts versus drafts with bookings, late-series conflict atomicity, empty
  class filtering/cancellation, responsive density and unchanged workshop defaults.
- Manual checks: Chrome desktop 1837x996 and in-app Chromium 1440x900/390x844;
  teacher filtering, class roster, Calendar/List continuity, day/week/month, New
  menu, colors, overflow and 48px phone event targets. Plushie checked in in-app
  Chromium at 768x1024 and 1024x768, including New and Hide empty, plus its roster
  at 390x844. No console errors in the checked flow. Physical-device and printing
  checks were not performed. No bookings saved or messages/payments sent.
- Existing localhost:8002 refreshed. No migration, production configuration,
  deployment or live activation changes. Only this documentation changed after
  the final test run.

### December 3: Group-Class Capacity, Student Labels and Trial Contrast (Local Only)

- Student selectors no longer repeat an identical student/contact name. A different
  household contact is explicitly labeled `(contact: ...)`; stored names are unchanged.
  Trials now use dark teal/white, regular lessons retain light blue, and classes
  use the existing amber class style. Text labels remain alongside color.
- Reused Session.capacity, recurrence planning, locked writers, Reservation seats,
  pricing/ledger, capacity checks, calendar roster and inline reservation editor.
  Added optional Session teacher/service fields and immutable teacher-gap snapshots
  in additive migration `scheduling.0069_group_class_teacher` (depends on 0068).
  Migration creates no samples and enables no school. Applied to local preview only.
- Explicit `group_lessons` capability requires lessons/workshops/reservations.
  Published or actively booked classes block private/trial/visit teacher time across
  rooms; teacher gaps, travel, availability and time off are checked. Existing
  booking history cannot silently change or remove teacher/service assignments.
  Teacher choices reuse the qualified-teacher picker; calendar filtering includes
  assigned classes. One class is one event with a booked/capacity count.
- Inventory-free group bookings reuse staff workshop intake, without requiring
  design choices. Existing catalog/custom-choice workflows retain their checks.
  SBMC review navigation exposes reservations and checkout; calendar class clicks
  open the existing roster dialog. Shared calendar scripts now have one include.
  No production configuration or database changed; Plushie group capability stays off.
- Activation is operator-controlled: after migrations and explicit hosted approval,
  `prepare_school_review --school south-bay-music-review --admin-username
  sbmc_review_admin --enable-group-classes`. Command is guarded against production,
  unsafe delivery/payment settings and foreign owners; supports dry run and retries.
  It preserves existing templates and schedules and sends no messages. Hosted
  activation and production promotion remain pending, not implied by a main push.
- Local UI example: Violin ensemble, Emily Moore, Dec 7 2026 5-5:30 PM PST,
  capacity four, one fictional Avery Morgan reservation at an illustrative $30.
  No external payment or message. Example was created through UI, not a migration.
  These are reservation contacts/participants, not linked LessonStudent enrollment
  or attendance. Student-level conflicts and automatic term/cohort enrollment are
  not implemented; do not claim those as part of this capacity feature.
- Final targeted verification: **387 Python passed** in
  `test-results/trial-checkout-20261203-160321.*`, plus **14 activation/branding
  checks passed** in `test-results/trial-checkout-20261203-160533.*`.
  Both record revision, working-tree fingerprint, output and exit status. **37 JS
  passed** in `test-results/group-class-20261203-final-javascript.log`.
  Migration consistency check and `git diff --check` passed. No full regression.
- Manual in-app Chromium: desktop 1440x900/1280x720 and phone 390x844 for student
  labels, qualified teachers, class creation, booking save, 1/4 calendar count,
  roster and distinct colors. Plushie calendar/actions/session forms checked on
  desktop/phone, tablet portrait 768x1024 and landscape 1024x768; shared roster
  rechecked after final script changes. No physical-device or actual print test.
  Documentation-only updates follow the final test runs. Existing localhost:8002
  refreshed; no push, deployment or live activation.

### December 3: Lesson Teacher Filtering and Trial Colors (Local Only)

- Schedule lessons now filters the existing Teacher select by the selected lesson
  type, using existing teacher/service assignments. Changing lesson type clears
  an incompatible selection; compatible selections survive validation responses.
  The picker starts disabled until a type is selected and has an empty-result
  state. Server validation still rejects forged, inactive and foreign selections.
  Assignments are prefetched; rendering does not add per-teacher queries.
- Shared calendar uses a semantic trial style (teal) while regular lessons remain
  blue. Trial text labels remain and the school legend includes Trial lesson when
  trial booking is available. Shared CSS variables own trial background/border/text
  colors; no customer-name branches or per-school calendar copies. Plushie's
  occupancy/party/camp styles, actions and legend are unchanged.
- Final targeted run: **134 Python passed**, recorded revision/tree fingerprint,
  status and output at `test-results/trial-checkout-20261203-153627.*`;
  **29 JavaScript passed** (lesson_fields and booking_calendar). Initial Python
  run had one error in the new test fixture (`name` instead of `display_name`),
  corrected before the final pass. No full regression run.
- Manual in-app Chromium at 1280x800 and 390x844: Piano/Violin/Cello teacher choices,
  incompatible reset, selected-value preservation after invalid preview, blue vs
  teal event rendering, labels/legend and page bounds. Plushie calendar colors and
  menus checked on desktop/phone and 768x1024/1024x768 tablet emulation. No bookings
  saved, messages sent, payments or production changes. Physical devices untested.
- Existing localhost:8002 refreshed. No migrations, push or live activation.
- Proposed next step, not implemented: share the trial calendar/time-picker UI
  for regular scheduling, while retaining `plan_series`, preview tokens and the
  locked `create_series` writer. Selecting an available first date must not imply
  that every recurring date is available; keep the complete series conflict and
  closure review before confirmation. Do not route regular lessons through trial
  payment/booking-offer rules just to reuse the screen.

### December 3: Weekday Availability and Trial Examples (Local Only)

- Staff availability in the simplified school workspace now reuses Plushie's
  weekday selector and session-fields controller: select weekdays, enter separate
  start/end hours for each, and set explicit Starts on/Ends on dates. Existing
  single-window records, closures, booking horizon and teacher self-service remain.
  Editing an existing row changes that weekday from a future effective date; it
  does not silently update all other weekdays or rewrite historical availability.
- Reused the existing profile lock, scoped forms, optimistic edit checks, audit
  and future-window writer. Weekday batches are atomic; overlaps/invalid ranges
  reject the whole batch. Changes cannot strand scheduled lessons or unexpired
  checkout holds. No schema change or separate scheduling engine.
- Complex hours editors open outside the scrolling table, including on desktop,
  so resizing an open editor to phone width does not clip its fields/actions.
  Other inline editors retain their existing placement behavior.
- Removed Availability from the school calendar's New menu: it opened setup, not
  a new event. Teachers & availability remains the setup entry. Plushie's New
  Session/Reservation menu and session writers are unchanged.
- Existing trial booking records now produce explicit Trial lesson calendar
  labels (also accessible names). Added opt-in `prepare_school_review --with-trials`
  using configured fictional contacts and the existing booking service, not direct
  fabricated calendar events. Dry-run/production refusal/repeatability tested.
  Local SBMC review now has Nora Ellis (Dec 7), Leo Bennett (Dec 8), and Maya Chen
  (Dec 10), each at 4 PM alongside existing regular lessons. No payment collected
  or customer email sent; quoted demo orders remain unpaid. Hosted data pending.
- Group classes remain pending: reuse one capacity-bearing session and its
  reservation roster, not overlapping private lessons. SBMC's teacher assignment,
  teacher-filter visibility and shared teacher-conflict checks need integration
  before enabling that workflow. Current SBMC review remains lessons-only.
- Final targeted run: **276 Python passed**, durable log/status/revision/tree
  fingerprint in `test-results/trial-checkout-20261203-151759.*`; **49 JavaScript
  passed** across session_fields/inline_editor/booking_calendar/calendar_editor.
  `git diff --check` passed. No full regression started; previous run stays stopped.
- Manual in-app Chromium: SBMC desktop 1280x800 and phone 390x844, weekday toggles,
  independent hours, required/end-date errors with values retained, existing-hour
  edit, Cancel, resize bounds, calendar labels/New choices and trial details.
  Plushie recurring/single-session toggle and weekday controls checked on desktop,
  phone, 768x1024 and 1024x768; actions remain reachable. No manual booking saved.
  Physical devices/virtual keyboards and printing remain unverified.
- Existing localhost:8002 refreshed. No production data/configuration edits, push,
  hosted seeding or live activation. New sample data is confined to isolated review.

### December 3: Shared Booking and School Calendar (Local Only)

- Plushie and the opt-in school Schedule now include the same calendar surface,
  stylesheet and controller. Removed the separate school-calendar controller.
  Reused the existing event-calendar library, booking editor/detail dialogs and
  school agenda services; no duplicate booking or availability engine added.
- Labels come from validated `scheduling.calendar.labels` configuration. Existing
  capabilities and permissions independently control actions, filters and legend.
  School lessons retain teacher filters and existing detail/booking destinations;
  no party actions, capacity counts or workshop editing are exposed for lessons.
  Plushie's resource-day, grouping, filters, summaries and protected writers remain.
- Added a bounded, private/read-only school event refresh endpoint using existing
  school/environment/location access checks. Tested foreign teacher rejection,
  restricted locations, inactive membership, no per-event query growth, stale
  browser responses and capability-off behavior. Calendar/List preserve filters.
- Removed the redundant Date input only from valid Calendar view; shared calendar
  navigation owns the date. List and invalid-date recovery retain their input.
- Final targeted run: **175 Python passed** in
  `test-results/trial-checkout-20261203-145858.*` (revision, working-tree fingerprint,
  durable output and exit status retained); **35 JavaScript passed** across
  booking_calendar/calendar_editor. A preceding retry failed to connect to the
  local test database due to execution restrictions, then passed with local DB
  access. No full regression started; the earlier full run remains stopped.
- Manual in-app Chromium: desktop 1280x720, phone 390x844 for both configurations;
  Plushie additionally 768x1024 and 1024x768. Checked date/range navigation,
  teacher/workshop filters, New menus, lesson details/return, List continuity,
  session details and session/reservation editors. No bookings saved or messages
  sent. No page-width overflow in checked phone layouts; toolbar targets 44px.
  Physical tablet/phone, virtual-keyboard behavior and printing remain unverified.
- Teacher availability editor is unchanged. Next scoped increment: reuse the
  recurring-session weekday/time interaction for working-hour ranges and an
  explicit effective period, preserving existing availability and closure rules.
  Availability must not create workshop sessions or fictitious reservations.
- Existing localhost:8002 reloaded for review. No migrations, live configuration
  changes, production writes, push or activation in this increment.

### December 3: Consolidated School Booking Action (Local Only)

- Schedule retains Teachers & availability within Scheduling and combines the
  existing recurring/trial destinations into Add booking. Uses the existing
  action-menu pattern; extracted its outside-click/Escape behavior for shared
  use without changing reservation workflows. Existing capabilities and edit
  permissions govern the menu. No new booking service or configuration change.
- Phone inspection caught a left-clipped dropdown; scoped school-toolbar styling
  now anchors it within the page and keeps menu targets at least 44px high.
- Students remains unchanged pending a product decision. It exposes existing
  lesson student/contact records through family_management, not an integrated
  enrollment directory. Do not delete these records or disable dependencies as
  a cosmetic cleanup. Follow-up: agree on shared student identity and avoid a
  second independently maintained directory.
- Manual in-app Chromium: desktop 1280x720 and phone 390x844, menu opening,
  outside-click/Escape dismissal, keyboard opening, dropdown bounds and both
  existing booking destinations. No booking created. Physical devices untested.
- 18 JavaScript tests passed, including reservation workspace behavior. Final
  focused Python run: 114 passed in `test-results/trial-checkout-20261203-142349.*`.
  Earlier runs caught an obsolete Programs back-link expectation and then an
  incorrect template assertion; the test now checks the shared Settings shell.
  Full regression remains stopped. No push or production activation.

### December 3: Calendar-First School Schedule (Local Only)

- The opt-in school Schedule opens in Calendar/week when the existing calendar
  capability is enabled. Explicit List selection and reset/filter behavior remain
  available; disabled calendars retain List. Booking-workspace defaults unchanged.
- Header action reorganization was deferred here; the subsequent entry above
  records the approved combined booking menu, retaining teacher setup access.
- 71 targeted school-calendar/workspace tests passed in
  `test-results/trial-checkout-20261203-141425.*`; three calendar JavaScript tests
  passed. Updated one existing agenda test to request List explicitly.
- Manual Chromium in-app desktop 1280x720 and phone 390x844: default Calendar,
  explicit List, List reset, day navigation and page bounds. No booking/data edits.
  Physical devices remain unverified. Full regression remains stopped. No push.

### December 3: Shared Settings Team UI and Trial Confirmation (Local Only)

- Stopped `test-results/full-regression-20261203-trial-resume/` at the owner's
  request before editing. Application/migration workers exited on SIGTERM;
  the recorded interrupted run is not a pass. No replacement full run started.
- Enrollment Settings now reuses Plushie's compact Team table and member/add
  dialogs instead of its legacy inline editor. Existing enrollment roles,
  endpoints, validation and authorization remain; location permissions still
  appear only for booking teams. Role changes now require Save role explicitly.
  Shared styles own headings, tabs, controls, dialog close buttons and table
  typography. Common tabs read Email settings and Team Access.
- Broadcast tag chips now match the recipient chip's 44px height, retaining
  accessible removal controls. Trial payment/confirmation reuses the public
  booking theme with a readable student/instrument/teacher/date/payment summary.
  Pending, expired and payment-review states retain truthful status messages.
- Targeted Settings, Team, Broadcast and trial-checkout checks: 195 Python tests
  passed on final code (`test-results/trial-checkout-20261203-135959.*`); 10 Team/Broadcast
  JavaScript tests passed. No production configuration, templates, permissions,
  accounts or payment data changed. No push or live activation.
- Manual Chromium in-app checks: desktop 1440x1000, phone 390x844; shared Plushie
  Team/dialogs additionally at 768x1024 and 1024x768. Checked navigation, add/edit
  dialog reachability, shared typography, tag removal and equal chip heights.
  Confirmation states were rendered template fixtures, not completed Stripe
  payments; temporary preview routes removed. Physical devices and real Stripe
  test checkout remain pending. Existing localhost port 8002 reused.

### December 3: Trial Form Return Navigation and Copy (Local Only)

- Removed the inherited authority checkbox and generic cancellation line from
  demo-intake time selection. Contact validation still runs server-side; existing
  non-intake/staff booking requirements are unchanged. No implied consent stored.
- Public teacher/time screens show the configured location name, but no fictional
  room numbers. Studio 1-6 are internal review seed records, not verified SBMC
  rooms; capacity records remain intact. No production configuration/data changes.
- Change instrument/details restores name, email, phone, age and instrument from
  the same browser's unexpired intake, including named forms. Fresh form visits
  stay blank. Resume responses are private/no-store; cross-browser and expired
  references cannot retrieve details. Editing requires CSRF validation.
- Resume updates the authorized, unbooked inquiry through the shared lead service
  rather than matching by email or duplicating a lead. Converted/booked inquiries
  are not overwritten. Normal lead creation semantics remain unchanged.
- Final targeted evidence: **170 passed** in
  `test-results/trial-checkout-20261203-134658.*`, including protected edits,
  stale/cross-browser form recovery, legacy inquiry variants and checkout tests.
  `git diff --check` passed. Desktop 1440x1000 and phone 390x844 checked in the
  Chromium in-app browser: preserved fields, changed instrument/teacher list,
  removed room/checkbox/copy, no overflow, and checkout credential guard.
  Temporary local test inquiries/intakes removed; no booking/payment created.
- Owner-requested full regression launch follows final documentation at
  `test-results/full-regression-20261203-trial-resume/`, using the standard
  detached runner and bounded sleep prevention. **Stopped at owner's request**
  before the following Settings work; not a passing run. No push or live activation.

### December 3: Calendar-First Trial Time Selection (Local Only)

- Replaced the demo intake's date-link list with a Calendly-style lesson summary,
  inline month calendar and time list. Phone layout stacks the calendar above
  two-column time choices. Retains each school's existing branding.
- Reuses bundled Flatpickr and calendar styles, TrialAvailability's single
  inventory snapshot, existing contact/authority form, signed quotes and checkout.
  Calendar discovery now includes the full configured horizon for this intake
  only, with no additional per-day database queries. Staff/family and non-intake
  screens retain their existing layout. No schema/configuration changes.
- **99 targeted tests passed** on final source in
  `test-results/trial-checkout-20261203-133241.*` (revision, fingerprint, log,
  exit status, JUnit). Includes legacy appointments, availability/invalid dates,
  demo intake isolation and checkout/concurrency tests. No full regression.
- Manual Chrome desktop 1440x1000 and phone 390x844 CSS pixels: month navigation,
  available/disabled dates, keyboard Enter selection, time radios, authority,
  error visibility and missing-checkout guard. No horizontal overflow; calendar
  days are 44px high and time choices 46px. Physical-device checks pending.
- Temporary local inquiry/intake removed; no booking/payment created. Live SBMC
  MakeMusic flow and all production settings unchanged. Nothing pushed. Real
  Stripe test checkout still awaits configured hosted demo verification.

### December 3: Demo Trial Intake and Sandbox Checkout (Local Only)

- Connected the isolated SBMC review inquiry to matching instrument teachers,
  their available times and the shared checkout UI/services. Contact details
  carry forward without re-entry; the public steps reuse the existing form theme.
- Explicit demo-only workflow flag, tenant/environment checks and Stripe test
  account binding. Live SBMC MakeMusic, templates, payments and defaults unchanged.
  No customer-slug branches and no fabricated workshop reservations.
- Held lessons reserve shared teacher/room capacity. Verified payment confirms;
  provider uncertainty retains the hold and attempt identity; verified expiry
  releases capacity. Late conflicting payment retains ledger evidence for review.
- Additive `scheduling.0068_demo_trial_checkout` applied locally. Review setup
  adds eight offers from existing teacher/services; preserves edited offers and
  existing templates/preferences/schedules. Hosted setup is an explicit operator
  action, not an automatic copy of localhost data. See the SBMC plan.
- Actual Stripe sandbox checkout remains **pending hosted demo verification**:
  local credentials are absent. Owner approved completing code and controlled
  payment-response tests now, then checking real checkout after an approved push.
- Manual Chrome desktop 1440x1000 and phone 390x844 CSS pixels: inquiry,
  instrument-filtered teachers, date/time selection, contact carry-forward,
  embedded-mode handoff and missing-provider guard. No horizontal overflow;
  primary controls are at least 44px. Physical devices/virtual keyboards and
  hosted cross-site embedding remain pending. No real email or payment sent.
- **443 targeted tests passed** in `test-results/trial-checkout-20261203-131232.*`
  (revision, source fingerprint, logs, exit status and JUnit). Covers provider
  evidence validation, duplicate/racing requests, expiry/recovery, missing or
  unsafe credentials, cross-instrument/browser isolation, family previews,
  existing booking checkout, inquiry variants and shared room capacity. Model
  migration check and `git diff --check` passed. No full regression was run.
- Payment/confirmed/review/expired layouts were additionally inspected with
  rendered test fixtures on the same local preview, not provider transactions.
  Temporary fixture routes and the two local UI-test inquiries were removed;
  no booking/payment data was created by those visual checks. No push or
  hosted/production write performed.

### December 3: Simplified Branding and Shared Settings Cleanup (Local Only)

- Staff branding now exposes business name, brand color, sign-off and Base
  color/White background. Removed font/text/button/logo controls without deleting
  saved preset values. White does not replace the saved base color. Empty Custom
  Fields groups are hidden inside Insert Fields; populated groups remain.
- Reused shared email form, preview/test/event rendering and Settings shell.
  Corrected email-tab typography, legacy Team control resets, phone overflow in
  Team and Forms, and section alignment. No tenant-specific presentation code.
- Removed visible Review Demo/Sample prefixes from the isolated SBMC configuration
  and local records. Existing template subjects/bodies were preserved exactly;
  all other local schools/templates were checked unchanged. Internal isolated slug,
  account and demo-only/payment/email safeguards remain intentionally in place.
- Additive migration `core.0085_email_background_enabled` defaults to preserving
  existing background behavior, including older app processes. Applied locally.
  Hosted review provisioning/branding remains an explicit operator step; pushing
  code does not copy local DB values. No live templates/settings were copied,
  overwritten or activated. See the SBMC plan for the migration/setup sequence.
- Final targeted evidence: **359 Python + 21 JavaScript tests passed** in
  `test-results/sbmc-simple-settings-20261203-122156.*`, with revision, working-tree
  fingerprint, log, exit status and JUnit. Tests cover preset validation, removed
  field tampering, base/white preview/save, render consistency, tenant isolation,
  shared settings and existing template preservation. No full regression requested.
- Manual Chrome: SBMC Settings sections at desktop 1440x1000 and phone 390x844;
  branding preview/base-white save/restore, template selection and merge fields.
  Team and Forms phone clipping was found and corrected, then rechecked. Tables
  scroll internally. Plushie's own branding screen checked at 767x1024 and
  1024x767 CSS pixels (browser zoom rounding); blue preview worked and reload
  restored saved pink, without saving changes. Physical devices, mobile virtual
  keyboards and actual mailbox delivery/font support remain unverified.
- At this earlier checkpoint trial checkout was not wired. The subsequent
  demo-only implementation and remaining hosted verification are tracked above.
- No push, hosted write or production promotion performed.

### December 3: SBMC Review Branding and Teacher Schedules (Local Only)

- Enabled branded email and staff scheduling only in `south-bay-music-review`.
  Three sample templates were explicitly requested instead of copying Emily's
  production templates. No hosted writes, production reads, push or activation.
- Shared email form/rendering now supports allowlisted fonts, background/text/
  accent colors and optional HTTPS logos. Defaults preserve legacy appearance;
  capability availability does not activate branding on existing schools.
  Preview, test and event rendering share settings. Additive migration 0084
  includes database defaults for older app processes during deployment.
- Reused existing scheduling models, teacher/availability forms, series planning
  and creation. Generic YAML fixture support supplies six public faculty names,
  fictional availability, 12 sample series and 48 occurrences. No teacher logins,
  public self-booking, automatic notifications or payment activation.
- `prepare_school_review` is dry-run capable, production-blocked, and preserves
  existing templates/preferences/schedules. Other local schools and existing
  template/profile records were checked unchanged after setup. Hosted setup is
  documented in `docs/sbmc-tags-and-trial-demo-plan.md`; not executed yet.
- **286 Python + 21 JavaScript targeted tests passed**. Final evidence:
  `test-results/sbmc-branding-schedule-20261203-112027.*` (revision, fingerprint,
  exit status, logs and JUnit). Initial failures caught the single booking-host
  constraint and missing database defaults; both were fixed before this rerun.
  `git diff --check` passed; migration generation reported no model changes.
- Manual Chrome desktop 1440x1000 and phone emulation 390x844: sample template
  selection, branding off/on, live heading-font preview, branding save, captured
  test delivery, teacher filter, calendar navigation, teacher edit/save and
  availability access. Shared branding also inspected at 767x1024 and 1024x767
  CSS pixels (browser zoom rounding). No document overflow. Mobile tables scroll
  internally and newly opened editors appear outside the scrollable table.
  Existing desktop inline editors do not relocate if the viewport is resized
  while already open; close/reopen uses the mobile placement. This pre-existing
  resize limitation is not resolved in this increment.
- No full regression requested. Physical-device, Plushie's own tablet workspace
  and actual mailbox font/rendering verification remain pending; local delivery
  is captured only. No claim of end-to-end hosted SMTP verification.

### December 3: Isolated SBMC Tags/Broadcast Review (Local Only)

- Prepared `south-bay-music-review` using the shared enrollment admin, Tags and
  Broadcast implementation. Local review account: `sbmc_review_admin`. Existing
  live SBMC YAML, school settings, memberships, trial redirect and delivery are
  unchanged. No hosted writes, push or production activation.
- Reused the configured-school fixture builder and hosted provision/seed commands.
  School-specific fixture fields now come from YAML; Brigitte's former defaults
  were moved into her configuration without changing their values. Review-only
  provisioning is explicitly blocked on production. The old `seed_sbmc_demo`
  command was not used because it targets the live `south-bay-music` slug.
- Created 24 fictional applications and 24 inquiries with safe sample addresses,
  four instrument programs and no default tags. Scheduling, automatic emails and
  payments remain off. Local email delivery is captured, not externally sent.
- Fixed a real UI dependency found during review: tagged schools without scheduling
  now load the existing icon library, so recipient exclusion x icons render.
  Corrected an order-dependent audience test without changing legacy send ordering.
- **194 Python + 21 JavaScript targeted tests passed**. Evidence:
  `test-results/broadcast-controls-20261203-110255.*` records revision, fingerprint,
  completion status, JUnit and log. Earlier attempts recorded a test-order failure
  and a local database permission error; the final rerun passed. No full regression.
- Manual Chrome desktop 1440x1000 and phone emulation 390x844: detail tag creation
  and removal, Settings tag search, tagged audience/contact identity, exclusions,
  student suggestions and re-addition. No document overflow; exclusion tap target
  is 44px and its icon is visible. Temporary tag removed; no external email sent.
  Physical-device checks and hosted demo acceptance remain pending. Automated
  targeted checks cover send deduplication, protected delivery and resend review.

### December 3: Simpler Broadcast Recipient List (Local Only)

- Removed Find included recipients, its filtering API behavior, and the excluded
  count/Undo exclusions row. Kept recipient bubbles, address-level x exclusions,
  contact suggestions, final preview and duplicate-send protection. An explicit
  addition can include that address again; filter refreshes do not undo exclusions.
- Shared implementation remains capability-gated. Read-only local configuration
  check confirms only Enrollment Request Demo has student tags enabled; no hosted
  flag changes, push, deployment or new demo tenant provisioning in this change.
- Documented the SBMC review-demo, Enrollment Request showcase, Plushie go-live
  and potential Brigitte production plan in `docs/demo-production-separation.md`.
  Demo review, production code promotion and school activation are distinct steps.
- **138 Python + 21 JavaScript targeted tests passed** for this increment.
  Evidence: `test-results/broadcast-controls-20261203-103728.*` includes revision,
  working-tree fingerprint, logs, JUnit and completion status. No full regression.
- Manual Chrome desktop 1440x1000 and phone emulation 390x844: removed controls
  and their empty space are absent; x exclusions update the count; student-name
  suggestions and additions still work without restoring previously excluded
  addresses. No document overflow; exclusion targets remain 44px. No test email
  sent or database records created. Physical-device checks remain unperformed.

### December 3: Broadcast Recipient Editing and Resend Review (Local Only)

- Recipient bubbles have address-level exclusions and Undo exclusions. Search
  suggests this school's students/contacts; staff can also enter a full email.
  Exclusions apply after filters/additions, including shared family addresses.
  The final preview and sending reuse the same deduplicated audience builder.
- Sent adds View email and Resend. Resend opens a new draft with the original
  recipient/merge-data snapshot and message for review, never an immediate send.
  Staff can edit that draft and its recipients; the original history is unchanged.
  Unresolved delivery states cannot be resent. Edited and resent audiences reuse
  the existing protected-send identity and signed preview check.
- Reuse: extracted the booking email preview into `shared/email_preview.html`,
  keeping its booking wrapper/callers intact. Broadcast detail uses the existing
  communication layout and school's admin theme. The Broadcast audience, history,
  renderer and sender remain authoritative; booking queue/retry rules are not
  copied into a competing Broadcast delivery service. Historical previews rebuild
  the saved message/merge data with current branding, not an archived HTML image.
- Availability uses the existing default-off `student_tags_enabled` capability
  plus Broadcast/editor permissions. No live flags, SMTP settings or client
  preferences changed. Migration `0083_broadcast_manual_recipient` adds a source
  choice only and follows `0082`; applied to the existing local preview DB only.
- Verification: **138 Python + 21 JavaScript targeted tests passed**. Evidence:
  `test-results/broadcast-controls-20261203-101115.*` includes command, revision,
  working-tree fingerprint, JUnit, log and completion status. No full regression.
- Manual Chrome desktop 1440x1000 and phone emulation 390x844: exclusions,
  student lookup, additional email, final three-address preview, local captured
  send, personalized history and resend reopening without a second send.
  Also verified incomplete search blocks preview, complete email commits on
  Preview, and no desktop history overflow. No external email was delivered.
  Physical-device/keyboard checks remain pending. The local demo account cannot
  access Plushie's settings; its preview extraction is covered by targeted tests,
  but a fresh Plushie tablet UI check remains pending before release.
- SBMC production read-only check on December 3 showed Sent 0 / no broadcasts.
  This is not evidence that individual emails/templates are unused. No production
  writes, push or deployment. Removed only this run's local captured test message
  and its draft; existing sample records and tag assignments remain unchanged.

### December 2: Archived Tag Disclosure and Settings Alignment (Local Only)

- Restored Archived tags as a native expandable section, collapsed by default.
  Matching searches and management errors expand it so Restore/corrections remain
  discoverable. Clearing search returns it to collapsed. Active and archived rows
  reuse the same row partial, existing pagination, permissions and save actions.
- Tags now reuses the surrounding General panels' card style and 24px inset.
  Removed the header divider and aligned heading, combined field and rows; styles
  are scoped to this section. No shared settings rules or delivery behavior changed.
- **177 Python + 16 JavaScript targeted tests passed**; evidence with revision,
  fingerprint, JUnit, log and exit status: `test-results/tag-combined-20261202-231341.*`.
- Manual Chrome desktop 1440x1000 and phone emulation 390x844: collapsed/expanded
  archive, keyboard/tap activation, archive search and clearing. Heading/input
  align with adjacent sections; zero header border, 44px disclosure target and no
  phone document overflow. Physical-device checks not performed.
- No sample-data changes, migrations, feature activation, full regression, push
  or deployment. SBMC/Plushie settings unchanged; previous activation gates apply.

### December 2: Combined Settings Tag Search and Add (Local Only)

- Settings -> General -> Tags now has one Search or add tag field. Typing searches
  active and archived definitions across all pages. Add appears only for a valid
  new name; Enter creates an unmatched name, while partial matches remain a search.
  Exact archived matches offer Restore rather than a duplicate or silent restore.
- Reuses the existing tag validation, scoped management service, signed update
  forms, CSRF protection, permissions and paginated result rows. Read-only live
  lookup uses the same settings context; stale responses cannot enable an old Add
  action. Existing student assignment controls and email delivery are unchanged.
- Final targeted checks: **169 Python + 16 JavaScript tests passed**, including
  archived matches beyond page one, permissions, stale lookup and repeated submit.
  Evidence: `test-results/tag-combined-20261202-222631.*` (revision, fingerprint,
  log, JUnit and exit status). An earlier rerun was blocked from local PostgreSQL;
  the final run completed with local database access. No full regression run.
- Manual Chrome desktop 1440x1000 and phone emulation 390x844: live search, Enter
  create, exact/partial matches, archive/restore and clear. Corrected shared button
  styles overriding hidden controls. No phone document overflow; input is 16px
  and essential controls are 44px high. Physical-device keyboard checks pending.
- Removed only the temporary unassigned local test tag. Existing tags and archived
  state preserved. No migrations, feature activation, push or deployment in this
  increment; the tag activation gates below still apply.

### December 2: Tag Volume and Tagged Broadcast Send Protection (Local Only)

- Duplicate create now says "Already in your tags" and narrows the management
  list to the existing definition. Archived duplicate shows "Archived tag. Restore
  it below" and Restore; neither creates a duplicate nor silently reactivates it.
  Settings search includes active and archived definitions, normalizes names and
  paginates at 25. Assignment/filter/Broadcast search excludes archives; an already
  assigned archived label remains removable on that application's detail page.
- Submissions shows two assigned labels plus a +N more button opening the existing
  dialog pattern. No row expansion or clipped table popover. Broadcast now has a
  fixed-height searchable tag list; searching does not discard checked tags.
- Tagged sends reserve a unique send identity and immutable recipient snapshot
  before SMTP. Concurrent requests and stale-session replays cannot start a second
  sender. Per-recipient results persist incrementally. Connection errors/interrupts
  retain "Delivery unconfirmed" and untouched rows remain "Not attempted"; no
  automatic retry. History warns staff to check delivery logs before another copy.
  Deliberately composing a new broadcast creates a distinct send identity.
- Reuses the existing audience builder, renderer, delivery service, messages,
  recipient/history models, permissions and audit log. This protection applies
  only to tagged sends behind the existing default-off capability. Legacy untagged
  delivery behavior, addresses, CC/BCC and email formatting remain unchanged.
  SMTP acknowledgment is not an inbox-delivery guarantee or exactly-once delivery.
- Additive migration `core.0082_broadcast_send_protection` follows 0081 and 0080.
  Existing history retains counts/recipients and defaults to complete with no send
  key. No seed data or capability changes; applied only to the local preview DB.
- Final targeted results: **244 application tests + 3 migration tests + 11 picker
  tests passed**. Durable logs, JUnit, revision/fingerprint and exit status:
  `test-results/tag-readiness-20261202-221145.*`. Includes simultaneous PostgreSQL
  requests, stale sessions, worker interruption, post-SMTP outcome-write failure,
  partial delivery, audit rollback, tenant/user isolation, disabled features,
  existing untagged Broadcast and enrollment/booking email settings. No model drift.
- Manual Chrome 1440x1000 desktop and 390x844 phone emulation: 100 school tags,
  paging/search/archive restore, duplicate guidance, compact rows/dialogs, retained
  searched selections, excluded archived choices, exact recipient/message preview,
  and one captured local send for two overlapping tags. No document overflow;
  essential controls remain reachable. Fixed a stale stylesheet-version issue and
  rechecked final UI. Temporary tags/assignments/captured history removed; owner data
  preserved, including the owner's archived-tag state. No external email delivery.
- Local SBMC and Plushie have tags disabled; their flags were not changed.
  No full regression, push, hosted deployment or production activation performed.

#### Tag Activation Gates

- Local implementation and targeted checks: complete for first-release tagging.
- Hosted demo acceptance: pending an approved push/CI/deployment, migrations and
  desktop/phone walkthrough on the exact deployed revision. Only use an approved
  controlled inbox for the SMTP delivery check; local capture does not certify it.
- Production release: pending owner approval and review of all other changes in
  this dirty working tree/intervening revisions. Do not promote the whole batch
  based solely on these tag tests. Follow demo-production separation procedures.
- Activation is a separate scoped operator change; keep SBMC/Plushie defaults
  unchanged until approved. Verify backup/migration/rollback readiness; do not drop
  tag or delivery-evidence tables to roll back a capability.
- Annual student linking/carry-forward is deferred, not promised: tags currently
  belong to application records. Legacy untagged retry hardening, automatic groups
  and Lead tagging are outside this increment.

### December 2: Settings Tag Management (Local Only)

- Settings -> General -> Tags reuses school-owned tags, the shared settings
  layout, editor permissions, capability gate and audit service. Add, rename,
  archive and restore do not change student assignments or enable any capability.
  No default tags or customer-specific logic added.
- Archived tags retain existing assignments (visible and individually removable),
  but disappear from new assignment, bulk, list-filter and Broadcast choices.
  Stale archived filters/previews fail closed rather than widening the audience.
  Restore makes the same tag available again; sent snapshots remain unchanged.
  Signed versions reject stale management edits; school locking coordinates
  management with individual/bulk assignments. Duplicate names include archives.
- Additive migration `core.0081_student_tag_archive` depends on `0080_student_tags`.
  Applied only to the existing local preview database. Demo/prod migration remains
  part of approved release; neither environment nor SBMC/Plushie flags changed.
- Final targeted run: **233 application tests, 2 migration tests and 11 picker
  tests passed**. Log, JUnit, revision/working-tree fingerprint and exit status:
  `test-results/tag-settings-20261202-214717.*`. Earlier failure exposed retention
  of already-assigned archived tags during detail edits; fixed and rerun.
  No model drift reported by `makemigrations --check --dry-run`.
- Chrome desktop 1440x1000 and phone emulation 390x844 CSS pixels: add, rename,
  archive, restore, duplicate-name inline validation, preserved assignments,
  archived Broadcast choice exclusion and individual removal. No page overflow;
  management controls have 44px targets. Physical phone/virtual keyboard untested.
  Removed only the temporary local test tag and restored its test assignment;
  existing tags/assignments retained. No mail sent.
- No full regression, push or deployment. Cross-year linking, concurrent Broadcast
  retry protection and live release approval remain separate pending work.

### December 2: Broadcast Identity and Settings Navigation (Local Only)

- Broadcast previously displayed the destination contact name, preferring parent
  or guardian fields, without showing the address. Recipient lists now show the
  email, contact and matching student names separately. Preview To includes the
  address; its selector uses the unique destination email. Broadcast merge-field
  labels now correctly describe contact names. Existing address selection,
  deduplication, personalization and delivery are unchanged.
- Forms remains available for existing program controls or configured editable
  form content, including SBMC. Empty Forms tabs are hidden; old empty-tab URLs
  fall back to General. No configuration, public form or override was removed.
- Programs reuses the shared Settings heading/navigation and its existing content,
  records, links, location filtering and permission checks. Scheduling-only staff
  retain their authorized workspace; school editors do not gain owner controls.
  No new settings implementation, migration or school-specific branch.
- Final targeted run: **187 passed**. Log, JUnit, revision/working-tree fingerprint
  and exit status: `test-results/recipient-settings-20261202-153137.*`.
  Earlier run found one stale assertion for the previously approved side-by-side
  Leads actions; corrected without changing the stylesheet or reverting that UI.
- Manual Chrome desktop 1440x1000 and phone emulation 390x844 CSS pixels: same-parent
  different-student recipient identities, preview recipient switching, matching
  Settings heading/tab measurements, active tabs, Programs edit/cancel return,
  horizontally contained phone tables and navigation. Fixed preview selector
  clipping found during phone checks. Physical devices/virtual keyboard untested.
  No mail sent; temporary local preview draft removed, user tag assignments kept.
- Local only; no push, full regression, deployment or live SBMC/Plushie setting
  changes. Existing live-activation/retry review requirements still apply.

### December 2: Submissions Tag Filtering and Bulk Assignment (Local Only)

- Reuses the existing selection bar, tag checkbox/search picker, school-owned
  definitions, capability/editor permissions and audit service. Filter matches
  any selected tag once, combines with existing filters and survives search,
  sorting and CSV/profile exports. Invalid/foreign/disabled tag filters fail
  closed; the list provides a clear-filter recovery link.
- Add tags / Remove tags operate only on explicitly selected visible submissions
  (maximum 200), preserving unrelated assignments. School lock matches individual
  edits; invalid mixed-school selections and audit failures roll back the batch.
  Duplicate requests/IDs are harmless. No tag creation/defaults, schema change,
  customer notification, annual student linking or rename/archive added here.
- List choices are fetched once for both pickers; row tags use one prefetch.
  Bulk audit records retain actor, before/after, object and environment without
  repeated school lookups; other audit callers retain existing inference.
- Targeted Python suite: 166 passing tests; picker JavaScript: 11 passing tests.
  Durable logs, JUnit, revision/fingerprint and exit statuses:
  `test-results/submission-tag-actions-20261202-*` (latest completed run is the
  final result; earlier failed iterations are retained). No full regression.
- Chrome desktop 1440x1000 and phone emulation 390x844 CSS pixels: filtering,
  retained sort/export parameters, bulk add/remove, preserved unrelated tags,
  cancellation/Escape, empty-selection validation and existing detail picker.
  No document overflow; row selection, tag choices and filter removal have 44px
  targets. Physical phone/virtual-keyboard verification remains unperformed.
  Temporary Casey/Quinn assignments restored; owner tags/Rowan assignments retained.
- Still local/unpushed. No live SBMC/Plushie flag changes, seed data or deployment.
  Rename/archive should live under Settings -> General -> Tags; daily assignments
  and filtering remain on Submissions. Retry hardening and release approval remain
  prerequisites for live tagged Broadcast activation.

### December 2: Linked Lead Button Alignment (Local Only)

- Removed the Open Lead link's inline `display:inline-block` override, which
  defeated shared flex centering while retaining the 44px touch-target height.
  No global button rule, destination, permissions or behavior changed.
- Chrome desktop 1440x1000 and phone emulation 390x844: verified centered text,
  44px height, no document overflow and navigation to the correct linked lead.
- 32 targeted submission-action/Leads tests passed, including a rendered-link
  contract preventing reintroduction of an inline display override. Log, JUnit,
  revision/fingerprint and exit: `test-results/open-lead-layout-20261202.*`.
  No full regression, push, deployment or live settings changes.

### December 2: Simplified Broadcast Tag Selection (Local Only)

- Removed the Any/All control and matching summary. Selecting tags now always
  includes submissions with at least one selected tag; existing program filters
  still apply. Recipient/message preview and school/capability guards remain.
- Reuses the existing audience and sending services. Distinct submissions are
  selected before case-insensitive, trimmed email deduplication. Captured delivery
  verifies overlapping tags and shared household addresses receive one copy per
  address, with all matching student names retained.
- Old intersection drafts normalize to the single rule; old preview tokens cannot
  authorize a newly expanded audience. Historical sent filter snapshots are not
  rewritten. Existing concurrent retry/crash-recovery limitation remains separate.
- **93 targeted tests passed**, with log/JUnit/revision/fingerprint/exit status at
  `test-results/broadcast-tags-20261202-142649.*`. Chrome desktop 1440x1000 and phone
  emulation 390x844: checkbox selection/removal, no matching selector or badge,
  restored selections, message/recipient preview and no horizontal page overflow.
  No physical-device claim, full regression, push, deployment or live flag changes.

### December 2: Leads Actions and Tagged Broadcast (Local Review Only)

- Restored compact side-by-side converted-Lead actions in the shared table;
  toolbar wraps and phone table scrolling remains contained. Live SBMC was
  inspected read-only at 1470x741: its existing actions already fit side by side.
  No production changes. Shared stylesheet URL refreshed for this local fix.
- Enabled `broadcast_enabled` only on the existing local Enrollment Request Demo
  DB record. Tags remain capability-gated/default-off elsewhere. Blank SMTP and
  the preview environment's in-memory backend prevent external customer delivery.
- Extended existing Broadcast audience/compose/preview/send/history, not a second
  workflow: submission tags support Match any/all plus program intersection,
  tenant validation, deleted/disabled tag rejection, school-scoped drafts and
  signed review-again protection when the tagged message/audience changes.
  Leads cannot be mixed into a tagged student audience. Existing untagged behavior
  retains its source filters and personalization. Preview uses server-rendered,
  safely serialized recipient messages, matching the send renderer.
- Shared email addresses receive one copy; matched student records and tag labels
  are snapshotted. `student_names` is available; conflicting household fields are
  blank rather than choosing an arbitrary student. Conflicting first names use
  `there`. No seed tags or migration data changes.
- Targeted final results: **90 passed**, including existing Broadcast permissions,
  delivery/history, Leads, tags, cross-school rejection, ANY/ALL, bounded audience
  queries, invalid emails, stale preview protection, snapshots and captured real
  mail-service delivery. Durable log/JUnit/revision/working-tree fingerprint/exit:
  `test-results/broadcast-tags-20261202-130913.*`. No full regression run.
- Manual Chrome desktop 1440x1000 and phone emulation 390x844 CSS pixels: Leads
  action alignment/reachability, tag source controls, ANY/ALL counts, draft restore,
  per-recipient preview, changed-audience send rejection, captured send and history.
  Fixed duplicate messages and clipped Edit link found during checks. No document
  overflow; tag filter removal targets 44px. No physical-device claim.
- Owner-created tags and assignments preserved. Temporary Casey assignments and
  the two-recipient captured-send record removed after verification; audit retained.
- Unpushed, not deployed, not enabled for live SBMC/Plushie. Remaining tags scope:
  bulk assignment, record-list filtering, rename/archive, explicit student linking
  and annual carry-forward. Existing Broadcast concurrent retry/crash recovery
  still needs hardening before live activation; this batch does not claim exactly-
  once delivery. See `docs/sbmc-tags-and-trial-demo-plan.md` for the staged plan.

### December 2: Tag Picker Refinement and Optional List Column (Local Only)

- Removed the Tags panel's Staff only label and separate Create tag step. New
  unmatched typed names become selected options; Apply or Enter creates and
  assigns them using the existing validated, audited endpoint. Partial searches
  never create a name unless its new-name checkbox is explicitly selected.
- Reused the Submissions Columns menu and school-specific browser preference:
  Tags is optional and hidden initially. Tenant-scoped prefetch avoids per-row
  queries. Capability-disabled schools have no tag controls or tag queries.
- Original three local sample tags and their assignments removed only from
  Enrollment Request Demo. No application/migration/seed defaults contained
  those values. Two temporary manual-check tags were also removed afterward;
  the picker is empty for owner-entered values. Students were not removed.
- Manual Chrome checks at observed 1440x1000 and 390x844 CSS pixels: new tag via
  Enter/Apply, existing selections retained, partial/exact matching, removal and
  reselection, Escape dismissal, column show/hide and reload persistence, mobile
  table scrolling, no document overflow and approximately 44px picker/menu
  targets. Browser overrides restored; no physical-device/keyboard claim.
- Targeted checks: 129 application tests, one migration test and nine JavaScript
  tests passed. Durable logs, JUnit, code revision, working-tree fingerprint and
  exit status: `test-results/student-tags-refinement-20261202*`. No full regression.
  Widget asset versions refreshed to avoid stale local scripts/styles.
- Unpushed; local review only. SBMC/Plushie capability flags remain disabled;
  hosted/demo/production settings unchanged. Record filtering and Broadcast
  matching by tag remain separate pending work, not part of column visibility.

### December 2: Authorized SBMC Production Test Inquiry Cleanup

- Owner requested deletion of the December 1 trial-flow test only. Confirmed
  production web remains on `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`.
  Read-only job `job-dc86rapksfps738q83v0` identified exactly one matching Lead:
  ID 109, school `south-bay-music`, `Pontora Test - Please Ignore`, email
  `pontora-trial-test@example.com`, created December 1 at 22:50:07 Pacific.
  No matching login user, converted enrollment, dependent deletion or linked
  draft update. No delete signals or custom database triggers.
- Cleanup job `job-dc86rvm7bikc738l1id0` succeeded. Locked and revalidated exact
  identity/timestamps before deletion; transaction asserted exactly one
  `core.Lead` deleted and no other deletion. Verified all 32 other production
  leads, 60 SBMC submissions and 14 login users remained. Verified absence
  again after commit; production audit entry 1850 records the operation.
- No code deployment, migration, settings change or email sent. Existing
  notification/audit history was retained. No application code changed;
  targeted production integrity checks above were used instead of a test suite.

### December 2: Brigitte Hosted Sample Data and Walkthrough Verification

- Owner authorized clean hosted sample data before sharing the existing access
  link. Added guarded `seed_hosted_enrollment_demo` and school-owned
  `demo_seed.hosted_students` (24 distinct fictional names). Reuses the existing
  enrollment record builder; does not run the local account/scheduling initializer
  or relax its local-only guard. Hosted import rejects production, live/inactive
  schools, delivery/payment-enabled settings and mismatched configuration/programs.
  Repeat imports preserve existing records and staff edits; dry runs roll back.
- Executed the tested command as an isolated operator job on the existing demo
  revision `91750d10ab8ce8b0cacc6ad546c5d3ae8a57bec2`, with a temporary copy of
  the reviewed school YAML. No web deployment, push or schema change. Command
  and configuration remain unpushed in this worktree for the next release batch.
  Dry run `job-dc86mlvlk1mc73bc59ig` succeeded with zero persisted records; apply
  `job-dc86n9k0916s73aqvhrg` succeeded with 24 registrations and 24 inquiries.
  Combined command/YAML SHA-256:
  `3f74d150bb565ff7d1e92bb982aaf50ecd60ebd4df63b46742830fcd2d5e0ad8`.
- Verified in the isolated Chromium in-app browser at 1440x1000 and 390x844:
  populated admin lists, detail/status/note/follow-up actions, search, reports
  and date ranges, settings tabs, public overview/inquiry/registration, all four
  integration options, loaded images, popup close/reopen and embedded sizing.
  Submitted Lily Durand's registration through the mobile-sized popup and Nora
  James's inquiry using reserved `.invalid` emails; both appear in admin.
  Final totals: 25 registrations, 25 inquiries, 10 enrolled, one converted lead.
  Invalid inquiry required fields were blocked. Saved notes/status/follow-up
  changes were verified; viewport overrides restored. No physical-device test.
- CSV exports contain 25 data rows each; 90-day reporting agrees with the totals.
  One-click login works; other-school access denied and Ops redirects to login.
  42 targeted tests passed, exit 0; durable report:
  `test-results/brigitte-hosted-demo-20261202.xml`. Command source SHA-256:
  `918c89f16ba80606e87c5179c5176e8868416af368c0752f2f78622f16d84179`.
  No full regression requested or started. Existing unrelated local edits retained.
- Ready for the inquiry/registration walkthrough, not a scheduling/email launch.
  Outgoing email remains disabled; no inbox delivery, AI generation, payment,
  physical-phone keyboard or printing verification claimed. Staff scheduling
  and public private-lesson booking were not activated. Production, SBMC and
  Plushie unchanged. The existing December 16 login expiry remains unchanged.

### December 2: Brigitte Hosted Demo Access Provisioned

- Owner requested a one-click admin link for the prospect email. Reused deployed
  revision `91750d10ab8ce8b0cacc6ad546c5d3ae8a57bec2` on `pontora-demo` only.
  Existing `provision_configured_school` dry run succeeded and rolled back
  (`job-dc86i9lg1s2s738t6lp0`); apply succeeded
  (`job-dc86j0vlk1mc73bbrtbg`). No deployment or schema migration performed.
- Created the configured demo school, four programs and isolated `brigitte_admin`
  owner with a randomly generated strong password. Generated the enrollment
  login via `generate_demo_link` and recorded the access creation in the audit log.
  Link expires December 16, 2026; retrieve it from hosted Ops, not this repository.
- Isolated HTTP session verified password-free redirect to the correct dashboard
  (200), other-school access denied (404) and Ops redirected to login (302).
  Overview, all four integration-option pages, inquiry and registration return 200.
- Email delivery remains disabled; no emails sent, sample customer data imported,
  scheduling enabled or payments connected. SBMC, Plushie and production untouched.
  Hosted submission/delivery checks, representative sample data and full visual
  review remain pending. Do not describe local fixtures as present in hosted demo.
  No application changes or regression run for this operational setup.

### December 1: Student Detail Tags (Local Review, Not Pushed)

- Owner approved right-column desktop placement and mobile placement below the
  header, with searchable checkboxes, Create tag, Apply and chip removal. No Tags
  column added to Submissions. Existing layouts, role checks and audit reused.
- Added default-off operator capability `student_tags_enabled`, school-scoped tag
  definitions/assignments and additive migration `core.0080_student_tags`. Only
  existing local Enrollment Request Demo enabled; SBMC/Plushie remain off.
  No hosted settings, outgoing emails, payments or scheduling behavior changed.
- Tags attach to application records, not parent email or inferred student identity.
  Cross-year carry-forward, bulk tagging and Broadcast filtering remain pending.
- Targeted checks and local desktop/phone browser evidence recorded in
  `docs/sbmc-tags-and-trial-demo-plan.md` and `test-results/student-tags-*`.
  Final result: 81 Python tests and five JavaScript tests passed; model migration
  drift and whitespace checks passed. Physical-phone behavior remains unverified.
  No full regression requested or started for this batch. Demo push, hosted review
  and production approval/activation are still pending.

### December 1: Student Tags and SBMC Trial Demo (Prioritized Proposal)

- Owner supplied Emily's request for internal student groups and tag-based group
  messaging, plus a request to demonstrate teacher schedules and Pontora trials.
  Recorded `docs/sbmc-tags-and-trial-demo-plan.md` and prioritized these outcomes
  ahead of broad Inventory/reporting expansion in the modular workspace plan.
- Proposed reuse: existing application/detail/bulk controls, Broadcast audience,
  preview/send/history, teacher setup, availability and locked trial booking services.
  Record-level vs persistent student identity and sibling personalization are
  explicit scope decisions, not silent email-based merging.
- Hosted trial booking is still DEBUG/preview-gated. Demo rollout requires its
  own scoped enablement/security tests; no hosted DEBUG or live MakeMusic redirect
  change. No implementation, migration, activation, deployment or test run in this
  documentation batch. Prior regression does not cover these proposed features.

### December 1: Modular Workspace Part 1 Baseline (Local Audit Only)

- Completed the bounded screen/configuration inventory in
  the December 1 UI baseline; updated the phased plan's status.
  No application code, feature activation, business-form save, email, payment,
  password reset or hosted access. Normal local login/page-view logging remains.
- Recorded 212 unique route/viewport checks: 208 successful page loads and four
  expected 404 checks for disabled Broadcast/Students. Six non-saving interaction
  checks passed. Desktop/phone baselines cover all three local workspaces; Plushie
  also has 768x1024 and 1024x768 reference captures. Physical devices unverified.
- Confirmed blank demo Forms panel, inconsistent heading/control treatment,
  direct booking-email heading mismatch, stale/QA sample data and empty upcoming
  schedule. Inventory access, dual team administration and broader communication
  audiences remain separate functional work, not hidden cosmetic scope.
- Local school/profile/membership/YAML fingerprints matched at audit checkpoints.
  SBMC's local Broadcast flag is off, unlike the owner's described live use; this
  audit does not claim full live configuration parity or Broadcast acceptance.
- Evidence: `test-results/modular-workspace-baseline-20261201/` (cookies excluded).
  Bulk email-frame screenshots have a harness limitation, documented in the report;
  independently checked saved Plushie preview renders. No suite run or regression
  claim for this documentation/read-only batch. Next: bounded part 2 demo fixes.

### December 1: Modular Workspace Plan (Documentation Only)

- Recorded the product goal, source-audit findings, client compatibility rules
  and seven work packages in the former modular workspace proposal.
- Next step at that time was a local screen/configuration baseline for Enrollment Request Demo,
  SBMC and Plushie, followed by scoped presentation fixes for the demo. Behavioral
  changes, new capability controls and navigation restructuring require separate
  review; this plan does not authorize live-client activation or deployment.
- No application code, database, credentials or school configuration changed.
  Browser verification and targeted application tests are not claimed for this
  documentation-only update. Prior regression results cover their recorded source,
  not future implementation of this plan.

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
