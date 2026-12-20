# Unified School Programs

Status: implemented and activated for the existing SBMC local review database only.
Hosted demo, production, Enrollment Request Demo and Plushie are not activated.

## Scope

Forms > Programs becomes the authoritative catalog for the SBMC review school,
locally first and hosted demo only after approval. The owner removed Enrollment
Request Demo from scope. Production and Plushie defaults remain unchanged.
No push, deployment, record deletion, or legacy capacity-policy change authorized.

## Existing Relationships and Reuse

- Reuse SchoolProgram, program CRUD, form option builders, submission program
  references and Broadcast filtering. Preserve school ownership and permissions.
- LessonService currently owns name, subject and duration. Teachers have a
  many-to-many service assignment; series, trial offers and group sessions refer
  to services. Removing its screen alone would not unify these relationships.
- Reuse lesson planning/conflict validation, availability, shared calendar,
  trial intake/access, checkout, payment evidence and notification services.
- Existing series snapshot service/subject/duration. Never rewrite these historical
  snapshots or settled orders when mapping or renaming a program.
- Trial intake currently maps a form value to a configured subject. Replace this
  identity translation with a school-scoped program reference for opted-in flows.
- This original scheduling rollout did not change enrollment capacity. The later
  [Phase 3a enrollment changes](roadmaps/configuration-consolidation.md#phase-3-school-admin-self-service)
  use DB limits for bound catalogs and retain YAML for unbound forms. Neither
  determines a group session's seat limit.

## Stages

1. Establish the existing local preview database and inventory program/service IDs,
   teacher assignments, trial offers, series and group-session references read-only.
   Record explicit mappings and stop on missing or ambiguous program matches.
2. Add backward-compatible program references and scheduling-specific duration
   storage where needed. Do not remove legacy references during rollout. Separate
   scheduling eligibility from public-form visibility and offer publication.
3. Implement a transactional, repeatable mapping command: dry run by default,
   explicit apply, school ownership validation, complete coverage checks and
   refusal to overwrite conflicting prior mappings. Capture before/after counts.
   No name-based automatic merging; compatibility records cannot remain editable
   sources of identity for enabled schools.
4. Update enabled-school scheduling selectors and teacher assignments to Programs.
   Keep regular/trial/group formats and their duration/capacity/payment settings in
   scheduling. Reuse Forms program controls, remove competing navigation and reject
   writes through old service-management URLs for enabled schools.
5. Verify enrollment/inquiries, Broadcast and applicable reports use program identity.
   Preserve scheduling-disabled Forms access and the existing MakeMusic redirect.
6. Run targeted migration, permissions, cross-school, historical-booking, retry,
   teacher eligibility, rename/archive and feature-off tests. Verify desktop/mobile
   UI on the existing server; record browser/viewports and results.

## Deployment and Rollback

Local verification precedes approval to push. After approval, apply additive schema
changes on demo, run mapping dry-run, review it, apply, then enable the scoped policy.
Keep production pinned. Do not enable new public offers or payments implicitly.
Rollback disables the scoped policy and restores previous navigation/callers while
retaining additive references and historical data. Verify compatibility of any new
records before calling rollback safe; do not reverse migrations by deleting data.

## Local Environment (December 4)

The default shell database is not the expected preview dataset: loading School
fails because core_school.email_background_enabled is absent. A narrow read of
existing identity columns finds no south-bay-music-review and only Preschool, TK,
Kindergarten and After School in enrollment-request-demo, with no lesson services.
Resolved by inspecting the running server: port 8002 uses `preview_settings` from
the existing plushumi-integration-preview harness, with database
`pontora_bookings_m1a_preview`. The default shell database is not this preview.
Use that existing environment; do not replace its database or reset sample data.

The read-only SBMC inventory contains service IDs 5 Violin, 6 Piano, 7 Viola and
8 Cello, each 30 minutes, with matching program codes violin, piano, viola and
cello. These IDs are local only and must not be reused blindly on hosted demo.

## Mapping Foundation

Migration 0070 adds nullable protected program references to legacy services;
it does not change callers, labels, duration, assignments or historical snapshots.
`map_lesson_programs --mapping FILE` reports changes without saving. `--apply`
links references transactionally and can be rerun. Its explicit JSON format is:

```json
{"school":"review-school","services":[{"service_id":1,"expected_name":"Piano trial","expected_subject":"Piano","expected_duration_minutes":30,"program_code":"piano"}]}
```

Every existing service must be listed. Invalid school ownership, missing/deleted
programs, stale identity/duration, duplicate IDs and conflicting prior mappings
are rejected. Multiple services can target one program when every mapping is
explicitly supplied with its expected identity and duration. The report lists
these under `shared_references`; it never infers a mapping from similar names.
Production and non-demo
schools are rejected. No programs or scheduling records are deleted or merged.

For activated catalogs, new selectors show each program once using its oldest
active compatibility reference. That ID does not supply a session's format or
duration. Existing editors retain their current reference, including non-primary
references, and snapshots/bookings/offers keep their original links. Instructor
eligibility uses the shared program; existing instructor-service assignments are
retained when saving the same program selection. Unactivated schools still use
exact legacy service eligibility. Scheduling off blocks scheduling routes but
does not clear these references or disable Forms program management.

Hosted SBMC read-only inspection found eight services (9-16), two per program
(51-54). All references were null and catalog activation was false. The reviewed
candidate pairs are Violin 9/13 -> violin, Piano 10/14 -> piano, Viola 11/15 ->
viola, Cello 12/16 -> cello. These are inspection evidence, not authorization to
apply. Hosted activation and mapping still require separate approval; production
is excluded. Rollback of application code must not clear mappings or delete old
services. Keep catalog activation off until the exact hosted dry run and booking
acceptance checks are reviewed.

## Local Implementation and Verification

- `School.unified_program_catalog` is a database-backed operator switch, default
  false. Only local `south-bay-music-review` is enabled. Runtime code never branches
  on that slug or uses demo loading to determine program identity.
- Core migration 0086 adds the switch and independent public-form visibility.
  Scheduling 0070 links existing services to programs; 0071 adds offer duration
  and trial-intake program identity. Existing service references remain protected
  compatibility records, not a second editable catalog for enabled schools.
- Existing Forms program CRUD remains authoritative, including when scheduling
  is off. New programs created through the UI default to hidden on public forms.
  A teacher assignment creates/reuses a compatibility reference, but does not
  publish a trial offer or turn on payment collection.
- Teachers choose Programs. Regular lessons default to 60 minutes; trial offers
  have their own duration (legacy offers retain their existing 30 minutes).
  Group sessions keep their own duration and capacity. Existing occurrence times
  and snapshots are not rewritten. Archived programs are unavailable for new
  selections; existing assignments and bookings remain.
- Trial settings are edited inline in Schedule > Trial settings, reusing the
  existing OfferForm, save_offer writer, protected edits and shared inline editor.
  The former Trial Booking list redirects there; teacher setup has no trial tab.
  The separate Programs tab and Lesson Types editor are unavailable when enabled.
- Enrollment and report aggregations retain their existing SchoolProgram FKs;
  inquiries retain stable program codes; Broadcast retains its existing school-
  scoped program/name filters. No parallel list or messaging pipeline was added.

The explicit local manifest is `docs/sbmc-local-program-mapping.json`.
Run with the existing preview settings, not the default shell database:

```sh
export PYTHONPATH=/Users/njulka/.codex/visualizations/2026/08/07/019fd9a2-8b5e-7f93-84ef-ac4e38c58723/plushumi-integration-preview:/Users/njulka/code/student_enrollment_portal
export DJANGO_SETTINGS_MODULE=preview_settings
venv/bin/python manage.py migrate --plan
venv/bin/python manage.py migrate --noinput
venv/bin/python manage.py map_lesson_programs --mapping docs/sbmc-local-program-mapping.json
venv/bin/python manage.py map_lesson_programs --mapping docs/sbmc-local-program-mapping.json --apply --activate-local
```

The local apply linked exactly four services; repeating the dry run reported zero
changes. `--activate-local` requires explicit apply, DEBUG and a non-hosted
environment. All other schools' switches remain false. Checksums before/after
mapping matched for all 14 programs, 52 leads, 62 submissions, 11 teachers,
43 series, 111 occurrences, 8 lesson bookings, 11 offers, 146 sessions,
140 reservations and 148 payment orders in the existing local database.

Targeted runs, each with revision, working-tree fingerprint and exit status:
- `test-results/sbmc-catalog-review-20261204/`: 436 passed, covering mapping,
  booking/payment retries, concurrency, school isolation, program settings,
  Broadcast, navigation, teacher filtering and scheduling on/off.
- `test-results/sbmc-catalog-polish-20261204/`: 57 passed after final field order
  and program-label refinements. Three JavaScript picker tests passed.
- `test-results/sbmc-catalog-fallback-20261204/`: 134 passed, including live-style
  SBMC MakeMusic redirects with scheduling absent/off/on and embedded forms.
- Fresh-schema tests pass; migration check reports no missing model migrations.
  The existing duplicate jazzmin template-tag warning is unrelated.

Manual in-app Chromium checks: 1280x900 desktop and 390x844 phone emulation.
Inspected Forms/program editing, teacher editor, trial settings, regular lesson
and group class forms, program-based teacher filtering, public inquiry choices,
navigation, and local table scrolling without page-width overflow. No customer
messages or payment charges were sent. Physical phones/virtual keyboards and
real Stripe checkout were not tested in this local-only change.

## Capacity and Fallback Boundaries

### Trial Settings Relocation (Local SBMC Only)

This follow-up is gated by the existing unified catalog switch, enabled only for
the local SBMC review. No new activation or data migration is required. It reuses
LessonBookingOffer records, program-backed service references, existing teacher
assignments, availability and booking/payment services. Duration, price, notice,
booking horizon, start-time interval and publication remain the existing fields.
No trial-only availability period or parallel editable program catalog is added.

Hidden family-booking/make-up options are retained when an enabled school's offer
is edited. New records stay unpublished, public booking off and price zero until
staff deliberately change them. Editing settings does not alter existing lesson
times, booking snapshots or payment evidence. No settings or customer data were
changed in the preview during this relocation; UI validation used an invalid form
and cancelled unsaved edits.

Local review: `/bookings/south-bay-music-review/school/schedule/` on port 8002.
Expand Trial settings, edit an existing row, select a program to check teacher
filtering, and cancel. Add trial settings to inspect unpublished defaults. Check
the family form at `/schools/south-bay-music-review/lead/` and existing teacher
hours. Other schools keep their previous routes and screens.

Rollback of this relocation alone means restoring its navigation/template/view
changes, not disabling the entire shared catalog or deleting offers. Future
deployment requires explicit approval and the catalog deployment steps below;
no hosted environment was contacted for this local change.

Verification: 121 targeted tests passed in `sbmc-trial-schedule-final-20261204`;
181 passed after UI refinement in `sbmc-trial-schedule-ui-final-20261204`; 11
JavaScript editor/picker tests passed in `sbmc-trial-schedule-js-20261204` (all
under `test-results/`, with source fingerprints and exit status). Desktop
1280x900 and phone-emulated 390x844 Chromium checks covered inline editing,
teacher filtering, validation, cancellation, safe defaults, legacy-page redirect
and reachable table/actions with no page overflow. No physical-device or real
payment verification is claimed. No full regression was run.

At this earlier checkpoint, enrollment capacity and auto-enrollment were unchanged.
They do not determine group-class seats. The legacy YAML thresholds were piano/violin
15 and viola/cello 10, excluding Archived/Declined applications. Those warnings
are not booking reservations and were not changed here.

The review YAML already deliberately leaves its external redirect blank when
scheduling is disabled; that local demo shows inquiry success. Live-style SBMC
configuration continues redirecting to MakeMusic, as the targeted matrix verifies.
This work does not edit either configuration or copy production settings.

## Approval and Rollback Procedure

### Teachers Overview

The local SBMC opt-in now uses a master/detail teacher landing page. It reads
existing teacher assignments, the weekly staffing grid and school agenda rather
than keeping another schedule. Search and program counts share the same filtered
teacher set. Add/Edit navigate to the same dedicated compact form. Time off and
session links use the existing routes, permissions, validation and persistence.

The screenshot's "open hours" is deliberately labelled weekly working hours:
availability windows (with effective dates and closures) are not automatically
bookable slots. Overlapping windows are merged in absolute time. Session totals
are bounded to the displayed week and merge overlaps. The next published trial
slot is searched over the next seven days with the existing booking planner,
not inferred from blank calendar space. It does not activate or publish offers.
No teacher deletion or new utilization/booking policy was added.

Local checklist: search a teacher, select a program, select another teacher,
advance the week, open Edit and Cancel, open Add time off and Cancel, follow
View on schedule, and open a session. Check at desktop and phone widths. See
the December 4 Teachers Overview release entry for targeted results and limits.
This step has no data migration. To roll back its presentation, restore the prior
teacher setup routing and remove its new template/CSS/adapter, leaving records
and the rest of the unified-catalog work intact. Hosted rollout needs approval.

### Teacher Creation and Formats

Edit Teacher also uses this dedicated compact page for the locally enabled school.
It prefills existing program/format assignments and hours. Name-only edits do not
rewrite availability. Hour changes use the existing future-effective writer and
booking conflict checks in the same transaction as teacher changes. Existing
unbounded hours retain a blank end date; changing hours requires a future
"Changes apply from" date. Distinct date/location periods and split shifts remain
separate selections. Stale availability or teacher edits are rejected atomically.
No migration or configuration change is needed for this follow-up. Roll back its
view/template routing without deleting availability history. See the compact
Edit Teacher release entry for targeted tests and desktop/phone checks.

The local Add Teacher screen now uses a compact layout with dual time sliders.
These are presentation controls over the existing weekday start/end fields, not
a second availability source. The range label opens precise time inputs. Pointer
movement snaps to half-hours; arrow keys adjust by half-hours from the current
value, preserving a quarter-hour offset. Rendering, toggling days and copying
Monday never round the underlying inputs. Endpoints cannot cross; near a boundary
the moved endpoint clamps to one minute before/after its counterpart. The visible
slider spans 8 am-10 pm. Full-day hours remain supported through exact entry,
without rounding or rewriting off-scale values. Invalid exact entries use server
validation. No JavaScript leaves the exact inputs available as a fallback.
No hours, programs or formats are preselected or saved by this presentation change.

For the locally enabled school, Add teacher is a dedicated page, not an inline
editor. It reuses TeacherForm, catalog assignments and the weekday availability
writer in one tenant-locked transaction. Full model validation also checks the
case-insensitive teacher-name constraint before saving. Required start/end dates
bound the hours; copying Monday affects Tuesday through Friday only. No sample
program, format or weekday is preselected. Email is contact information and does
not grant access or send an invitation.

Scheduling migration 0072 is additive: email and allows_private/allows_trial/
allows_group. Existing teachers receive all three true values to preserve prior
eligibility. New teachers explicitly choose their formats. Program assignments
and formats jointly filter regular, trial and group teacher choices, with server
validation. Existing lessons are not changed by editing formats; rescheduling can
retain its current teacher. Other schools ignore these flags while the catalog
switch is off. Creating a teacher/hours never creates or publishes a booking offer
or activates payment collection.

Verified with 159 targeted Python tests and six JavaScript tests; see the December
4 teacher entry in the release tracker for run fingerprints and manual UI checks.
Migration 0072 was applied only to the existing port-8002 preview database.
Preserve these columns and records on rollback. Old code ignores format limits,
so a forward fix is preferable after staff begin relying on those restrictions.

### Future Hosted Rollout

Local review navigation also opts into `scheduling.navigation.schedule_sections`.
This false-by-default flag displays shared Calendar / Teachers / Rooms
links and removes the redundant teacher button on Schedule. Teacher Add/Edit and
removal review retain Teachers as the active section. Rooms is disabled unless
the separate room-management policy below is enabled. Disable the navigation flag to restore previous navigation without any data
changes; this does not grant scheduling or teacher-edit permissions.

### Local Room Management

The local SBMC review alone enables `scheduling.rooms` with `enabled: true`,
`opens: '08:00'`, `closes: '22:00'`. These are temporary operator-managed opening
hours in each location's timezone, not constants in shared UI. A location-hours
editor remains future work. Existing location-wide lesson closures take priority.
Room availability is not teacher availability or a promise of a bookable lesson.

Migration 0073 is additive: Room equipment, active flag and SchoolProgram links.
No room names, capacities, program mappings, bookings, schedules or payments are
rewritten. Existing unassigned rooms remain unrestricted for compatibility; the
dashboard labels them All programs, and program filters include them. Newly
created rooms require explicit program selection. Existing archived assignments
remain editable without rewriting historical session data.

The Rooms overview reuses the Teachers layout/styles, existing occurrence and
session sources, active reservation claims, and the shared calendar with a room
filter. Hours/percentages use merged scheduled intervals inside the configured
opening window, excluding location-wide closure dates. Draft classes also occupy
the overview; labels say scheduled, not paid or booked. A next room opening means
only an unoccupied room, not a confirmed teacher/program slot.

Add/Edit reuse RoomForm, setup.save_setup, tenant locks, revision tokens, capacity
validation and audits. Program choices use Forms -> Programs. Capacity retains
its existing student/participant meaning and is labelled Max students; teachers
and accompanying adults are not counted. Enrollment capacity is unrelated.
Selectors and server checks reject incompatible programs, inactive rooms and
over-capacity group sessions. Existing scheduling conflict services remain the
authority on teacher, room, reservation and payment-held conflicts. New room-based
lessons/trials and newly timed group classes respect opening hours. Installing the
policy never moves or cancels an existing session or publishes an offer.

Delete is a reviewed retirement, not a cascading delete. Future/in-progress
lessons (including held/review/payment-pending trials), non-cancelled classes,
published booking offers, active claims, reservation occurrences and pending party
requests block removal. All impacts are checked even when lists are truncated.
The final confirmed write locks the tenant, checks again, sets is_active false and
audits. Historical references remain intact. Program restrictions cannot be changed
to exclude future lessons/classes/published offers; existing capacity protections
also remain in place. Removed rooms are hidden in the active room roster/selectors.

Deployment is NOT authorized. After future approval: apply additive migration
0073 after the existing catalog/teacher migrations, inspect room assignments and
open-hour exceptions, then enable only an approved school's policy. Keep other
schools and production pinned. Do not seed assumed equipment or program mappings.
Rollback: prefer a forward fix. Disabling rooms.enabled restores legacy room UI
and ignores suitability/retirement constraints; review retired rooms before doing
so, because legacy selectors can expose them again. Preserve all columns and
relations, do not reverse migration 0073 or delete booking/payment history.

The local review uses `scheduling.navigation.compact_schedule: true` for an
approximately 10% denser Schedule page. This independent presentation setting is
false by default and does not depend on program catalog activation. It reuses the
shared calendar and preserves mobile touch sizes. Disable the YAML setting to
restore standard density without changing scheduling data. No hosted activation
is authorized by the local preview change.

Teacher removal in the local unified-catalog dashboard uses a schedule-impact
review, not physical deletion. Future and in-progress lessons, pending/review
trials (including unresolved payment attempts), assigned group classes and hosted
visits block removal until staff resolve them through the existing screens.
Empty assigned classes also block removal to prevent silently losing staffing.
The review checks all future dates; large lists show the first 100 of each type.
After a clear review, explicit confirmation rechecks conflicts under the profile
lock, sets the teacher inactive, unpublishes their offers and records an audit.
Availability, historical records, payments and separate team accounts are kept.
The active Teachers roster hides the removed teacher. No existing teacher is
removed by installing this change. Restoration is an explicit operator action;
do not automatically republish offers or erase retained data on rollback.

Do not push or deploy this batch without separate approval. For a future hosted
demo rollout, inventory that database and create a new reviewed ID mapping; never
reuse local IDs blindly. Apply the additive migrations, capture a baseline,
dry-run/apply the mapping, verify references, then explicitly enable only the
approved demo school's database switch. Keep production pinned.

For the current local four-record mapping, disabling the school switch restores
legacy navigation and selectors while keeping all references and data. Do not
reverse/drop migrations. If staff have since created new programs/adapters or
offers, review those records before rollback: legacy screens use service names
and default durations, so merely disabling the switch is not a complete rollback
for newly created records. Preserve snapshots and payments; reconcile compatibility
display values explicitly before reopening legacy editors. Prefer a forward fix.
