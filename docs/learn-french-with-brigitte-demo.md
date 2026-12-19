# Learn French with Brigitte: Demo Handoff

Prepared for local owner review on November 29, 2026. The owner has now approved
including this demo in the main release batch; the final full regression passed
as recorded in `docs/release-tracker.md`. Hosted account/program provisioning and
one-click admin access were completed December 2, 2026, using the existing
deployed code. Clean hosted sample data and inquiry/registration walkthrough
checks are now complete. Inbox delivery remains disabled and unverified.
Nothing has been sent to Brigitte. Customer private-lesson
self-booking is excluded. Existing SBMC and Plushie workflow defaults are unchanged.

## Hosted Review (December 2)

- Overview: https://demo.mypontora.com/demo/brigitte-demo/
- Admin access: retrieve the existing enrollment link from hosted Ops; expires
  December 16. Do not commit bearer tokens or replace the link unnecessarily.
- 25 registrations and 25 inquiries: 24 configured fictional students plus one
  clean record from each end-to-end form check. All sample emails use `.invalid`.
  Includes 10 enrolled registrations, waitlisted/in-review/follow-up records,
  historical submissions, a converted lead and saved staff notes.
- Desktop 1440x1000 and phone-sized 390x844 Chromium review completed for the
  admin and customer walkthrough. Form submissions, search, status/notes/follow-up,
  report ranges/totals, CSV exports, login scope and four integration layouts
  checked. These are desktop browser simulations, not physical-phone tests.
- Ready to share for inquiry/registration review. Outgoing email, payments and
  private self-booking remain disconnected; do not promise those in the email.
  No email has been sent to Brigitte. No production deployment or school changes.

## Admin Alignment (November 29, Local Review)

- Reuses SBMC's standard enrollment admin templates, controls and stylesheet:
  Dashboard, Submissions, Leads, Reports and Settings. No custom admin skin.
- Removed the demo's arbitrary disabled enrollment feature overrides. Features
  inherit the existing custom-plan defaults, as SBMC does; form fields, program
  names and configured status choices remain school data.
- Scheduling was initially disabled during admin alignment. The local staff
  scheduling follow-up below supersedes that temporary restriction.
- 58 targeted tests passed in 7.73 seconds, unchanged source fingerprint:
  `test-results/workshop-adjustments-1796007781/`. Covers configuration, school
  isolation, form delivery, standard admin routes and settings layout.
- Chrome desktop 1440x900: reviewed dashboard, submissions/detail/edit, leads/
  detail, reports and all settings tabs; compared SBMC dashboard/detail directly.
  Phone 390x844: dashboard, submission detail and Forms settings. Submission
  detail also checked at 768x1024 and 1024x768. Fixed shared dashboard grid
  overflow so wide tables scroll internally. Physical Android and virtual
  keyboard behavior remain unverified; existing compact SBMC controls retained.
- This follow-up is local and unpushed. The earlier full-suite pass does not
  cover these changes. Hosted setup and verification remain separate.

### Follow-up Admin Layout Audit

- Fixed Leads action-column spacing, phone overflow in Reports and the email
  editor, responsive contact/submission forms, and consistent form back links.
- 129 targeted tests passed; evidence:
  `test-results/workshop-adjustments-1796009129/`. Chrome checks covered desktop
  1440x900, phone 390x844, and tablet 768x1024/1024x768 emulation across Dashboard,
  Leads, Submissions, Reports, Settings and related forms. Physical devices were
  not tested. These changes remain local and require release-batch verification.

### Staff Scheduling: Enabled Locally

- Preserve the standard enrollment admin shell and existing features. Add staff
  scheduling through existing capabilities, services and shared controls, not a
  new school-specific interface or a switch to the booking portal's navigation.
- Reviewed the retained lesson/teacher fixtures and enabled staff lesson routes.
  Keep public private-lesson self-booking excluded until separately
  approved; enabling staff scheduling must not expose it automatically.
- Match the current admin widths, typography, tables, buttons and back navigation
  on every enabled scheduling screen, including teacher availability, forms and
  settings. Use inline editing where the existing controls support it.
- Acceptance: desktop/phone visual checks, working create/edit/move/cancel flows,
  availability and conflict validation, scoped permissions and cross-school tests.
  SBMC and Plushie defaults must remain unchanged. Local review precedes hosting.
- The school now enables lessons, recurring lessons, student/contact management
  and teacher availability through existing scoped capabilities. The shared
  enrollment header is reused on scheduling pages; no customer-specific skin.
- Practical workflow: review an inquiry, add its contact and student under
  Schedule > Students, set teaching hours under Teachers & availability, then
  schedule a one-off lesson or weekly series. Existing conflict checks and
  reschedule/cancel services apply. Inquiry-to-student conversion is manual.
- This is staff scheduling, not public self-booking. Lesson scheduling does not
  collect fees or send customer emails. Availability and lesson times are sample
  data, not Brigitte's confirmed teaching hours. Do not present this as a complete
  online paid-booking workflow.
- Local data cleanup renamed 11 explicitly identified manual-review records;
  QA/Mobile QA names were not part of the YAML seed. No customer data was deleted.
  The seed contains realistic names and creates eight sample lesson occurrences.
  Sample customers remain excluded from production provisioning.
- Targeted checks: 450 passed in 65.15 seconds; evidence:
  `test-results/workshop-adjustments-1796011704/`. The final table-layout correction
  passed 167 focused tests in `test-results/workshop-adjustments-1796011796/`.
  Browser checks completed
  contact/student creation, lesson creation, rescheduling and cancellation.
  Chrome desktop emulation covered 1440x1000, 390x844, 768x1024 and 1024x768
  across schedule/list/calendar, teachers, students and lesson forms/details.
  No page overflow or JavaScript errors. Physical Android remains unverified.
- Local, unpushed. Full release regression and hosted verification are pending.

## Public Navigation Cleanup History

- Brigitte disables the optional public school hub using
  `scheduling.navigation.public_page_enabled: false`. Its old `/school/` URL
  returns 404, and registration/confirmation omit School home and Enroll links.
  Registration and inquiry forms remain enabled; other schools keep the default.
- Registration integration choices use tinted backgrounds and readable bold
  headings. The bottom preview is titled "Inquiry form" without explanatory copy.
- Local Chrome checked at 1440x900 and 390x844: registration links removed,
  tinted cards loaded, inquiry copy shortened, and no horizontal overflow.
  Final targeted navigation, configuration and form tests: 132 passed in 13.49s,
  including the stylesheet cache-version change. Evidence and stable source
  fingerprint: `test-results/workshop-adjustments-1795994861/`.
- Local owner review only; no deployment is implied by these edits.

## Latest Form Provisioning and Email Check

- Inquiry and registration are enabled locally. Both browser submissions reached
  their confirmation screens in Chrome desktop; required-field validation was
  also exercised. Those manual-review records were subsequently renamed in the
  local sample-data cleanup described above.
- Customer confirmations are enabled in YAML. The local school email flag is
  enabled and staff alerts are addressed to ketan@mypontora.com. Customer
  confirmations go to the entered customer address, not the staff alert address.
  The local server still captures mail in memory; no external mail was sent.
- Added generic `provision_configured_school` for demo and production databases:
  repeatable, transactional, environment-checked, no sample customers, no existing
  password resets, and explicit email activation. Reuses existing program seeding
  and sending services. Production requires an explicit plan.
- 61 targeted tests passed in 10.23 seconds, stable source fingerprint:
  `test-results/workshop-adjustments-1795989898/`. Covers form persistence,
  enabled/disabled delivery, captured customer/staff messages, environment and
  account isolation, repeat setup and rollback. This is not a full-suite pass.
- Publication remains pending owner approval, release checks, hosted provisioning
  and real inbox verification. Private-lesson customer booking remains excluded.
- Device policy: desktop and mobile for every demo; tablets additionally for
  Plushie or an explicitly identified tablet workflow. Prior tablet evidence
  below remains useful, but is not a requirement for this prospect.

## Latest Phone and Tablet Verification

- November 29 local Chrome responsive checks: 390x844 phone, 768x1024 tablet
  portrait and 1024x768 tablet landscape. This supersedes the earlier pending
  responsive check for the new bottom inquiry section.
- Reviewed the overview, all four integration previews, standalone form alias,
  standalone/embedded registration and inquiry forms, and confirmation screens.
  Checked overflow, image loading, popup opening/closing, reachable submit and
  close controls, validation, and successful synthetic local submissions.
- Fixed undersized registration controls, the inquiry dropdown's duplicate arrow,
  embedded registration validation losing its embed mode, and a confirmation
  link to the status portal when that capability is disabled. Enabled status
  portals retain their link; no school-specific application branches were added.
- Final targeted run: 79 Python tests passed in 10.47 seconds with unchanged
  source fingerprint, `test-results/workshop-adjustments-1795988691/`.
  Three JavaScript iframe/popup tests passed. No full regression was started.
- Screenshots: `test-results/brigitte-responsive-20261129/` contains phone
  inquiry, tablet validation and tablet landscape overview evidence.
- This pass covers customer-facing pages. Staff admin/teacher mobile interactions,
  physical Android Chrome, virtual keyboard and printing are not verified by
  this pass. No external email was sent; nothing was pushed or deployed.

## Review Links

- Preview: http://127.0.0.1:8002/demo/brigitte-demo/
- Admin: http://127.0.0.1:8002/schools/learn-french-with-brigitte/admin/
- Inquiry: http://127.0.0.1:8002/schools/learn-french-with-brigitte/lead/
- Registration: http://127.0.0.1:8002/schools/learn-french-with-brigitte/apply/

Local admin: `brigitte_admin`, password `admin`.
These are local review credentials, not production credentials.

## Scope

- Branded inquiry and registration forms using the existing form services.
- Existing dashboard, submissions, leads, follow-ups, programs and reports.
- Four programs, 24 sample registrations and eight sample inquiries.
- Standard enrollment administration with staff scheduling and teacher availability.
- Five integration previews: dedicated page, below class information, dialog,
  link-out and standalone form. These demonstrate placement, not a complete
  duplicate of the WordPress website.

Registrations are requests for review, not paid or confirmed class bookings.
Program rosters use the enrollment/submission workflow. Private tutoring schedules
use the existing lesson services, separately from enrollment review.
No payment account is connected;
the local server uses an in-memory email backend. Customer confirmations and
staff alerts are enabled locally but captured rather than delivered externally.

## What Deployment Does Not Enable

A main-branch deployment publishes code and assets to demo after CI. It does not
copy the local database, accounts, submissions, teacher availability or other
fixtures. The sample-data seed deliberately refuses hosted databases; the new
clean provisioning command below supports hosted inquiry/registration setup.

| Area | Current state | Required before hosted use |
| --- | --- | --- |
| Inquiry and registration | Working locally; hosted setup command implemented | Run guarded provisioning after deployment, then hosted end-to-end checks |
| Admin workspace | Standard SBMC admin and staff scheduling locally | Hosted demo accounts/data, scheduling profile and permission verification |
| Customer email | Triggers enabled; local mail captured | Run provisioning with explicit email activation and verify actual customer/staff inbox delivery through Pontora |
| Payments | Disconnected and outside this demo scope | Separate approved payment setup and verification |
| Customer private-lesson booking | Excluded by configuration | Separate enablement/implementation and verification, not automatic on demo |
| Application status portal | Uses standard plan capability, as SBMC does | Verify hosted confirmation and status link |
| Mobile/desktop compatibility | Customer pages and key admin pages checked locally | Verify deployed pages; physical-device checks are separate |

Before publication: verify the final
release batch, run the guarded hosted demo setup below, and verify the
deployed demo. Do not weaken the local seed guard or copy local credentials into
hosted access without an approved access plan. Local-review approval is not a
claim that the hosted demo is already provisioned.

## Deliverable Files

`docs/DEMO_PLAYBOOK.md` describes the deliverable categories. Shared preview
templates and a configuration-driven seed replace customer-specific code copies.

- `configs/schools/learn-french-with-brigitte.yaml`: branding, forms, workflows,
  sample programs and scheduling inputs.
- `static/schools/learn-french-with-brigitte.css`: public-form styles.
- `templates/demo/configured/` and `static/demo/configured.css`: reusable previews.
- `core/views_demo.py`: registry and configuration context.
- `core/management/commands/seed_configured_school_demo.py`: guarded local seed.
- `core/management/commands/provision_configured_school.py`: clean local/hosted
  form setup, without customer or scheduling fixtures.
- `core/tests/test_provision_configured_school.py`: provisioning and delivery tests.
- `core/tests/test_configured_school_demo.py`: seed, isolation, forms/access tests.
- This handoff: links, credentials, limitations and setup/review instructions.

The playbook's push and prospect-email steps do not apply until owner approval.
No prospect email or magic link was sent.

## Sources and Assumptions

Reviewed the Pontora email exchange and public pages:

- https://learnfrenchwithbrigitte.com/
- https://learnfrenchwithbrigitte.com/services/prices-of-services/
- https://learnfrenchwithbrigitte.com/about-learn-french-with-brigitte/
- https://learnfrenchwithbrigitte.com/contact/

Published display prices: French I/II $200 per four weeks; conversation/dictation
$140 per four weeks; private tutoring $60 per hour. Packages/credits and payments
are not implemented by this demo. Logo, palette and heading font come from the
website. Online is the teaching location; the mailing address is not a venue.

Six-person program capacities, future lesson times and teacher availability are
illustrative, not confirmed by Brigitte. Old website dates are not presented as
current availability. All student records are synthetic. Manual checks added
Morgan Review's registration and Taylor Review's inquiry, marked Taylor Contacted,
and changed Friday availability to end at 17:30.

## Repeatable Local Setup

Use the existing preview database/server:

```sh
env PYTHONPATH=/Users/njulka/.codex/visualizations/2026/08/07/019fd9a2-8b5e-7f93-84ef-ac4e38c58723/plushumi-integration-preview:/Users/njulka/code/student_enrollment_portal \
  DJANGO_SETTINGS_MODULE=preview_settings \
  venv/bin/python manage.py seed_configured_school_demo \
  --school learn-french-with-brigitte --password admin
```

The command refuses nonlocal databases, live schools, enabled delivery/payment
settings and unrelated accounts. Re-running preserves passwords and registration
edits. Scheduling fixtures are skipped when `demo_seed.include_scheduling` is false.
This does not disable an existing profile: explicitly set that school's
`SchedulingProfile.enabled` to false when retiring a previously enabled demo flow.
Email is now enabled on the local school, so the sample seed will deliberately
refuse a rerun. Do not disable delivery or weaken its guard just to reseed.

## Hosted Database Setup

December 2 status: provisioned on demo with email delivery left disabled, using
the command below without `--enable-email` or `--notification-email`. Four programs
and the school-only `brigitte_admin` owner exist. Sample customers were added in
the separate approved import below; no schedules were imported. The generated
one-click enrollment login expires December 16, 2026
and is available in hosted Ops. Keep its bearer token out of repository files.
Password-free login, access isolation and all seven public pages were checked.
Subsequent public inquiry and registration submissions also passed. Email delivery
has not been enabled or tested.
See the release tracker for job IDs and the deployed revision.

On the demo service, after the approved code is deployed and normal migrations
have completed, securely set `PONTORA_INITIAL_ADMIN_PASSWORD` for the new owner.
Use a strong hosted password, not the local `admin` password. Then run:

```sh
python manage.py provision_configured_school \
  --school learn-french-with-brigitte --environment demo \
  --admin-username brigitte_admin --admin-email ketan@mypontora.com \
  --enable-email --notification-email ketan@mypontora.com --dry-run
```

For a new school, review the output and rerun without `--dry-run`. For an existing
school omit `--enable-email`; only resume delivery in Ops after approval.
This provisions four programs
and the owner, not local sample registrations or teacher schedules. Verify an
inquiry and registration using an approved real test inbox, the resulting admin
records, and both customer confirmations and staff alerts. Pontora's configured
provider supplies delivery; no Brigitte SMTP credentials are required. Do not
email Brigitte without approval. A push alone does not execute this command.

For a later approved production onboarding, use the same command on the
production service with `--environment production --plan <approved-plan>`, the
approved owner and staff recipients, and a new strong password. First dry-run,
then apply and verify. Never migrate the demo's synthetic customers to production.

`scheduling.workflows.lesson_self_booking: false` also blocks public trial booking.
The local scheduling profile is enabled; form provisioning alone creates no
teachers, students, availability or lesson fixtures.
Other schools' defaults remain unchanged.

### Hosted Sample Import

Use `seed_hosted_enrollment_demo --school learn-french-with-brigitte --dry-run`,
then repeat without `--dry-run` after reviewing the result. It requires an already
provisioned, active demo on the demo deployment, with email/payments disconnected.
It consumes `demo_seed.hosted_students` and reuses the existing enrollment builder;
it never creates logins, schedules or program changes. Repeat runs preserve edits.
The original local seed remains local-only.

The December 2 import used the tested command source in an isolated Render job
and a temporary reviewed YAML via `--config-file`, because the new operator
command/config have not been pushed yet. See the release tracker for source hash,
job IDs and the 42-test result. Do not execute the local seed on hosted services.

## Review Steps

1. Submit an inquiry and registration with synthetic details. Find them in
   Leads/Submissions; edit a status and follow-up date.
2. Review Programs and Reports for meaningful labels and sample data.
3. Check Settings, inline application editing and lead follow-ups against SBMC.
   Schedule must preserve the same header and navigation. Under Students, add a
   contact and student; schedule one lesson, move it and cancel it. Review weekly
   hours and time off under Teachers & availability. Public trial booking stays off.
4. Try the integration options and forms on a phone and computer. Choose which placement to
   present; these are alternatives, not five required workflows.

## Verification and Release Gate

### Presentation Follow-up

- Navigation follow-up: removed the duplicate standalone-form link, added Home
  opening the real school website in a separate tab, and added a configured
  bottom inquiry section with normal and embedded form links. This is an inquiry,
  not private-lesson booking. Updated `docs/DEMO_PLAYBOOK.md` with these requirements,
  reference demos, visual checks and local-review/publication boundaries.
- 37 targeted Python tests and three JavaScript checks passed. Run evidence:
  `test-results/workshop-adjustments-1795987479/` (unchanged source fingerprint).
  Chrome desktop verified Home and both inquiry destinations plus the full-page
  layout; screenshot `brigitte-navigation-desktop.png` in that directory.
  The viewport override did not apply during this follow-up (actual width stayed
  1470px), so that check did not cover phone/tablet. The latest responsive pass
  at the top of this document subsequently verified the bottom section. Local only.

- Latest visual revision: use the official homepage photograph in a configured
  full-width hero, white canvas, red actions and navy links. The homepage uses
  Unbounded at weight 500 (matching the source site's heading weight); form and
  section headings use Arial instead of the heavy extended display face.
  The earlier yellow inquiry button is superseded by white text on dark red.
- 37 focused Python tests passed, unchanged source fingerprint, in
  `test-results/workshop-adjustments-1795986700/`; three JavaScript iframe/popup
  tests passed. Added public-branding/staff-portal isolation coverage.
- Manually checked Chrome desktop (1470px wide), tablet 768x1024 and 1024x768,
  and phone 390x844: hero asset, no horizontal overflow, readable headings,
  registration fields, red/white submit button and popup opening/input/closing.
  Phone inquiry layout checked. Physical Android keyboard remains unverified.
  Local only; existing form submission and email behavior unchanged.

- Replaced the plain integration-link list with a compact four-preview overview,
  following the Kid Works demo structure with Brigitte's configured branding.
  Course images and descriptions come from her public website/configuration.
- Removed the fixed iframe height. The shared configured-demo wrapper listens to
  the existing resize messages and observes same-origin form content, including
  validation and confirmation screens. Local embeds retain the request hostname
  so localhost/127.0.0.1 cookie differences do not block registration.
- 36 targeted Python tests passed with an unchanged source fingerprint:
  `test-results/workshop-adjustments-1795983422/`. Three JavaScript checks passed
  for resize message validation, resizing after navigation, and popup reopening.
- Manual Chrome covered overview, dedicated registration, embedded registration,
  popup, direct registration link and inquiry. A synthetic Layout Review
  registration reached confirmation; the iframe shrank from 909px to 530px.
  Popup reopening retained entered values. Checked desktop, 768x1024 and
  1024x768 tablet emulation, and 390x844 phone layout, including the form footer.
  Physical Android and its virtual keyboard remain unverified.
- That iteration restored dark inquiry-button text on yellow; the latest visual
  revision above supersedes it. This remains local only, pending owner review.

### Earlier Demo Setup Checks

- 240 targeted tests passed in 35.05 seconds. Run record with revision/fingerprint:
  `test-results/workshop-adjustments-1795979054/`.
- Tests cover local guards, repeat seeding, school/account isolation, submissions
  without email, integration routes, public-booking exclusion, admin/teacher
  permissions and existing navigation/workflow configurations.
- Manual Chrome: public submissions, admin login, lead status persistence,
  dashboard, reports, programs, schedule and inline availability edit; registration
  dialog opened and closed.
- Responsive checks: desktop 1440x900, tablets 768x1024 and 1024x768, phone 390x844.
  Physical Android/Chrome and printing are not verified.
- Subsequent application edit: school-specific inquiry-button contrast CSS only;
  verified dark text on yellow in Chrome. Documentation followed the test run.
- Previous full run `test-results/regression-20261129/` is incomplete/canceled
  as recorded in the release tracker, not a pass.

Owner review comes first. Publishing later requires a verified final full release
batch and the hosted provisioning procedure above. Do not run the local sample
seed on Render or modify production now. Payments and customer private-lesson
self-booking remain excluded; real hosted email delivery still needs verification.
