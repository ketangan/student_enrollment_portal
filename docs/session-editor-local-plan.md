# Shared Trial and Private Session Editor

## Group Editor Extension: December 4 Local Review

Group sessions reuse this modal and controls, but keep the existing Session and
reservation domain instead of creating LessonSeries or another enrollment system.
The program catalog, student picker, permissions, availability planning, booking
capacity locks, cancellation and impact-review services are reused. The intentional
difference is a multi-student roster and occurrence-specific class name/capacity.

New groups may be empty. All selected students are assigned to every new recurring
occurrence, with all dates validated before committing. Editing affects only the
selected occurrence. Capacity counts include protected legacy reservations; room
capacity is participant capacity, not teacher/adult occupancy. Payment-history and
unlinked bookings cannot be removed through the simple roster control. Program is
locked once booking history exists; teacher changes retain an audit snapshot.
New sessions remain unpublished and free internal roster assignments do not alter
existing payment/publication settings or send new messages.

Migration 0076 adds nullable student identity links and a class-name override only.
No legacy identities are guessed or migrated. Local activation and rollback details
and verification results are recorded in docs/release-tracker.md. No hosted changes.

Status: implementation in progress. Owner clarified one student per Trial occurrence
and one student per Private series, then authorized continuation. No further approval
is pending for this agreed scope. Data foundation and staff modal implemented;
public booking integration is not complete. Staff modal activation is local SBMC only.
Scope: existing SBMC local review, port 8002 only. No push or deployment.

## Approved Public Booking Requirement

Open Trial sessions are the source of customer-facing trial times, subject to
existing publication and payment policies. Open Private sessions remain staff-only.
The previous proposal to keep all open sessions outside public booking is superseded.
Student search/list results are program-filtered; display name and contact email,
not program labels or invented levels. Existing historical selections are preserved.

## Supporting Schema Decision

Inspection of `appointments.confirm_booking` and `trial_checkout` confirms that
`LessonBooking.series` is one-to-one, idempotency uses the series submission key,
and checkout preparation/settlement calls `series.occurrences.get()`. Simply making
the student nullable cannot support several independently booked trial occurrences
or multiple customers' expired checkout histories for a reusable open slot.

Approved supporting extension: an occurrence-level booking/hold relationship
with a single active claim enforced under the existing tenant lock. Preserve prior
claims, contact snapshots, orders and payment attempts. Quotes and idempotency must
identify the occurrence and claim, not reuse the recurring series key. Existing
bookings retain their original series linkage and legacy path. Do not rewrite a
previous customer's booking to serve a later customer.

Expired checkout must release only its own active claim after payment reconciliation.
A delayed successful payment for an old claim cannot displace a new customer or
confirm the slot twice; retain payment evidence and use the existing review path.
Notifications and family access resolve the claimed occurrence and its student,
not the first occurrence or a series-wide student overwritten by another booking.

Also required: a verified relationship between scheduling student
and enrollment submission. Reuse explicit booking-enrollment links as evidence;
report unlinked/ambiguous records and never auto-match names or email addresses.
The link is tenant-validated, audited and does not introduce another student catalog.

## Verified Constraints

- `LessonSeries.student` is required. Its writer snapshots student and household
  names; calendar, teacher/room dashboards and impact reviews read these relations.
  Making only the picker optional would fail persistence and downstream rendering.
- `teacher_formats.series_format` identifies trials through their source booking.
  An unbooked trial therefore needs an explicit scheduling format independent of
  payment or public booking records.
- `SlotCalendar` already accepts a missing student for conflict checking and
   reserves teacher/room time through lesson occurrences. Reuse it, not placeholders.
- Existing series repeat on one weekday every one/two weeks. `plan_dates` handles
  explicit dates, but closures produce skipped rows. The requested editor needs
  multi-weekday expansion and all-or-nothing validation, without changing legacy callers.
- Workshop `Session` supports empty capacity, but requires an Offering and uses
  reservation workflows. Routing private lessons through that model would mix
  billing/roster semantics and create parallel lesson implementations.
- `Submission.program` supplies a real program relationship. Scheduling students
  do not have a universal enrollment identity link. The existing explicit
  `LessonSelfBooking.enrollment_submission` relationship covers only linked bookings.
  Neither names, email addresses nor tags reliably establish student identity.

## Proposed Implementation

1. Extend the existing lesson model with optional student assignment and an explicit
   private/trial format. Preserve existing required-student behavior for legacy
   callers through service validation. Backfill formats using proven booking
   relationships, including replacements; report ambiguous lineage rather than guess.
   Preserve existing snapshots, orders and payment evidence. No dummy students,
   Offering duplicates or automatic publication.
2. Add validated opt-in configuration for this editor, enabled only locally for
   SBMC review. Creation reserves teacher and room time without starting checkout
   or sending email. Eligible published Trial occurrences become customer choices;
   Private occurrences do not. Attaching a student
   uses the existing conflict locks and cannot double-reserve the same occurrence.
3. Reuse lesson occurrence generation, conflict validation, signed previews,
   idempotent writes, cancellation and replacement history. Add explicit weekday
   recurrence input and validate every date before atomic creation. Keep existing
   callers' closure handling unchanged. Reject unsupported edit scopes visibly.
4. Reuse modal layout, program buttons and recurrence summary controls. One shared
   editor presents Trial/Private with their existing colors. Resource suggestions
   recompute over the entire requested date set; unavailable eligible options have
   disabled states and reasons. Save rechecks availability under existing locks.
5. Add bounded student search. Program-specific enrolled lists must use verified
   enrollment identities. Reuse explicit links where present; add a durable verified
   enrollment-to-scheduling-student mapping for other records rather than silently
   matching names. Ambiguous identities require staff resolution. No fabricated
   levels or placement labels; existing students remain searchable.
6. Editing retains historical snapshots. Assignment, format, duration and program
   changes must respect attendance and payment constraints; do not silently move
   paid bookings to another student. Single-occurrence changes preserve series
   history. Existing SBMC single-occurrence policy remains authoritative.

## Verification and Rollback

- Targeted migration, tenant/permission, legacy caller and null-student consumer
  tests; multi-date conflicts, closures, DST, buffers, retries and concurrent saves.
- Verify open sessions occupy resources but trigger neither public publication nor
  payments/email; attaching a student, editing/cancelling and paid-booking protections.
- Check enrolled picker counts, identity ambiguity, pagination and query scaling.
- Desktop/phone modal scrolling, keyboard operation, resource states, calendar
  refresh and retained date/filter selection. No full regression unless requested.
- Schema migration on existing local preview only after approval. No deletion of
  data. Disabling the editor must still render existing open sessions safely;
  do not reverse optional-student schema while open rows remain.
- Hosted rollout, other demos and production remain separately gated and unapproved.

## Implementation Checkpoint (December 4)

- Migrations 0074/0075 applied to local preview only. Series student can be null;
  explicit trial series cannot hold a series-wide student. Occurrence student is
  separate. Blank format preserves legacy behavior without rewriting existing data.
- TrialSessionClaim records are protected from deletion through their foreign keys,
  retain order references, and enforce one active claim per occurrence plus unique
  retry keys. No checkout adapters or public claim endpoints are connected yet.
- LessonStudentEnrollment stores verified identity links. The bounded student
  lookup uses those links or existing explicit booking/application links, selected
  program and Enrolled status, returning name and contact email only. No API endpoint
  exposes it yet; callers must check enrollment and scheduling permissions.
- Calendar, room/teacher removal reviews and conflict readers support occurrence
  assignments and open-session labels. Legacy records retain existing behavior.
- Local preview contains 43 legacy series, zero explicit new series, zero claims
  and zero new enrollment links after migration. No identity matching or data seeding.
- 239 targeted tests passed, including schema preservation, independent students,
  concurrent claim uniqueness, picker query count/scoping and existing checkout.
  Manual smoke checks confirm existing Calendar and Rooms still load after restart.
- Remaining: authorized shared modal/API, verified-link management/migration report,
  atomic recurrence writer and edit/cancel adapters, resource availability responses,
  public open-slot listing and payment/hold settlement, notification/family readers,
  mobile/desktop interaction checks and full targeted workflow verification.
- Feature is NOT ready for user acceptance. Keep current staff/public flows in place.
  No push/deployment/full regression. Never reverse schema after creating nullable
  assignments or claims without first resolving those records.

## Staff modal checkpoint (December 4, later update)

- Shared Calendar create/edit modal and authorized student API are now implemented
  behind `scheduling.workflows.session_editor`, enabled only for local SBMC review.
  This supersedes the staff-modal pending items in the earlier foundation checkpoint.
- Programs, optional student selection, resource availability, recurrence preview,
  atomic creation, replacement edits and existing cancellation review are connected.
  New Private sessions default to 60 minutes; Trials to 30 minutes. Existing saved
  durations remain unchanged. Trial recurrence does not assign one student across
  the series; Private series can carry one student.
- Latest targeted run: 218 passed with unchanged source fingerprint recorded in
  the release tracker; 36 JavaScript tests passed. Desktop and phone-emulated Chrome
  checks covered the modal, empty student results, recurrence, resource filtering,
  assigned Private editing, Trial creation, rescheduling and cancellation. Test-only
  occurrence 115 was replaced by 116, then cancelled; history remains intact.
- Local sample students still lack verified enrolled-program links. Populated
  name/email results were tested with linked fixtures, not manually against invented
  local identity matches. Physical-device and other-school manual checks are pending.
- Public open-session listing, per-occurrence checkout/hold settlement and related
  delivery integration remain unfinished. Existing public trial booking is unchanged.
  This is a staff UI review checkpoint, not acceptance of the complete public flow.
- Local review: `/bookings/south-bay-music-review/school/schedule/?view=calendar`
  on port 8002. Use New > Trial lesson / Private lesson, or click a future lesson.
  Roll back the UI by disabling `session_editor`; retain schema and history.
  No push, deployment or full regression has been performed for this checkpoint.

## Form correction checkpoint (December 4)

The local staff picker now reads selected-program Enrolled applications as well as
verified scheduling identities. Unlinked applications are selectable without any
GET-side writes. On successful session save, an explicit scheduling identity/link is
created atomically; existing links are reused, never inferred by matching names or
emails. This supersedes the empty-local-picker limitation above. Existing standalone
sample scheduling students are not silently merged with applications.

Both forms select the first program, retain selected resource values for meaningful
server conflict errors, show a single recurrence End date, and support Cancel change
without removing the assigned student. Targeted verification: 225 Python tests and
39 JavaScript tests passed; desktop and phone-emulated checks passed. See release
tracker for run fingerprint, manual checks and rollback. Public checkout integration
is unchanged and remains pending; nothing pushed or deployed.

## Time Control Reuse Checkpoint

Trial and Private add/edit now use the existing native time input and numeric
duration pattern, not fixed option lists. Existing precise values and validation
are retained; finish time responds to typing. Final targeted verification: 104
Python and 40 JavaScript tests passed, with desktop/phone-emulated UI inspection.
See the release tracker for the exact fingerprint and limitations. Other workshop
and party dropdowns select existing bookable slots and remain unchanged for review.

## Inline Validation Checkpoint (December 4)

The shared opt-in session editor uses SessionEditorForm for read-only validation
requests as well as saves. Location timezone determines today's date and the
existing 180-day horizon. Date picker limits are presentation hints; typed dates,
future start times, reversed ranges and all existing rules are checked server-side.
Blur/change responses update touched or populated fields without exposing empty,
untouched required-field errors. Older responses cannot overwrite newer input.
Use today changes only the date, then rechecks dependent fields and availability.

Field errors appear beneath retained inputs with accessible associations, a red
border/background and an icon. Group invalid submissions retain staged student
selections, including when resource validation fails. Validation never saves or
notifies; Save still performs transactional conflict/capacity checks.

Verification: 115 targeted backend tests and eight JavaScript tests passed. See
release tracker for the exact run fingerprint and desktop/phone-emulation scope.
Local testing: Schedule > New > Trial lesson, Private lesson or Group class; type
a past start, leave the field, use Use today, then check a past time, reversed end
date and invalid duration/capacity. Repeat on an existing session without saving.
No push, deployment or full regression. No data rollback required; revert this
presentation/validation change while preserving capability settings and records.

## Compact Calendar Checkpoint (December 4)

The same shared calendar now renders the reference-style school layout under the
existing compact_schedule flag. Reuses existing authorized event queries, native
teacher/room filter form, vendor overlap layout, editor links and save refresh.
The program selector uses SchoolProgram IDs; event metadata is loaded with joins,
not per-event queries. Format/program filters operate on the returned date window;
the older List remains server-filtered by teacher/room only. No second calendar or
editable catalog was introduced. The normal booking calendar defaults are intact.

Slot clicks use the location timezone for the future-time check and prefill the
existing editor without saving. Server validation remains authoritative. Calendar
hours are display defaults with flexible event bounds, not booking restrictions.
No historical records, prices, notifications or publication settings changed.

Review at `/bookings/south-bay-music-review/school/schedule/?range=week&date=2026-12-07`
on port 8002. Check program plus teacher/room filtering, Private/Trial/Group toggles,
Day/Week and the secondary Month/List menu. Click a future empty time and confirm
the editor date/time; Cancel leaves no records. Open existing sessions to inspect
full details, then verify the same flow with phone-sized navigation.

102 targeted Python tests and 42 JS tests passed. Manual Chrome desktop/phone
emulation completed; physical devices, crowded-overlap visual fixture and other
school tablet/phone rechecks remain pending as recorded in the release tracker.
No push or deployment. Revert the presentation patch or disable compact_schedule
to restore the previous toolbar without a data migration.
