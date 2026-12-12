# Production promotion review: December 11, 2026

## Decision

Do not promote yet. No production deployment, settings change, email or payment
was performed in this review. The owner approved assessing the whole demo release
while keeping SBMC scheduling off; this is not production activation approval.

Production web and maintenance are both pinned to
`6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`, auto-deploy disabled. Demo web and
maintenance are both on `dddf5c4ce0edd6681fd1f5dc17f49750ddd1e841`.
There are **50 commits**, 1,106 changed files between those revisions. The earlier
chat estimate of 51 commits was off by one. CI for the exact demo revision passed:
[run 48811386747](https://github.com/ketangan/student_enrollment_portal/actions/runs/48811386747).
That CI run does not cover the new, uncommitted participant fixes below.

## Production baseline

A database-enforced read-only job (`job-dcedrrff3r2c73cd5lmg`) observed:

- SBMC school ID 6, non-demo; **no SchedulingProfile**. Do not create/enable one.
- 61 submissions, 32 leads, 10 email templates. Counts can legitimately grow;
  take a fresh baseline immediately before any approved maintenance window.
- Existing flags: `broadcast_enabled=true`, `founder_pricing_enabled=true`.
  No branding or student-tags opt-in. Preserve these preferences.
- Unified program catalog remains false (new default on upgrade).
- Template SHA-256: `740a1d31ca0dcced65b0f8cd5f3301fc9bbfb03353a428513da4f67dba5d0e95`.
  Hash uses JSON-sorted records ordered by PK, all fields present at core0068:
  id, school_id, purpose, booking_kind, booking_link, name, subject, body,
  is_active, created_at, updated_at. Use that same projection after upgrade,
  not newly added columns, and distinguish authorized intervening template edits.
  No template contents or customer identities were copied into this report.

The production YAML `configs/schools/south-bay-music.yaml` has no diff from the
pinned revision. The demo-review school's YAML is separate and must not be applied
to production. Demo records/imports/configuration are not a migration source.

## Impact by change area

| Area | SBMC impact and controls | Risk |
| --- | --- | --- |
| Shared UI / theme | Public enrollment, school admin, submissions, leads, email/settings, billing, reports, teacher/family shells changed. Light-only appearance replaces theme selection. CSS/JS and asynchronously inserted forms need interaction checks, not just screenshots. | High visual blast radius |
| Email templates / branding | Existing enrollment template rows are not seeded/replaced by new migrations. Shared editor, sanitization, preview and transport changed. Branding needs both capability and active preference; retain both off for SBMC unless explicitly approved. SMTP/notification recipients stay unchanged. | High business importance |
| Enrollment payment drafts | New submissions with a required, unwaived fee remain drafts until verified payment. Missing credentials now fail closed rather than silently submitting. Stripe evidence checks school/draft/amount/currency; retries are idempotent. Existing completed submissions are not rewritten. | High; test paid/waived/free/retry paths |
| In-flight enrollment payments | Legacy Stripe intents without quote metadata are accepted only if identity and current configured fee match. Do not change fees or credentials during promotion. Reconcile any checkout in progress across the release instead of asking a family to pay again. | Cutover gate |
| Scheduling / trials | No SBMC profile means staff scheduling access remains unavailable. New session editor and open trial flow additionally require explicit school workflow/catalog activation. Existing MakeMusic trial redirect is covered independently of scheduling. No production seed/provision/catalog-activation commands. | Must remain off |
| Programs / enrollment references | Unified program catalog defaults false; existing program/session IDs, form associations and historical enrollment references retained. Do not run the demo mapping command against SBMC. | Medium |
| Tags / Broadcast / email actions | Tags are separately opt-in; existing Broadcast preference is preserved. New recipient/deletion/resend and duplicate-send protections affect shared code. Existing mail actions, permissions and tenant isolation need coverage with tags off. | Medium-high |
| Booking workflows | Calendar, recurring edits, cancellations, notifications, per-event preferences, rooms/settings and billing uplift predominantly affect enabled booking schools. SBMC remains outside these routes. Shared forms/email/payment services still warrant tests. | Low direct SBMC, shared-path risk |
| Payments / Square diagnostics / audit | Review-only flag defaults false. Checkout/offline/terminal/refund guards affect only protected imports. Square diagnostics default off; audit middleware is booking scoped. No production Square activation or live-terminal flags change. | Medium shared-path risk |
| Demo trial mail / checkout | Environment and school workflow gates prevent demo transport/checkout behavior from activating SBMC. Preserve production URLs, SMTP and Stripe environment. | Medium isolation risk |
| Retired demo configs | Five demo configs and seed commands were removed; database rows are not deleted by normal deployment. No SBMC config removed. Do not execute retirement/import commands during release. | Low for SBMC |
| Regression / CI infrastructure | Partitioning, test fixtures, response cleanup and markup-resilient assertions affect verification, not customer data. CI passed the deployed commit, not this dirty worktree. | Release-evidence risk |

## Migration and rollback assessment

Reviewed core0069-0087, scheduling0059-0078 and payments0017, plus the new local
scheduling0079 repair. The modified core0052 backfill already applied in production
will not rerun. Most intervening migrations add fields/tables/constraints.

Important exceptions:

1. **core0087 deletes AdminPreference.** This intentionally removes theme-choice
   data. Student/enrollment/template data is not that table, but an old-code-only
   rollback is unsafe: old code imports/queries it. Back up before migrations and
   approve a schema-aware rollback or forward-fix plan. Do not promise a one-click
   rollback to 6ebf7fe after the schema changes.
2. scheduling0063 copies booking branding into School only for schools that have a
   SchedulingProfile. SBMC currently has none. Its template wording, SMTP and
   feature flags must remain unchanged; verified by the upgrade preservation test.
3. scheduling0064/0065 add then remove configurable reminder hours (24-hour fixed
   behavior); not an SBMC workflow while scheduling remains absent.
4. New scheduling0079 repairs only untouched Wix review imports belonging to demo
   schools with review-only orders. It skips existing material snapshots,
   allocations and selected participants. It neither creates payments/messages nor
   modifies SBMC. Reverse is deliberately a no-op: do not erase repaired data.

Production currently runs `migrate`, deployment checks and `ensure_superuser` in
the web **start command**, not a pre-deploy step. Maintenance runs every five
minutes. Because of the destructive preference migration, coordinate web/worker
rollout and maintenance timing; avoid old workers serving against new schema.
Do not add seed commands. Keep production auto-deploy off and promote an exact SHA
to both services, not whatever main contains later.

## Participant fix included in this worktree

- Staff choice edits were requiring hidden/missing non-material fields such as
  age. Staff can now save material choices without them; omitted existing details
  are preserved, invalid supplied values still fail validation, and customer intake
  requirements are unchanged. Errors identify the field rather than saying only
  "This field is required." Reservation, prep tab and Studio Prep share the rule.
- Imported review bookings also lacked pending material metadata. The importer now
  initializes it without allocating stock; the narrow data repair handles existing
  untouched imports. Choosing a design then uses the normal inventory service.
  This does not waive stock availability, authorization, stale-edit or preparation
  guards. Email/payment protections remain in place.
- Local synthetic imported booking successfully saved Cat/Blue with age blank.
  Desktop and 390x844 phone saves, 768x1024 tablet save and 1024x768 cancel checked.
  Real devices, virtual keyboards and printing are not proven by emulation.

## Verification evidence

- 510 initial targeted tests passed; expanded final run **614 passed** in 163.97s:
  `test-results/participant-promotion-final-20261211`. Revision plus before/after
  worktree fingerprints retained and identical during the run.
- Additional production-schema upgrade/access/program/legacy email checks: **81 passed**
  in 15.12s, recorded in `test-results/sbmc-upgrade-final-20261211`.
- Upgrade test starts at core0068/scheduling0058/payments0016 and migrates to current
  leaves. It checks all pre-existing fields of representative School, ten templates
  (active/inactive), submissions, drafts, leads, programs, sessions and custom tokens;
  no scheduling profile/messages created, no branding/catalog activation.
  This is synthetic historical-schema evidence, **not a restored production backup**.
- Bookings captures: 12 successful across desktop/phone/tablet portrait/landscape.
  Eight existing reservation/prep comparisons unchanged. Four new inline-editor
  captures have no prior baseline, so remain unpaired. Unselected states also remain
  pending; comparison exit 1 reflects that partial scope, not a visual difference.
- Enrollment/admin captures: 18 successful across desktop/phone; all 18 comparisons
  unchanged against `admin-hdr-after2-2026-12-11T05-53-26-240Z`. 66 unselected states
  remain pending. Screens include dashboard, submissions/detail, leads, settings
  email/forms/billing and template editors (including legacy).
- Manual local SBMC email settings and legacy editor checked desktop/phone; scheduling
  navigation absent. Local data is not the production template inventory. No live
  customer messages sent and no production screenshots captured.
- Migration drift: none. Existing duplicate `jazzmin` template-tag warning remains.
- Full regression completed successfully in 18m01s: **8,046 Python tests**,
  **355 JavaScript tests**, and **15 visual-contract tests** passed. Migration
  drift, inventory and coverage gates passed. Revision `dddf5c4` plus worktree
  fingerprint `4c4e7402a9b3124f065f2ec67e10321229a0df34b7b6b7c7edbbf4bb81772c38`
  stayed identical during the run and matched the source at the next review.
  Evidence: `test-results/regression-20261211-production-readiness/status.json`.
  Subsequent edits in this review are documentation only; this does not substitute
  for CI on the eventual committed release candidate.

## Required before production approval

1. Finish review of the participant patch, push only approved files to demo, wait
   for exact-revision CI and both demo deploys, then verify saving on a protected
   imported record. Current hosted demo does not yet contain this fix.
2. The reviewed worktree regression passed (evidence above). Keep unrelated local
   design-review files out of the release; require CI on the exact committed
   candidate and reassess test coverage if application source changes afterward.
3. Backup and isolated PITR rehearsal verified; see the
   [recovery checklist](production-rollback-20261211.md). A fresh export is available,
   and restored SBMC settings/templates/counts and migration history matched.
   Refresh backup and recovery window at cutover. Migration-upgrade preservation
   was tested on synthetic historical-schema data, not on the restored production
   copy; no application switch or production-copy migration was performed.
4. Take fresh template checksums and data counts; preserve SBMC SMTP/notification
   recipients, Stripe keys, configuration and flags. Recheck scheduling absent,
   unified catalog false, branding inactive. Do not provision review-school YAML.
5. Agree a migration window and rollback plan, including in-flight checkouts and
   old-web/worker overlap. Promote only after owner approval.
6. Read-only post-release smoke: enrollment/trial forms, admin login, leads and
   submissions, settings/template previews and MakeMusic redirect. Confirm template
   projection checksum, counts, URLs and scheduling gate. An actual email or payment
   smoke requires an approved recipient/test transaction, not a real family action.

## Commit coverage index

All commits in the pinned-production-to-demo range were inventoried. Grouped by
purpose (shared paths and migrations assessed above):

- Booking baseline/editors: 665a919, 133f1ac, a87f820, fdb687e, 264130b, 7c6291d, f2365e0.
- Booking/shared email/settings: ff08924, a2e5506, 269d1c1, e21e76e, cafe436.
- Enrollment payment protection: 0daded2.
- CI/test infrastructure: ba34f35, 91750d1, 37f4eb6, 344aa2f, 189de8f, b76a656.
- Click attribution: 94a5c5b.
- School scheduling/tags/catalog: 612b449, 9d81ae2, 43168e6, 127c933, 19e65f4.
- Trial checkout/email: 957941a, 203d138, c31da0e.
- Design foundation/shared/admin UI: 7917863, a7e698e, 50964f1, a47e854, 24554dc,
  82f1f08, 290c88b, e36c26d.
- Booking UI and related test repairs: 450c001, 4a4d582, c301d55, f64acdb, fdd3310,
  0eed599, 397ac1f, 761b526, 4c1fafb.
- School/teacher/family UI and CSS cleanup: 72cdf48, 3aa759f, 572c858, dddf5c4.
- Protected demo imports and booking audit/Square diagnostics: 7d6bf0b.
