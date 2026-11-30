# Learn French with Brigitte: Local Demo

Prepared for local owner review on November 29, 2026. The owner has now approved
including this demo in the main release batch; the final full regression passed
as recorded in `docs/release-tracker.md`. Hosted deployment/provisioning and inbox
checks remain pending. Nothing has been sent to Brigitte. Customer private-lesson
self-booking is excluded. Existing SBMC and Plushie workflow defaults are unchanged.

## Public Navigation Cleanup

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
  also exercised. Synthetic records are named Provisioning Review.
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
- Schedule: http://127.0.0.1:8002/bookings/learn-french-with-brigitte/school/schedule/

Local admin: `brigitte_admin`, password `admin`.
Local teacher: `brigitte_teacher`, password `admin`.
These are local review credentials, not production credentials.

## Scope

- Branded inquiry and registration forms using the existing form services.
- Existing dashboard, submissions, leads, follow-ups, programs and reports.
- Four programs, 24 sample registrations and eight sample inquiries.
- Staff scheduling, one teacher, weekly availability and eight lesson occurrences.
- Five integration previews: dedicated page, below class information, dialog,
  link-out and standalone form. These demonstrate placement, not a complete
  duplicate of the WordPress website.

Registrations are requests for review, not paid or confirmed class bookings.
Program rosters use the enrollment/submission workflow. Sample calendar lessons
illustrate staff scheduling, not group-class checkout. Teacher access uses the
existing restricted self-service permissions. No payment account is connected;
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
| Admin and teacher workspace | Local accounts and sample records | Hosted demo accounts/data and permission verification; mobile staff checks remain pending |
| Customer email | Triggers enabled; local mail captured | Run provisioning with explicit email activation and verify actual customer/staff inbox delivery through Pontora |
| Payments | Disconnected and outside this demo scope | Separate approved payment setup and verification |
| Customer private-lesson booking | Excluded by configuration | Separate enablement/implementation and verification, not automatic on demo |
| Application status portal | Disabled intentionally; confirmation no longer links to it | Only enable deliberately if included in the agreed demo scope |
| Mobile/desktop compatibility | Customer pages checked; staff mobile pending | Complete staff mobile checks; tablets are not required for this prospect |

Before publication: complete the remaining staff mobile checks, verify the final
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
edits. Review edited availability before reseeding: configured sample windows are
ensured, so this is not a scheduling migration tool.
Email is now enabled on the local school, so the sample seed will deliberately
refuse a rerun. Do not disable delivery or weaken its guard just to reseed.

## Hosted Database Setup (Not Yet Run)

On the demo service, after the approved code is deployed and normal migrations
have completed, securely set `PONTORA_INITIAL_ADMIN_PASSWORD` for the new owner.
Use a strong hosted password, not the local `admin` password. Then run:

```sh
python manage.py provision_configured_school \
  --school learn-french-with-brigitte --environment demo \
  --admin-username brigitte_admin --admin-email ketan@mypontora.com \
  --enable-email --notification-email ketan@mypontora.com --dry-run
```

Review the output and rerun without `--dry-run`. This provisions four programs
and the owner, not local sample registrations or teacher schedules. Verify an
inquiry and registration using an approved real test inbox, the resulting admin
records, and both customer confirmations and staff alerts. Pontora's configured
provider supplies delivery; no Brigitte SMTP credentials are required. Do not
email Brigitte without approval. A push alone does not execute this command.

For a later approved production onboarding, use the same command on the
production service with `--environment production --plan <approved-plan>`, the
approved owner and staff recipients, and a new strong password. First dry-run,
then apply and verify. Never migrate the demo's synthetic customers to production.

`scheduling.workflows.lesson_self_booking: false` hides/blocks public
trial booking while preserving staff scheduling. The default is true for existing
configurations; no existing school is opted into new behavior.

## Review Steps

1. Submit an inquiry and registration with synthetic details. Find them in
   Leads/Submissions; edit a status and follow-up date.
2. Review Programs and Reports for meaningful labels and sample data.
3. Open Schedule, then Teachers & availability. Browse the upcoming week and
   edit a weekly availability window. Review the teacher's restricted workspace
   with its separate login.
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
