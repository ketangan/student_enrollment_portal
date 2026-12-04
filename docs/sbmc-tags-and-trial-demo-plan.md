# Student Tags and Trial Scheduling Demonstration

Updated: December 3, 2026.
Status: detail tagging, compact optional list column, filtering, bulk assignment,
tag management/search/paging and protected tag-filtered Broadcast are implemented
locally behind explicit capabilities. Hosted demo acceptance, production release
review and owner-approved activation remain pending. Annual carry-forward is deferred.

### Latest Broadcast Increment

The isolated SBMC review workspace is ready locally at
`http://127.0.0.1:8002/schools/south-bay-music-review/admin/`, using account
`sbmc_review_admin`. It has 24 fictional applications, 24 inquiries and four
instrument programs, with no default tags. Staff create tags through the same
student-detail and Settings -> General controls as Enrollment Request Demo.
Staff scheduling and email branding are enabled in this isolated review only.
Local delivery is captured; no real email was sent. The isolated trial intake now
connects to teacher/time selection and sandbox checkout. Live MakeMusic is unchanged.

Trial time selection uses the shared calendar library with a lesson summary,
month calendar and time choices. The demo intake does not require the generic
booking-authority checkbox or show the inherited cancellation instruction.
Public trial pages omit the fictional room numbers used internally by the review
schedule. These are not verified SBMC room assignments. Before live activation,
Emily must confirm actual availability, room assignments, trial duration and fee.

The review fixture now configures 30-minute trial services separately from
60-minute regular lesson services. Existing local/demo examples require an
explicit `prepare_school_review --school south-bay-music-review
--admin-username sbmc_review_admin --refresh-lesson-durations --dry-run` review,
then the same command without `--dry-run`. This is not a production migration:
only future configured fictional students' regular occurrences are updated,
including rescheduled descendants, and any conflict rolls back the operation.
Existing trial bookings and payment evidence stay intact. The local update is
currently held pending approval to move Avery's three conflicting 3:45 PM
examples to 4 PM; see the release tracker for the exact dates.

Simplified regular lesson details display each occurrence's latest replacement
time and keep reschedule/cancel actions on that current row after saving. Stored
history and the legacy history view are retained, including repeated moves.

Change instrument/details restores the current browser's two-hour intake and
updates the same unbooked inquiry; fresh trial forms remain blank for a new
student. Saved-form responses are private/no-store, scoped by browser, school
and form, and editing uses CSRF protection. Existing booked/converted inquiries
are not overwritten. No production MakeMusic redirect is changed.

### Branding and Scheduling Review

Staff Schedule now reuses Plushie's `calendar_surface.html`, `calendar.css` and
`calendar.js`, not a separate school calendar. Existing school agenda queries
supply lesson/class/program events; booking schools retain their existing event
and write services. A shared surface does not merge school data or business rules.
Calendar is the default only when the existing calendar capability is enabled.

Operator-managed vocabulary can be set in `scheduling.calendar.labels` (for
example `offerings: Lessons`, `session: Lesson`, `reservation: Booking`). Supported
keys are defined and validated in `scheduling/calendar_presentation.py`; unknown
settings, blank/non-string and multiline labels are rejected. Labels affect the
calendar's controls/legend only, not capabilities or unrelated forms. Existing
capabilities, school workflow policy and staff permissions remain authoritative
for party/camp visibility and available actions. No customer-name branches.

Staff teacher availability now reuses Plushie's weekday selector and time-field
controller. Add hours accepts multiple weekdays with separate start/end times
and a required start/end date period. It repeats weekly during that period; it
does not create lessons or extend the existing public booking horizon. Changes
start after today, following the existing future-availability safety rule.
Each stored weekday remains independently editable: Edit changes that row from
the effective date and preserves its earlier history. Existing unbounded records
are not rewritten automatically. Teacher self-service retains its existing form.
All weekdays save atomically through the existing availability writer, preserving
overlap, booked-lesson, held-checkout, scope and stale-edit protections.

Availability is under Teachers & availability, not the calendar's New menu.
New retains Recurring lessons and Trial lesson, subject to existing permissions.
Trials have an explicit Trial lesson calendar label and Trial detail heading.
Group classes are enabled locally only via the explicit `group_lessons` capability.
New > Group class reuses the existing session editor, capacity and reservation
roster. Each session has one teacher/service assignment; the calendar displays
booked/total seats and includes classes when filtering by teacher. Availability,
private/trial lessons, teacher gaps, time off and visit-host conflicts are checked
through shared services. Do not simulate a four-student class as four overlapping
private lessons. Capacity belongs on the class, not the teacher's working hours.

The review workspace uses `scheduling.workflows.class_setup: schedule`: New >
Group class opens the shared calendar popup, with name/description and the existing
date, recurrence, teacher and capacity controls. Staff class intake creates no
charge and shows no payment fields; new reservations keep a scheduling-only
snapshot through edits. Previously agreed prices/payment records are preserved,
not rewritten. Trial checkout remains a separate, explicitly enabled demo flow.
The review configuration no longer enables `family_management`: Students and its
direct creation/edit routes are unavailable, while existing records remain usable
for scheduling. Do not re-enable student management as part of group-class setup.

Hosted activation remains separately approved: apply migration 0069 then run
`prepare_school_review --school south-bay-music-review --admin-username
sbmc_review_admin --enable-group-classes` (supports `--dry-run`). No live SBMC or
Plushie enablement. The local Dec 7 Violin ensemble example is manual UI sample
data, not migration data. Group bookings use reservation contacts/participants;
linked student attendance, student-level clashes and whole-term cohort enrollment
are outside this first capacity increment. See release tracker for verification.

The initial local review used three sample templates. On December 3 the owner
changed the hosted-demo choice to Emily's existing production templates. Hosted
`south-bay-music-review` now has ten exact template copies and eight custom-field
definitions, exported using a production READ ONLY transaction. No live students,
history, SMTP credentials or production settings were copied. The operator
suppressed the review command's sample-template list for this import; do not
rerun that list into the copied library. Existing live links/manual placeholders
remain unchanged in these exact copies and need review before sending.

Website review on December 3: `https://www.sbmusicconservatory.com/` uses Manrope,
Playfair Display, blue `#193d8f`, cream `#fdf5e7`, gold `#f8a327`, text `#17243e`.
The email uses a compact text header; the site's square logo has excessive blank
padding for email. Supported email clients load the fonts; others fall back to
Arial/Georgia. Physical Gmail/Outlook delivery verification remains pending.

Faculty names/instruments were sourced from `/faculty`: Emily Moore, Milaena
Martinez, Luke Santonastaso, Sarah Wilkinson, Jennifer Wu and Benton Preciado.
Their availability is fictional, with 12 sample lesson series / 48 occurrences.
No teacher accounts or live payment/notification behavior were enabled.

After the approved hosted provisioning and enrollment-seeding steps below, run
`prepare_school_review --school south-bay-music-review --admin-username <review-owner> --with-trials --dry-run`,
inspect the result, then repeat without `--dry-run`. Apply migrations first,
including additive `core.0084_email_brand_typography`. Production is refused.
Also apply `core.0085_email_background_enabled`, which preserves the existing
base background by default. Deploying code does not copy local branding/data.
The command preserves existing templates, branding preferences and schedules;
it does not refresh dates or replace an existing scheduling profile. Sample
dates are relative to the first setup run. Hosted setup completed December 3,
with the sample-template list suppressed as described above. See the release
tracker for the dry-run, exact-copy verification and checkout follow-up.

`--with-trials` explicitly adds the configured fictional trial contacts through
the existing booking service. It is repeatable and does not send email, collect
payment or mark orders paid. Local preview has three examples at 4 PM: Nora Ellis
on Dec 7, Leo Bennett on Dec 8, and Maya Chen on Dec 10, 2026. Hosted seeding picks
an available configured time relative to that run; inspect its dry-run first.

The review YAML is an explicit snapshot of SBMC's forms/branding/admin settings,
not a separate UI implementation. Keep intentional form changes synchronized
through review rather than silently inheriting live policies. Its trial redirects
and confirmations are disabled. `provisioning.demo_only` prevents production
onboarding with this review configuration. Do not run legacy `seed_sbmc_demo`:
it targets the live school's slug and is not the isolated review setup.

December 3 cleanup: visible school name is South Bay Music Conservatory; template,
location, room and lesson names have no Review Demo/Sample prefixes. The internal
slug/account and demo safety flags remain intentionally isolated. Staff branding
controls are business name, brand color, sign-off and Base color/White background.
Fonts, text/accent colors and logo are operator-managed preset values, not extra
staff controls. Removing controls does not erase saved theme values or templates.
The local label cleanup preserved template subjects/bodies and all other schools.
Future live branding promotion must be separately approved and branding-only;
never run the review/demo seeder against live SBMC or replace Emily's templates.

### Demo Trial Intake and Checkout

The isolated local trial form remains available at
`http://127.0.0.1:8002/schools/south-bay-music-review/lead/`.
The older `/demo/sbmc-demo/` pages still target `south-bay-music`; do not use those
links to present this isolated trial experiment. Only the isolated review opts in.

Owner-confirmed order: instrument, matching teacher, that teacher's available
times, payment, confirmation. An optional Any teacher shortcut can be considered
later; it is not needed for the first version. Existing live configuration mentions
30 minutes/$30; treat these as provisional until Emily confirms current policy.

Reuse: lead form/custom instrument field and validation; LessonBookingOffer,
teacher availability and signed slot selection; shared payment provider transport,
account selection and existing payment collection UI. Do not fabricate reservations
or duplicate payment processing to bypass the lesson domain's missing lifecycle.
The new opt-in adapter creates held lessons and uses the existing account-bound
checkout attempts, provider transport, immutable ledger and recovery worker.
Verified payment confirms the lesson; verified expiry releases it. Unknown
provider outcomes retain capacity and reuse the same attempt. Late payment with
a capacity conflict is recorded for review, never silently discarded or presented
as confirmed. Legacy staff/family offline previews retain their existing behavior.

Configuration: `scheduling.workflows.demo_trial_checkout: true` plus
`lesson_self_booking: true`, an active `is_demo` school and a demo deployment
(or DEBUG local preview) are required. Production is refused. The lead form's
`booking_instrument_field` and `booking_subjects` map its options to existing
lesson subjects independently of display labels. No school-name branching.
Contact snapshots are stored server-side. Embedded handoff uses a short-lived,
hashed token in the URL fragment, exchanged for access in one browser; it contains
no personal data. The next screens reuse the lead form's configured stylesheet.

Apply additive `scheduling.0068_demo_trial_checkout` (depends on `core.0085`).
`prepare_school_review` adds eight configured teacher/instrument offers at $30;
it preserves existing offers, schedules, template content and preferences. It
does not enable any payment account or copy local credentials to another environment.
The existing operator Payment Accounts form must explicitly enable a Stripe
`platform_demo`, `test` account for this review school using the configured
`PAYMENTS_STRIPE_TEST_ACCOUNT_ID`. Hosted demo also needs the test secret key,
webhook signing secret and card-only `PAYMENTS_STRIPE_TEST_METHOD_CONFIG`.
Reuse the existing Stripe test webhook and `reconcile_booking_payments` job.

Local has no Stripe test checkout credentials/account, so its submit stops with
an honest unavailable message and keeps the inquiry without creating a lesson.
The owner approved controlled provider-response tests now and actual Stripe
verification after an approved main push. No push is authorized by this work.
Before presenting hosted demo: verify success, decline, cancel/return, retry,
webhook/worker recovery, capacity expiry and displayed paid totals. Live SBMC's
redirect, credentials, templates and feature flags must remain unchanged.

Verification: 443 targeted tests passed (`test-results/trial-checkout-20261203-131232.*`).
Chrome desktop 1440x1000 and phone 390x844 CSS-pixel checks covered intake,
instrument filtering, dates/times, contact handoff, missing checkout configuration
and rendered payment states. No physical-device, virtual-keyboard or actual
Stripe checkout claim. Temporary local inquiries were cleaned up precisely.

After an approved demo deployment, use `provision_configured_school` with school
`south-bay-music-review`, environment `demo`, an approved admin email and a strong
initial password supplied through `PONTORA_INITIAL_ADMIN_PASSWORD`. Then run
`seed_hosted_enrollment_demo --school south-bay-music-review --dry-run`, inspect
the result and repeat without `--dry-run`. Never reuse the local review password
on hosted environments. These hosted steps completed December 3: 24 applications,
24 inquiries, six teachers, 48 regular one-hour lessons, three 30-minute trial
examples and eight trial offers. The public entry is
`https://demo.mypontora.com/schools/south-bay-music-review/lead/`.
The existing shared Stripe test account is explicitly enabled; automatic email
delivery remains off. Hosted testing found a form-redirect CSP issue, corrected
in deployed revision `957941a`. All five CI jobs passed. A fictional Morgan Ellis
trial then completed Stripe test checkout and returned to the branded confirmed
booking with $30 paid and $0 balance. Desktop and 390x844 phone layouts were
checked; production stays pinned and unchanged. This check adds one inquiry and
one confirmed trial to the initial sample counts. Detailed evidence is tracked
in `docs/release-tracker.md`.

Recipient exclusion, school-scoped student/contact suggestions, additional email
addresses and Sent email detail are implemented locally. Resend reopens the saved
message and recipients for review, as approved by the owner; it does not send or
retry automatically. Existing protected sending and school-themed preview components
are reused. These controls remain behind the existing tags/Broadcast permissions;
live SBMC activation requires approval. See the December 3 release-tracker entry
for targeted/manual verification and remaining release checks.

## Priority and Scope

Bring two customer-facing outcomes forward within the modular workspace plan:

1. Internal student tags and tag-filtered Broadcast, using existing screens/services.
2. Teacher availability and public trial selection in a separate SBMC-style demo.

Finish only the bounded demo presentation corrections needed for those workflows.
Do not wait for a complete People redesign, general-purpose Inventory or expanded
reporting. Equally, do not disguise new data/access/sending behavior as cosmetic.
Existing SBMC and Plushie functionality remains unchanged by default. Live feature
activation and replacing SBMC's MakeMusic redirect require separate approval.

## What Emily Asked For

Internal groups such as a teacher's studio, Monday students and age-based group
classes, then the ability to send a group message to those groups. These are
audience tags, not email merge fields such as `{{first_name}}`.
The quoted thread also mentions duplicate applications and website work. It
reports that retry protection was added; this planning pass has not independently
verified that historical fix or its deployment. Preserve legitimate repeated
applications, multiple children and payment evidence. No automatic record merging.

## A. Tags and Group Messaging

### Staff Experience

- Add a compact internal Tags field to the existing student/application detail.
  Search/select existing tags; authorized staff may create a named tag there.
  No additional student profile screen is needed for the first version.
- The owner subsequently approved an optional Tags column in the existing Columns
  menu, hidden initially. Do not add labels beneath student names.
  Add a compact filter and bulk Add tags / Remove tags, keeping the list
  uncluttered. Emily can select Monday's students once and tag them together.
- Tags in the current Broadcast audience controls always include anyone with at
  least one selected tag. The owner removed the Any/All choice December 2 for a
  simpler first version. Existing program filters still narrow the audience.
- Preview matched student records and distinct destination email addresses before
  sending. The final rendered message and recipient list remain inspectable.
- Put occasional tag rename/archive management under Settings -> General -> Tags
  using shared settings components. Daily filtering and assignment stay on
  Submissions; do not make staff visit Settings to update student groups.
  Avoid a separate tagging dashboard or nested taxonomy.
- Keep tag labels/internal notes out of customer-visible emails and public forms.
  A school's own tags must never appear in another school's searches or exports.

### Smallest Safe Data Design

- Reuse existing records and Broadcast. A school-scoped Tag definition plus explicit
  assignments to enrollment/student records is additive; validate ownership and
  normalized name uniqueness, prevent duplicate assignments, and audit changes.
- The first release should tag the student's existing enrollment/application record,
  not the guardian email, household or every application with a similar name.
  SBMC currently works from these records; universal student identity does not yet
  exist in core. This limitation must be clear, not presented as cross-year identity.
- Do not automatically carry tags to a fresh annual application. Later explicit,
  verified student linking can preserve/copy tags, with staff confirmation. Before
  implementation, confirm whether annual carry-forward is essential to Emily's
  first release; if it is, estimate that linking as its own small prerequisite.
- Avoid comma-separated tags in application JSON and avoid a speculative generic
  tagging framework. Leads tagging can follow if requested, with explicit source
  semantics rather than treating parent leads as student records.
- Extend the existing validated capability mechanism with a default-off tagging
  capability (final key selected during implementation). Broadcast remains a
  separate required capability for sending; viewer/editor/owner checks remain.
- Apply school/source/status/program/tag filtering before email deduplication.
  Reuse the existing audience builder for preview and send. Empty tag selection
  retains old behavior; invalid, archived or foreign tag IDs must not broaden
  an audience silently. Review/count again when audience inputs change.
- Preserve immutable send-time recipient/filter/tag-label snapshots so renaming
  or removing a tag cannot rewrite historical message meaning.
- Sibling case: two tagged students may share a destination. For the new tagged
  audience mode, show both matches but send one group message per email. Define
  multi-student merge-field semantics explicitly; do not silently personalize
  using an arbitrary child's record. Default to contact-level greetings or an
  explicit joined student-name field. Preserve existing untagged SBMC behavior.
- Query counts must remain bounded: use database filtering/prefetching, not one
  tag lookup per row or one remote call per recipient during audience preview.

### Manual Tags vs Schedule-Derived Groups

Manual labels are suitable while MakeMusic owns actual schedules. They can become
stale and should not be represented as live schedule membership. Once Pontora is
the scheduling authority, teacher/day/class/age criteria can become saved dynamic
audiences using authoritative dates and records. Do not create both a manual
Monday label and an automatic Monday group with indistinguishable behavior.
No rule-builder or automatic age-band updates are required for the first release.

### Verification and Demo Acceptance

- Targeted model/form/view/migration tests: tenant isolation, roles, name collision,
  assignment add/remove/rename/archive, bulk actions, selected-tag matching combined
  with existing filters, stale selections, multiple applications and siblings.
- Preview/send parity, recipient deduplication, correct personalization, historical
  snapshots, retry behavior, and unchanged no-tag Broadcast flows. Retain all
  existing delivery and access guards; no real messages during routine tests.
- Desktop/phone UI: single and bulk tag assignment, readable tags, keyboard/touch
  selection, filter counts and exact recipient/message preview. Verify SBMC
  tagging off and Plushie unchanged. Test at agreed data volume/query budget.
- Demo checks: use temporary assignments with overlapping tags and test siblings
  sharing a guardian address. No automatic seed tags; staff create their own.
  Preview/capture only by default;
  any actual demo send must use an explicitly controlled test recipient.
- This is targeted school communication, not a claim of Mailchimp replacement.
  Marketing automation, subscription preferences, suppression/bounce handling and
  campaign analytics need a separate readiness review before promising that scope.

## B. Teacher Availability and Trial Booking Demo

### Live Flow Observed December 1, 2026

SBMC is an established live client, not a trial customer. The owner's authorized
test on `https://www.sbmusicconservatory.com/trial` confirmed the embedded Pontora
form collects email, phone, student name, optional age and instrument. Submitting
Piano Lessons redirected to MakeMusic's 30-minute, $30 piano trial calendar with
teacher and time selection. No time was selected and no booking/payment was
completed. The inquiry used `pontora-trial-test@example.com` and student name
`Pontora Test - Please Ignore`. At the owner's request, the synthetic production
Lead (ID 109) was deleted December 2 after dependency checks. Exactly one Lead
was deleted; no other records were deleted. Production audit entry 1850 records
the cleanup. Previously sent notifications were not recalled.

Use plain language: the proposed change lets parents choose and reserve a trial
time in Pontora instead of continuing to MakeMusic. Preserve the existing
information-first flow and retain an inquiry when scheduling is not completed.
Any replacement remains demo-only until separately approved for live SBMC.

### Proposed Experience

Staff uses existing Teachers & availability to set working hours, time off,
instrument/lesson type, duration, room and published trial offers. Families select
an instrument and eligible teacher (or view available teachers), choose an available
slot, supply student/guardian information once, and confirm. Show available slots,
never other students' names or private teacher-calendar contents.

Reuse the existing trial inquiry form and lesson booking contact fields with a
deliberate handoff/prefill mapping. Do not add a second independent lead capture or
ask families to re-enter the same details. Establish the lead/booking relationship
without assuming that an inquiry alone is a confirmed booking. Confirm the desired
step order and whether an abandoned slot selection should retain an inquiry.

### Verified Existing Foundations and Blockers

- `scheduling/appointments.py` already uses availability, closures, notice/horizon
  limits, timezone/DST validation, signed expiring quotes, booking locks/rechecks
  and idempotent confirmation. Reuse these; do not build another slot engine.
- Teacher/service/room and offer configuration already exist in lesson models,
  forms and setup views. Use their current permissions and shared visual components.
- `preview_enabled()` requires DEBUG plus BOOKINGS_LESSON_BOOKING_PREVIEW.
  Public booking is therefore not currently a normal hosted feature switch.
  A hosted demo requires an explicit environment-and-school-scoped rollout gate,
  security/delivery review and tests; never enable DEBUG on a hosted environment
  to expose this workflow. Staff setup availability does not prove public readiness.
- Current offers describe fees as collected by the studio; local payment entry is
  explicitly a test facility. Do not represent this as working online trial payment.
- SBMC's YAML inquiry completion currently redirects to instrument-specific
  MakeMusic URLs. Keep those exact live defaults until the owner approves cutover.

### Isolation and Release Gate

- Prepare an isolated SBMC-style demonstration school and ordinary staff login via
  existing provisioning, with fictional students/teachers and useful future dates.
  Do not enable scheduling on the live SBMC school or rename/copy live identities.
- Local owner review first, then exact-revision tests/CI and an approved demo push.
  The user's requested demo is the destination, not authorization to bypass release
  checks or deploy production. Keep customer delivery and charges disconnected;
  optionally demonstrate delivery to an explicit controlled test destination.
- Prove demo gates deny production, other schools and disabled capabilities. Test
  concurrent booking, stale slots, time off, DST, instrument/teacher restrictions,
  retry confirmation, cancellation/rescheduling and permission boundaries.
- Actual calendar source is a cutover decision. Pontora cannot prevent conflict
  with a lesson held only in MakeMusic. Use exclusive trial blocks for an initial
  pilot, or verified synchronization/import and an agreed schedule owner. Do not
  promise synchronization that has not been implemented and verified.
- Emily's review should confirm workflow and availability ownership, teacher
  maintenance, trial fee collection, notifications, rescheduling/cancellation and
  family usability. Pricing/upsell discussion follows demonstrated value; do not
  describe a preview-only flow as production-ready scheduling.

## Delivery Sequence

1. Agree the record-level tagging/carry-forward scope and demo success cases.
2. Implement tags + existing Broadcast filtering as the first focused feature;
   correct only the shared UI issues necessary for this experience.
3. Prepare teacher availability and trial-flow demonstration from existing services;
   implement and verify the hosted-demo gate as a separately reviewable batch.
4. Obtain local owner approval, publish the approved demo revision, verify hosted
   behavior, then collect Emily's feedback. Live activation remains a later step.

## Detail-Page Batch (Local Review)

- Owner-approved layout: right-hand Tags section on desktop; directly beneath the
  record header on phones. Searchable checkbox picker and Apply, plus removal
  from the assigned tags. No explanatory carry-forward promise or Staff only label.
  Typing an unmatched name selects a new-tag option; Apply or Enter creates and
  assigns it through the existing endpoint. Partial matches do not auto-create
  tags; an administrator can explicitly select the new-name option when needed.
- Reused `submission_detail.html`, shared school layout/controls, existing editor
  permissions, CSRF protection and audit logger. No enrollment, booking or email
  workflow duplicated. Tags remain separate from public application JSON.
- `student_tags_enabled` is operator-only and defaults off for every plan. Only
  Enrollment Request Demo was enabled in the existing local preview database.
  SBMC/Plushie flags remain off and hosted settings are untouched.
- Additive migration `core.0080_student_tags` creates school-scoped definitions
  and explicit application assignments; no data backfill, identity merge, or
  automatic carry-forward. Normalized names are unique within a school.
- Concurrent stale replacements are rejected; updates/removals and auditing are
  transactional. Disabled schools do not query tags or load the new UI assets.
- Browser checks: Chrome desktop 1440x1000 and phone emulation 390x844 CSS pixels;
  create/search/select/apply/remove, Escape dismissal, persisted selection and
  no document overflow. New touch targets are 44px. No physical-phone or virtual
  keyboard claim. All local review tags were removed December 2; no migration,
  seed command or application default creates tags. Administrators add their own.
- Final targeted results: 81 Python tests passed (tags, migration, existing
  submission actions/notes and feature flags), plus five JavaScript picker tests.
  Includes tenant/role boundaries, stale updates, invalid input, escaping, audit
  rollback, unchanged migration data/defaults and bounded tag-query counts.
  Logs and JUnit output: `test-results/student-tags-targeted.*` and
  `test-results/student-tags-js.log`. Migration model drift check passed.
- December 2 refinement adds Tags to the existing Columns menu, hidden by default
  and remembered per school in the browser. One tenant-scoped prefetch serves
  the displayed rows; disabled schools issue no tag queries. This is column
  visibility, not audience filtering. Browser-verified Enter/Apply, matching,
  checkbox selection/removal, Escape, reload persistence, mobile horizontal table
  scrolling and 44px picker/menu targets at 1440x1000 and 390x844 CSS pixels in
  Chrome. Temporary UI-test tags were removed; hosted environments unchanged.
- Refinement targeted checks: 129 application tests, one migration test, nine
  JavaScript tests. Logs, revision/fingerprint and completion status are in
  `test-results/student-tags-refinement-20261202*`. No full regression started.
- Bulk assignment, filtering records by tag, tag management and Broadcast matching
  are not implemented by this batch. Prior full regression does not cover it.

## Broadcast Batch (December 2, Local Review)

- Reuses the existing compose page, audience builder, preview, mail service and
  history models. Tags use the existing capability and school-owned definitions.
  No new schema, seeded tags or customer-name branches. Only the local Enrollment
  Request Demo record has Broadcast enabled; SMTP is blank and the existing
  preview settings use in-memory mail. Hosted flags and live clients are unchanged.
- Select Submissions, then tags. Anyone with a selected tag is included; the
  initial Any/All control was subsequently removed at the owner's request.
  Program filters intersect the
  tag selection. Tagged audiences cannot include Leads; this prevents untagged
  leads broadening the selected group. Empty tags retain existing source behavior.
- Invalid, foreign, deleted and capability-disabled tags fail closed on compose,
  audience API, preview and send. Drafts are school-scoped. A signed, 30-minute
  preview fingerprint requires review again after message, recipient, tag label
  or matched-record changes. This is not a background mailing queue or exactly-once
  delivery guarantee; existing Broadcast concurrent retries/crash recovery need
  separate hardening before live activation of this batch.
- Filtering happens before email deduplication. One shared address gets one email;
  preview lists matching students and `student_names` is available as a merge field.
  Conflicting household fields are blank instead of choosing an arbitrary child;
  conflicting first names use `there`. Recipient matches and tag labels are saved
  in existing JSON snapshots. Untagged personalization remains unchanged.
- Browser checks at Chrome 1440x1000 and 390x844 CSS pixels: Leads actions side by
  side, contained horizontal table scrolling, Broadcast tag selection, ANY/ALL,
  restored drafts, recipient-specific preview, stale-preview send rejection,
  local captured send and expandable history. Temporary Casey assignments restored;
  owner-created tags/other assignments preserved. No physical-device claim.
- Remaining after the December 2 readiness increment: explicit cross-year
  student linking/carry-forward (deferred), and approved hosted/live
  activation. Lead tagging and automatic schedule-driven groups are later scope.
- Final targeted results: 90 tests passed. Durable log, JUnit, revision/fingerprint
  and exit status: `test-results/broadcast-tags-20261202-130913.*`. No full regression.
- Simplification follow-up: 93 targeted tests passed, recorded in
  `test-results/broadcast-tags-20261202-142649.*`. Removed the matching selector
  and badge, verified union matching and one captured email per distinct address
  for overlapping tags/shared households, and rejected old intersection previews
  before a wider send. Desktop/phone picker, preview and tag removal rechecked.

### December 2: List Filtering and Bulk Assignment

- Implemented locally: Tags beside Submissions search; matching any checked tag,
  combined with current workflow/status/program/search filters. Sorting, search
  and both CSV export paths preserve tag scope. No Any/All control.
- Existing row selection bar now offers Add tags / Remove tags. A compact dialog
  reuses the detail picker's search/checkbox controls and shows the selected
  submission count. It changes only checked tags, never replaces all assignments.
- School/capability/role and CSRF guards, atomic rollback, duplicate/no-op safety,
  missing/foreign selection rejection, 200-row limit and bounded read queries
  covered by targeted tests. No new schema, seeds, emails or live activation.
- Settings -> General -> Tags houses management in the following increment.
  Daily assignment/filtering stays on Submissions. Annual linking and live release
  review remain pending; tagged retry protection is completed below.
- Verification: 166 targeted Python tests and 11 picker tests; desktop Chrome
  1440x1000 and phone emulation 390x844. Local test assignments restored; existing
  tags retained. Logs/fingerprint/status: `test-results/submission-tag-actions-20261202-*`.
  No full regression or physical-device claim.

### December 2: Settings Tag Management

- Implemented locally below School Info in General: Add tag, inline Rename,
  Archive, and a collapsed archived list with Restore. Uses existing school tags,
  settings controls, editor permissions, capability gate and audit service.
- Archive never deletes assignments. Existing labels remain visible/removable
  on their applications; archived tags cannot be newly assigned or selected for
  list/Broadcast filters. Stale filters fail closed. Restore re-enables selection
  of the same definition. Renaming preserves assignments and sent snapshots.
- No seeded tags or capability changes. Additive migration 0081 preserves data
  and flags; applied only locally, still required in the approved release batch.
- Verified 235 Python and 11 picker tests, plus Chrome desktop 1440x1000 and phone
  emulation 390x844. Temporary local tag removed, existing assignments preserved.
  Logs/revision/fingerprint/exit: `test-results/tag-settings-20261202-214717.*`.
  No full regression, mail, deployment or physical-device verification.

### December 2: Scale and Tagged Send Readiness

- Settings searches both active and archived tags, with 25 per page. Duplicate
  create shows the existing definition instead of a dead-end error; archived
  matches offer explicit Restore. No silent reactivation or sample tags.
- Submissions displays two labels plus +N more in a contained dialog. Existing
  searchable assignment/bulk/filter pickers stay scrollable. Broadcast adds search,
  retains hidden checked selections and excludes archived choices.
- Tagged sends reserve one database-unique identity and recipient snapshot before
  sending. Repeat/concurrent requests cannot resend that action. Confirmed outcomes
  persist; uncertain delivery is marked unconfirmed and remaining recipients are
  not attempted. No automatic retry of uncertain SMTP outcomes. A deliberate new
  compose action can still send another broadcast, so staff must check history/logs.
- Uses existing rendering/delivery and history/audit services. Untagged sending
  remains unchanged, including its existing retry limitation. No live feature
  activation. Migration 0082 is additive and preserves existing sent history.
- Verification: 247 Python and 11 picker tests passed, with final run evidence at
  `test-results/tag-readiness-20261202-221145.*`. Desktop Chrome 1440x1000 and phone
  emulation 390x844, 100 temporary school tags, searched multi-selection and one
  captured local send. Temporary data removed, original assignments retained.
- Local first-release work is ready for owner review. Hosted SMTP/demo acceptance,
  CI and exact-revision production approval are still required; see the current
  activation gates in `docs/release-tracker.md`. No full regression requested/run.

### December 2: Combined Settings Tag Control

- Replaced separate Search/Add inputs with one Search or add tag field. Live search
  includes active/archived tags across pages; exact matches suppress Add. Unmatched
  names can be added with Enter, but partial searches require explicit Add.
- Existing management validation, permissions, CSRF and persistence are reused.
  Archive/Restore and student assignment behavior are unchanged.
- Verified 169 Python and 16 JavaScript tests, plus Chrome desktop 1440x1000 and
  phone emulation 390x844. Final evidence: `test-results/tag-combined-20261202-222631.*`.
  Temporary local tag removed; no live settings, migration, email or deployment.
