# SBMC Demo Readiness

Local inspection: December 4, 2026. Scope: existing port 8002 review only.
No hosted verification, deployment, production changes or full regression.

## Current status: December 6

Latest change: SBMC local trial booking no longer depends on Trial Settings.
Open Trial sessions supply program/instructor/room/time/duration; Stripe checkout
uses the scheduling profile's $30 default and preserves the agreed order amount.
Families see one matching instructor choice with times from the actual sessions,
including different rooms. Benton now exposes Dec 10 at 10:23 (Studio 1) and 11:00
(Studio 4). The old publication/notice/window rules described below are superseded.
Four unused local offer records were removed; four historical references remain
only to preserve five previous bookings. Old edit routes are blocked in this mode.
No other-school offer data, bookings, orders or ledger entries were changed.

539 compatibility checks passed before the final grouping change; 227 affected
checks and the migration preservation check passed afterward. See the release
tracker's Session-Only Trials entry for exact logs and manual desktop/phone scope.
No new full regression or hosted verification. The latest rollback guidance in
that entry supersedes the older flag-only rollback below: keep code/schema for
existing payments, and disable self-booking to stop new bookings safely.

The December 4 audit below is historical, not the current blocker list.
Review provisioning order and scheduling-off/MakeMusic checks are now repaired
and verified. The complete local open-Trial journey was manually completed using
real Stripe sandbox checkout; the original session became booked without a duplicate.
Four browser journeys cover desktop/phone, payment retry/reconciliation, competing
customers, expiry/late payment and single confirmation delivery through captured SMTP.
590 targeted tests passed; migration repairs and final browser reruns also passed.
See `docs/release-tracker.md` December 6 entries for exact run evidence and limits.
Local email inbox delivery has not been verified. The December 5 full regression
failed; targeted repairs do not substitute for a fresh full-suite pass.
Dashboard and integrated Schedule now use the same school account menu, verified
by 299 targeted compatibility tests and Chrome desktop/phone responsive checks.

## Local integration completed

The open-Trial integration and remaining configurable Instructor labels are now
implemented locally. `scheduling.workflows.open_trial_booking` defaults to false;
only the SBMC review configuration opts in. Existing schools retain legacy booking
behavior. No hosted configuration or deployment was changed.

- Public availability uses matching open Trial occurrences, not newly generated
  slots. Existing published offers remain the explicit audience, duration and
  payment-policy gate. Empty roster alone does not publish anything.
- Checkout claims the same occurrence. Each date in a recurring Trial series can
  have a different student. Holds and payment-review states remain in the calendar;
  confirmed payment assigns the student without creating a second calendar event.
- Retry/concurrency, verified expiry, late payment, rescheduling, cancellation,
  enrollment links and optional credits preserve the occurrence's identity and
  payment evidence. Unknown payment attempts do not release inventory on a timer.
- Migration 0077 adds the claim reference and permits independent occurrence
  bookings in one series, retaining a unique legacy booking per series. Applied
  locally with existing counts unchanged: 117 occurrences, 49 series, 8 bookings,
  148 orders and 138 ledger entries before the subsequent manual UI test.
- Manual Chrome verification created one open Cello Trial, December 12, 2026,
  noon to 12:30 PM, Benton Preciado / Studio 6. The family form showed that exact
  slot. A fictional inquiry (`trial-check@example.invalid`) remains locally.
  No payment or booking was created: unloaded local Stripe test credentials caused
  the expected safe stop. The open session remains available for local testing.
- Confirmed and held calendar behavior is verified with controlled payment
  responses, not a real local Stripe checkout. Desktop 1633px and phone override
  390x844 (433px CSS at existing zoom) checked; viewport restored. Receipt browser
  tests cover 1280x800 and 390x844. Physical devices remain unverified.

Final targeted run `sbmc-open-trial-compatibility-20261204`: **478 passed**,
unchanged source fingerprint
`31de32932fab05352a35eefa3a794639c0bee939b7e3919552ac624efa7eba3d`, base revision
`344aa2f5c136b4a9f87cb9e162b1ad09ba593773`. Includes migration/payment preservation,
legacy booking, credits, permissions, school isolation, editor/room/instructor
behavior, enrollment links and template compilation. 38 calendar/control JS tests
passed; diff whitespace check clean. Documentation updated after verification.

## Remaining before Emily's hosted demo

1. Run a fresh full regression on the release candidate, then review the pending
   changes/migration dependencies before requesting demo deployment approval.
2. After separate deployment approval, migrate the hosted review and activate its
   scoped flag. Add a small set of matching open Trials for the instruments Emily
   will try. Wholesale sample-data cleanup can wait.
3. Verify an actual hosted Stripe sandbox payment, confirmation delivery and the
   same calendar occurrence. Recheck retry/unavailable-slot behavior there.
4. Verify Emily's private access link/expiry and smoke-test tags, Broadcast resend,
   saved template URLs/merge fields and shared-school compatibility before sending.

## Initial audit (superseded where noted)

1. **Open Trials were not connected to customer booking (now fixed locally).**
   `appointments.day_slots()` derives slots from offers and general availability.
   An explicit open Trial occurrence reserves its instructor/room and is treated
   as a conflict, hiding that time. `confirm_booking()` creates another occurrence
   instead of claiming the existing one. `TrialSessionClaim` exists but is not
   integrated with public listing, checkout and settlement. A characterization
   test in `test_trial_readiness.py` demonstrates this gap; passing it does not
   mean the customer journey works.
2. **Review setup cannot currently reproduce the configuration cleanly.**
   Targeted intake tests fail in `prepare_school_review` because room management
   requires the unified program catalog before scheduling seeding runs. Inspect
   mapping/setup ordering; do not bypass the catalog requirement or guess mappings.
   Consequently, scheduling-off/MakeMusic checks in that run were not reached.
3. **Availability query budget failed (now fixed and verified).** The existing constant-read test expects
   at most eight queries and records nine. Investigate the extra read, rather than
   increasing the allowance without evidence. The duplicate room/student group
   conflict reads now share one query; the eight-query assertion passes unchanged.

## Implementation order

- Connect public Trial availability to eligible, explicitly published open Trial
  occurrences. Reuse existing availability/conflict checks and permissions.
  Empty roster alone must not publish a session or enable payment.
- Claim the same occurrence through existing checkout and inventory locking.
  Adapt settlement, confirmation and receipt callers that currently assume a
  single-occurrence series. Preserve retry protection and payment evidence.
  Do not introduce a second booking engine or duplicate calendar occurrence.
- Verify concurrent claims, expiry, cancellation, retry and late payment before
  adding sample open sessions. Verify next-open-slot instructor summaries use
  the same authoritative availability as customer booking.
- Resolve review setup ordering and the query-budget failure; rerun targeted
  tests including the scheduling-off MakeMusic fallback.
- Review the remaining Trial settings/offer editor. Do not remove stored offers
  until their publication/payment policies have a preserved authoritative home.

## Sample data and acceptance

Initial read-only local inspection found zero scheduled explicit open Trial occurrences,
eight published offers and zero claims. Existing sample data still includes
30-minute Private lessons and a verification-labelled group. Review these before
presentation; do not mass-update existing bookings or erase historical evidence.

Before inviting Emily, verify:

- Create an open Trial; find that exact session as a family; complete sandbox
  checkout; see the same calendar occurrence assigned to one student.
- Verify actual confirmation delivery, not merely preview rendering or a lead row.
- A second customer cannot claim it; failed/expired checkout releases inventory
  only when safe; payment retries do not duplicate bookings or notifications.
- Private/Group behavior, instructor/room conflicts and scheduling-off fallback.
- Tags, Broadcast resend review and imported template links/merge fields.
- Current hosted access link, expiry, test payment configuration and sample data
  only after separately approved hosted deployment and verification.

Calendar List view currently retains legacy teacher/room filtering and does not
apply the new calendar program/format filters. Track this separately as polish.

## Configurable terminology

Shared `scheduling.terminology.staff_terms` reads validated operator configuration:

```yaml
scheduling:
  terminology:
    instructor: Instructor
    instructors: Instructors
```

Only SBMC review opts in. Existing unconfigured schools retain Teacher/Teachers;
use Instructor/Instructors in new-studio setup. No customer-name branches,
permissions, model identifiers or saved historical names were changed.
Calendar, instructor management, session editors and public Trial screens use
the shared terms. Validation, availability errors, older scheduling forms,
selector placeholders and confirmation-email detail labels now use the same
configuration. Internal identifiers and stored historical text remain unchanged.

## Verification record

- `sbmc-readiness-terminology-final-20261204`: 173 passed, one availability
  query-count failure. Earlier template syntax errors were fixed and a test now
  compiles all scheduling templates.
- `sbmc-terminology-controls-20261204`: 116 tests passed before three intake
  fixture setup errors stopped the run. The errors are the setup-order blocker
  above, not evidence that the fallback itself failed or passed.
- 42 calendar/editor JavaScript tests passed.
- Both final Python runs recorded unchanged source fingerprint
  `e198171297d6a21066b5b52a767c3fba27bea6cb2c32ed94221e5b134d239777`,
  base revision `344aa2f5c136b4a9f87cb9e162b1ad09ba593773`; logs/status are in
  their named directories under `test-results/`. Documentation added afterward.
- Manual Chrome: desktop 1633px wide and phone override 390x844 (existing browser
  zoom gives 433px CSS width). Calendar, instructor overview, Add/Edit and Trial
  modal labels/layout checked without saving records. Viewport restored.
- Other-school defaults have automated coverage, not fresh manual verification.
  Physical phones and Plushie tablet/phone verification remain pending.

## Release and rollback

Local only, not approved to release. Before hosted activation, back up the demo,
apply migration 0077 and validate existing record counts and mappings. Enable the
flag only for the approved review configuration. Also apply 0078 and review the
legacy cleanup dry-run before applying it. Payment account/environment safeguards
remain; legacy publication gates do not apply in this workflow. Production remains pinned.

To stop new bookings, disable trial self-booking. Do not disable only
`open_trial_booking`, which would restore retained legacy offers unexpectedly.
Keep the new code/schema to settle existing claims and display receipts.
Do not reverse migration 0077 after multiple bookings reference one series; its
old one-to-one constraint cannot represent them. Do not delete claims/orders to
force rollback. Restore from a backup only under an approved recovery procedure.
To roll back labels, remove the terminology override and restore the previous
review lead CTA, then restart the local server.
Later hosted activation requires explicit approval, exact-revision targeted
verification, safe data-mapping review and separate production approval. Leave
production pinned. Do not include unrelated audit/Square changes implicitly.
# Local Checkout Preview Repair (December 5)

Historical note: the following offer dependencies/direct editor availability were
removed by the December 6 session-only change above. The Stripe startup guidance
remains applicable.

The calendar's Trial settings panel is removed for the open-session workflow.
Existing offer records remain required for publication, eligibility and checkout
pricing. Their owner-protected direct editor routes remain available for maintenance;
this UI removal does not consolidate those policies into session records. Old setup
and editor return links go to the calendar without a dead settings anchor. No data
migration is required, and non-opted-in school screens keep their current behavior.

The test key exists locally; the earlier preview restart omitted test mode. Start
the existing `plushumi-integration-preview/serve.py` harness with `--stripe-test`
using the repository virtual environment. Its adjacent `stripe-test-settings.json`
holds the existing test account and cards-only payment-method configuration IDs,
not secret keys. The key continues to load from the existing local environment.
SBMC's local test PaymentAccount is explicitly enabled; live accounts are untouched.
Do not restart a second server or omit that flag when testing checkout on port 8002.

Fresh local trial intake reached Stripe's $30 sandbox checkout in Chrome. Payment
was not submitted; webhook forwarding and outgoing email remain separate checks.
This local-only harness/configuration repair is not a hosted deployment change.
