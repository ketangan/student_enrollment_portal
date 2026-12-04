# Enrollment Demo UI Baseline

Date: December 1, 2026. Work package 1 of
[the modular workspace plan](pontora-modular-workspace-plan.md).
Status: baseline and screen inventory complete, with verification limits below.
Application revision: `91750d10ab8ce8b0cacc6ad546c5d3ae8a57bec2`.
Only planning/audit documentation changed during this work.

## Goal and Safety Boundary

One consistent Pontora admin interface, configurable feature availability and
workflow preferences, reusable presets, and clean demo data. This audit does not
approve a replacement theme, new feature activations or a live-client redesign.

Used the existing `http://127.0.0.1:8002` server and the existing local
`pontora_bookings_m1a_preview` database. No new server, database, application code,
configuration, credential reset, booking, payment, email or business-form save.
Normal local login/session and page-view audit activity can write their usual
records; this is not a claim that the database was byte-for-byte untouched.
No demo-hosted or production system was accessed.

Local owner logins worked for Enrollment Request Demo, SBMC and Plushie.
Enrollment Request Demo remains `demo_admin` / `admin`; no reset was needed.
These credentials and findings apply to the isolated local preview only.

## Local Configuration Baseline

| Setting | Enrollment Request Demo | SBMC local reference | Plushie local reference |
| --- | --- | --- | --- |
| Admin presentation | School shell, simplified, single location | Enrollment shell | Booking shell |
| Scheduling profile | Present, enabled | Absent | Present, enabled |
| Granted capabilities | Workshops, parties, reservations, camps, lessons, integrations, visits | None through a scheduling profile | Workshops, parties, reservations, integrations |
| School navigation selection | Lessons, workshops, camps, reservations | Enrollment navigation | Booking navigation filtered by granted capabilities |
| Lessons / native reservations | Both on | Not applicable | Lessons off; reservations on |
| Optional school workflow tools | Explicit empty list | No active scheduling profile | Legacy policy defaults retained |
| Branding capability / active preference | Available / off | Unavailable / off | Available / on |
| Broadcast | Off | Off in this local fixture | Off |
| Admissions data | 3 leads, 3 applications | 1 lead, 1 application | No enrollment records |
| Demo outgoing enrollment notifications | Off | Existing defaults retained | Off |

The SBMC local fixture does not mirror every live setting: notably Broadcast is
off locally despite the owner's live use. Do not change live settings to match
this fixture or claim this pass verified the live Broadcast workflow.

The authoritative branding preference is `School.use_email_branding`, read by
`core/services/email_branding.py`. The older scheduling-profile field still exists
and is false in these fixtures; it must not be used to infer active branding.

School rows, scheduling-profile rows, enrollment memberships and parsed YAML
had matching configuration fingerprints at the two audit checkpoints:

- Enrollment Request Demo: `09c1d51e56053c05b110be86f256c0f6ff0171f9a01ce3af5ef984b6bf6c1a48`
- SBMC: `d9ae51e0add9401ae0fbc1124a347f8196181ed2a3304820c78bfb1002818dc0`
- Plushie: `d8fea12bc4ed15fb252fa50fcd85950bbc40dce6d702d485997967b9c8277c1e`

These scoped hashes are not a production snapshot or proof of every database row.

## Screen Inventory and Reuse Map

All listed demo page families were loaded at 1440x1000 and 390x844. Representative
existing records were inspected; not every record, role or conditional state.
Specific paths and measurements are retained in the evidence JSON files.

| Screen family | Baseline coverage | Existing implementation to reuse |
| --- | --- | --- |
| Dashboard | Work queue, metrics, coming-up area | `core/views_school_dashboard.py`, school header/base and dashboard CSS |
| Applications | List, new, detail, edit | `core/views_school_submissions.py`, existing form/record templates and POST services |
| Leads | List, new, detail with existing inline controls | `core/views_school_leads.py`, shared record and compose controls |
| Reports | Current metrics, charts and tables | `core/views_school_common.py`, `templates/reports.html`; preserve calculations |
| General settings | School details, features, form links | `templates/school_admin/settings.html`, shared settings shell |
| Email | Templates/new editor, Branding, Delivery; legacy create URL redirect | `core/views_email_workspace.py`, shared email forms/preview/rendering/delivery |
| Team and Billing | Existing enrollment panels | Shared team form partials, current role/billing services |
| Forms | Blank panel reproduced | Existing conditional panel in `school_admin/settings.html` |
| Scheduling settings | Rooms and staff access entry points | Existing school navigation/resource links |
| Programs | Enrollment list/new/edit and consolidated program listing | `core/views_school_programs.py`, `scheduling/school_workspace.py` |
| Schedule | List and calendar; no upcoming demo events at current date | Existing calendar and agenda services, no new scheduling engine |
| Teachers | Weekly/list views, new/edit, hours and time off | `scheduling/views_lessons.py`, shared inline editor and lesson forms |
| Lesson types and offers | Types list/new; trial offer new/edit | Existing lesson setup and `views_appointments.py` |
| Lesson bookings | List, existing detail, staff trial chooser | Existing offer/booking/series services; no new booking records |
| Classes | List/new/detail/edit, session creation, class requests | Existing offering/session/request forms and scheduling services |
| Camps | List/detail/new/edit | Existing camp forms, capacity and reservation engines |
| Reservations | List and representative camp reservation detail | Existing reservations services; no changes to totals or historical evidence |
| Locations and rooms | List and inline location/room new/edit GET states | Existing protected setup forms and shared settings components |
| Booking team access | Existing table and menu presentation | `scheduling/team_access.py` and shared team partials |
| Booking email route | Direct URL inspected; different template scope | `scheduling/email_settings.py`; shared services, no parallel renderer |
| Public entry points | School home, application, inquiry, classes, trials | Existing public templates; branded public UI is separate from admin style |
| Inventory direct URL | Accessible to local demo owner despite empty optional list | `scheduling/views_inventory.py` and existing stock services |
| Broadcast and Students | Direct URLs return expected 404 | Existing feature/optional-policy checks; not activated for audit |

Reservation reschedule/cancellation submissions, teacher-only portal behavior,
payments, registration completion, public slot confirmation and outbound email
were not exercised. Those states must be included in affected implementation
batches; a detail-page load is not verification of those actions.

## Findings and Recommended Batches

### A. Presentation and Navigation Feedback

1. **Forms is a blank destination.** Program content is hidden for the simplified
   shell, but the empty-state condition checks only whether a program field exists.
   With no override slots, neither content nor an empty state is rendered.
   Evidence: `demo-settings-forms-1440.png` and settings template conditions.
   First fix: accurate empty-state/navigation feedback using existing conditions,
   without adding form capabilities or changing SBMC's populated Forms panel.
2. **Heading and control treatments vary across screen families.** Primary headings
   measure 18px on admissions lists, 20px on Schedule/Settings, and 24px on Reports
   and lesson detail. New application forms are left-aligned; standalone teacher
   forms are centered. Audit hierarchy and widths deliberately instead of applying
   a global font-size/max-width override. Reuse established shared components.
3. **Simplified-shell overrides change inherited controls.** On desktop, demo Search
   is 44px high vs SBMC's 29px; demo Team Save controls are 44px vs SBMC's 22px.
   Some differences provide needed touch sizing, so copying every SBMC dimension
   would be a regression. Demo Team Save buttons still have a native gray/black
   treatment beside branded primary actions. Scope any correction to the intended
   component/presentation and preserve both clients' existing layouts.
4. **The direct booking-email screen is headed Schedule.** This is an active-section
   classification mismatch, not a reason to create another email settings page.
   Reuse current settings/navigation machinery when fixing its heading/context.
5. **Phone tables hide actions until horizontal scrolling.** The program tables
   are 596px wide in a 356px scroll area; scrolling reveals Edit and session actions.
   This is not page-level overflow, but discoverability needs review. Reports also
   need readable chart labels and clear contained-scroll behavior on phones.
6. **Lesson detail still displays the raw timezone identifier.** Use existing shared
   time formatting where appropriate; do not remove meaningful timezone information
   or change stored times while cleaning up the label.

Recommended first implementation batch: A1, then demo settings/control and heading
consistency in one bounded screen family. Keep changes reviewable, reuse existing
presentation policy and do not add customer-specific selectors. A2-A6 can be split
by ownership and tested separately instead of one large stylesheet patch.

### B. Sample Data and Demo Readiness

- Current schedule has no upcoming lessons/classes, and public classes have no
  upcoming options. Camp fixtures are ended; lesson examples include November dates.
- Synthetic names/emails still include Demo, Practice, Schedule Check and QA text.
- Enrollment email templates are empty in this fixture, so the capability-enabled
  page begins with Add template rather than a useful demonstration message.
- Refresh these through the existing repeatable seed commands in work package 7.
  Preserve historical records and use clean fictional data; do not disguise data
  gaps with extra explanatory UI or silently send demonstration notifications.

### C. Functional Consolidation, Not Cosmetic Scope

- Enrollment Team and booking Team Access share form components but have different
  presentations and permission models. Do not merge role meanings during styling.
- Broadcast is disabled locally and currently builds audiences from leads and
  submissions. Broader audiences belong to work package 4, with explicit approval.
- The Inventory optional setting hides a catalog field, but direct stock access
  remains available to the owner. Decide historical-access/intake semantics before
  replacing visibility rules with enforcement (work packages 3 and 5).
- Branding availability is not active branding; maintain the School preference as
  authoritative. Do not revive the older profile field as a second switch.
- Public trial pages explicitly say local booking preview. A new navigation preset
  must not imply hosted checkout, email delivery or production enablement.

## Client Compatibility Baselines

SBMC: 14 reference pages at desktop/phone, including dashboard, leads,
applications/new, reports, all five existing settings panels, legacy template
creation, and program list/new. Preserve enrollment shell, role behavior, delivery
selector, branding-unavailable path and existing workflow. Broadcast requires a
separate explicitly configured test fixture in a future affected batch.

Plushie: 15 reference pages at desktop/phone/tablet portrait/tablet landscape:
dashboard, reservations, Studio Prep, workshops, parties, inventory, catalog,
locations, guest communication, email Templates/Branding/Delivery, team access,
integrations and billing. Preserve booking shell, location scoping, stock services,
current branding preference, notifications and all financial behavior.

No local baseline establishes that the live databases have these exact settings.
No hosted configuration comparison or full live-client acceptance was performed.

## Evidence and Verification Limits

Local evidence directory: `test-results/modular-workspace-baseline-20261201/`.
Screenshots and JSON are local ignored artifacts; this document is the durable
tracked findings record. Browser-session cookies were excluded from that directory.

- 91 distinct route/query variants across three local schools; 212 unique
  page/viewport checks: 208 HTTP 200 and four expected 404 checks (two disabled
  demo destinations at two widths). Repeated visits are excluded from counts.
- All successful checked pages fit the document viewport. Contained table overflow
  remains intentional and is recorded separately. No JavaScript page errors in
  the primary 176-check sweep; follow-up is not a blanket JavaScript-clean claim.
- Six non-saving interaction checks passed: teacher inline add/close at desktop
  and phone, Insert field menu/preview visibility at both sizes, phone navigation
  to Settings, and program-table scroll/action reachability.
- Chromium: 1440x1000 desktop, 390x844 phone; Plushie additionally 768x1024 and
  1024x768. Follow-up phone context enabled mobile/touch emulation. Program-table
  reachability used programmatic scrolling, not a physical touch gesture.
- Visual review included admissions lists, general/forms/team settings, phone
  reports/email/programs, teacher creation/list, lesson detail, booking access,
  Plushie tablet email and Inventory. Screenshots for other pages were captured
  for later comparison, not all manually examined pixel by pixel.
- The bulk screenshot harness suppressed non-GET requests and did not reliably
  paint sandboxed email frames. Blank frames in those images are not a diagnosed
  application defect. A separate normal GET/frame inspection confirmed Plushie's
  saved branded email content renders (`plushie-preview-confirmation.png`).
  Preview updates, sending, branding toggles and persistence were not tested here.
- No application test suite was started for this read-only/documentation batch.
  These browser checks are not a regression pass, save/reload test or payment test.
  Physical devices, virtual keyboards, printing and other browsers are pending.

## Handoff to Part 2

Start with the blank Forms state and one small demo presentation batch. Record
the exact shared callers before editing; run targeted settings/layout/navigation
tests and recheck affected SBMC/Plushie screenshots and interactions. Reuse
`core/tests/test_settings_layout.py`, `scheduling/tests/test_settings_layout.py`,
`scheduling/tests/test_school_navigation.py` and relevant workflow-policy tests,
plus behavior tests for any modified view/form. Do not claim this baseline covers
later changes. No application change or live-client activation is authorized by
the audit itself.
