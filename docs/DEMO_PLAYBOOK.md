# School Demo Playbook

Updated November 29, 2026. Trigger: "Make a demo for [school/studio]."
Read this and `AGENTS.md` before starting. A working form alone is not a finished
demo. Build a coherent customer experience and populated, usable admin workspace.

## 1. Establish Scope and Sources

- Read the prospect's email thread and attachments. Record requested workflows,
  answered questions and outstanding decisions.
- Inspect the live homepage, class/program, pricing and contact pages. Record
  source URLs; separate published facts from illustrative demo data.
- Derive name, website, programs, audience, contacts, teaching locations and time
  zone. A mailing address is not necessarily a teaching location.
- Inspect computed fonts, weights, button/link colors and backgrounds. Use actual
  logos and relevant site photos. Never guess a palette from the footer, distort
  text, or use a wide display font for all form headings and body text.
- Confirm which journeys can run. An inquiry is not a paid trial booking;
  registration may be an application, not confirmed enrollment. Hide unsupported
  actions rather than presenting nonfunctional controls.
- Default to local review first. Building a demo does not authorize deploying,
  prospect emails, connecting payments or enabling customer delivery.

## 2. Compare Before Building

Read and view relevant existing demos before choosing a layout:

| Reference | Use |
| --- | --- |
| `templates/demo/kw/index.html` | Four integration options and bottom inquiry section |
| `templates/demo/sbmc/index.html` | Trial-first inquiry; its payment redirect is not universal |
| Plushie demo and booking pages | Workshop/party journey; inspect current registry/routes |
| `templates/demo/configured/` | Reusable configured overview and form previews |
| `docs/learn-french-with-brigitte-demo.md` | Sources, boundaries, setup and verification handoff |

Record which forms, services, templates, permissions and seed tools are reused in
the school handoff. Justify differences. Do not copy customer-specific templates
or seed commands as the default, or change SBMC/Plushie defaults for another demo.

## 3. Configure, Don't Fork

Use `configs/schools/<slug>.yaml` for school-owned content and existing DB settings
for editable operational data. No customer-slug branches in shared behavior.

- `school`: slug, display name, website URL and source URL.
- `branding`: logo, scoped public CSS, verified palette/typography. Keep prospect
  CSS out of the shared staff portal.
- `form`, `leads`, `success`, `admin`: existing form/workflow configuration.
  Program field keys, choices and DB program codes must agree.
- `demo`: title, description, hero photo/alt text, registration/inquiry labels,
  inquiry heading/description, contacts and real course content/images.
- Capabilities: enable only agreed journeys. Feature availability must not
  silently activate delivery, payments or new workflows.
- Seed configuration/records: scoped sample data; preserve edits, passwords,
  agreed prices and unrelated schools when rerun.

Register shared previews in `core/views_demo.py` using `configured: True` and
`template_dir: "demo/configured"`. Extend the shared layout where appropriate,
not a new customer-specific overview implementation.

## 4. Customer Experience

### Overview and Navigation

- Include **Home** linking to the real site from `school.website_url`, opening
  separately so the demo is not lost. Logo/overview links return to the demo.
- Make the brand recognizable through its logo, relevant photograph, matching
  colors and readable typography. An appropriate modest photo hero must leave
  some following content visible; do not create oversized decorative sections.
- Show the established four integration examples: dedicated registration page,
  form below class information, popup and link-out. Clear titles/actions;
  alternatives, not four sequential enrollment steps.
- Include a separate bottom inquiry/trial section like prior demos, with a normal
  form link only; do not expose the raw embedded form link. Call it an inquiry unless it actually schedules a
  trial. Store school-specific copy in YAML. Use concise, neutral form copy;
  do not invent owner-name instructions such as "Tell [owner] about..." or imply
  that draft wording was sourced from the school's website.
- Do not add a stray "Open the standalone form" link duplicating these options.
  Keep direct routes available in the handoff without cluttering the overview.
- Keep navigation, spacing, buttons, back links and footer consistent. A raw
  list of links is not a finished demo homepage.
- For a form-only prospect demo, set `scheduling.navigation.public_page_enabled:
  false` to omit the extra public school hub and its School home/Enroll links.
  Keep the actual inquiry and registration routes enabled. The default remains
  true for existing schools. Use a short bottom heading such as "Inquiry form";
  omit explanatory staff-workflow paragraphs from this preview section.

### Forms and Integration Previews

Reuse `templates/demo/configured/form_page.html`, `static/demo/configured.js`
and existing public form routes, including their validation/submission services.

| Preview | Required behavior |
| --- | --- |
| Dedicated | Branded page containing the actual registration form |
| Bottom section | Class content followed by the same form |
| Popup | Lazy-loaded form, reachable close control, Escape/backdrop handling |
| Link-out | Clear action leading to the actual form |
| Standalone | Direct access, not another redundant overview option |

- Embeds must grow **and shrink** on validation, conditional fields and
  confirmation. No large fixed heights or blank space beneath forms.
- Reuse the resize listener; validate message origin/source. Preserve request
  hostname locally so localhost/127.0.0.1 differences do not break cookies/CSRF.
- Check popup reopening, focus, scrolling and submit/close controls on small
  screens, not only its initial screenshot.
- Do not invent current dates, prices, capacities or a working payment flow.
  Record illustrative data and limitations in the handoff.

## 5. Seed the Existing Local Environment

Reuse the existing server/database, never an extra port or DB as a shortcut.
Inspect the seed's guards/configuration before running it.

`seed_configured_school_demo --school <slug> --password <approved-password>` is
currently restricted to the existing local preview DB, **not** hosted seeding.
Set `demo_seed.include_scheduling: false` for enrollment-only demos. When true
(the backward-compatible default), it creates lesson fixtures and requires
corresponding `demo_seed` inputs.
Extend an appropriate existing seed carefully when capabilities differ. Never
bypass the guard to run it on Render.

Hosted enrollment sample data is a separate explicit step after provisioning:
`seed_hosted_enrollment_demo --school <slug> --dry-run`, then apply after review.
Configure 24 distinct fictional `demo_seed.hosted_students` names in that school's
YAML. This command reuses the enrollment builder only; requires a demo deployment,
active demo school, existing matching programs and disconnected email/payments.
It never creates accounts or scheduling fixtures and preserves existing edits.
`--config-file` accepts a reviewed school YAML for an isolated operator job before
deployment; its school slug must match. Record the exact source hash and job IDs.
Never claim local fixtures were deployed automatically with the web code.

For an explicitly approved isolated review with `provisioning.demo_only` and
`review_setup`, reuse `prepare_school_review --school <slug> --admin-username
<existing-owner> --dry-run`, then apply after inspection. It adds configured
sample email templates/branding and optional teacher fixtures through existing
services, preserving existing templates, preferences and schedules. It refuses
production, connected payments and automatic delivery. Apply schema migrations
first. See `docs/sbmc-tags-and-trial-demo-plan.md` for SBMC's source information,
sample-only scope and hosted checklist. Do not use this to alter a live school
or copy production templates without separate authorization.

Required properties:
- Use clean customer-facing school/template/teacher/room names. Never prepend
  QA, Sample or Review Demo to visible names. Keep isolation in internal slugs,
  accounts and explicit demo safety flags instead; do not remove those safeguards.
- Reuse the shared Settings layout and email workspace. Hide empty merge-field
  groups. Staff branding should expose name, brand color, sign-off and base/white
  background; advanced typography/colors remain validated operator presets.
  Removing a control must not erase stored settings or overwrite template content.
  Check all enabled settings tabs on desktop and phone, not just Branding.
- Default enrollment demos to the existing SBMC admin templates and stylesheet.
  Enable the mixed scheduling workspace only when explicitly requested. Do not
  disable standard enrollment capabilities merely to simplify a demo. Compare
  dashboard, list/detail/edit screens and every settings tab against SBMC, not
  only public forms. Keep school content and workflow choices in configuration.
- When adding scheduling to an enrollment demo, retain the same admin shell,
  navigation positions, typography, page widths, grids, buttons and back links.
  Reuse the scheduling services, forms and permissions inside that shell; do not
  switch users into a differently styled booking portal. Audit every enabled
  list/detail/create/edit/settings route, not just the schedule landing page.
  Keep optional workflows hidden and direct URLs permission/capability guarded.
  Staff scheduling and public self-booking are separate enablement decisions.
  Verify create, edit, move, cancel, availability/conflict validation and return
  navigation on desktop and phone before presenting the feature. Compare existing
  SBMC and Plushie configurations to ensure their defaults remain unchanged.
- Transactional, repeatable, demo-scoped; reject live schools and unrelated
  accounts. No existing password reset without authorization.
- Populate programs, inquiries, submissions, follow-ups and reports for enabled
  workflows, including prior-period report data where needed.
- Use configured statuses and program labels. Include a converted lead, overdue
  follow-up and useful notes, not unrelated features merely to fill menus.
- Synthetic customer records; email/payments disconnected unless authorized.
  Local password `admin` is allowed when requested, never a production default.

## 6. Verification Gate

### Hosted Form Provisioning

For inquiry/registration schools, reuse `provision_configured_school`, not the
local sample-data seed. Declare operator-managed `provisioning.feature_flags`
in the school's YAML; the command validates the flag names and boolean values.
Run the normal schema migrations first, then a dry run on the intended service:

```sh
python manage.py migrate --noinput
python manage.py provision_configured_school \
  --school <slug> --environment demo \
  --admin-username <approved-owner> --admin-email <owner-email> \
  --enable-email --notification-email <staff-alert-email> --dry-run
```

Set `PONTORA_INITIAL_ADMIN_PASSWORD` securely in the command's environment for a
new owner (12+ characters and Django password validation on hosted environments).
Never commit passwords. Existing owner passwords are preserved. Review the dry
run, then repeat without `--dry-run`. The command checks the actual deployment
environment and rolls back on failure; do not override environment guards.

This creates the scoped School, owner membership and missing YAML programs, not
sample customers, teacher schedules, payment accounts or email messages. Reruns
preserve existing programs, credentials and settings unless explicitly requested.
It is operational data provisioning, not a schema migration that inserts a
prospect into every database. Production uses the same command with
`--environment production --plan <approved-plan>`, only after separate approval.
No demo fixtures are copied into production.

`--enable-email` opts a **new** school into Pontora delivery. For an existing
school with delivery off, use Ops > Schools > School Email Delivery after approval.
Rerunning provisioning cannot resume it. No per-school
SMTP credentials are needed when the hosted Pontora provider is configured.
It refuses to replace an existing custom SMTP connection. Configure customer
confirmation triggers in YAML and staff recipients via `--notification-email`
or Settings. Inquiry and registration both honor the school's email feature
flag. Staff recipients do not redirect customer confirmations: those go to the
address submitted on the form. Verify both inboxes after hosted publication;
local in-memory capture proves rendering, not external deliverability.

Check the preceding full-suite run first. Do not overlap tests against its DB or
alter code during its run. Retain revision, working-tree fingerprint, log and
exit status. An interrupted run is not a pass.

Run targeted tests for configuration, seed guards/idempotency, routes, roles,
form persistence, email/payment isolation and affected existing demos. Add
coverage for corrected navigation/presentation defects. HTTP 200 is not UI QA.

Manual browser checklist:
- [ ] Compare overview with reference demos and branding with the source site.
- [ ] Home opens the real site; overview/back links return correctly.
- [ ] All four integration options and bottom inquiry actions work.
- [ ] Submit synthetic inquiry/registration; verify confirmation and the correct
  Leads/Submissions records, status and follow-up persistence.
- [ ] Trigger validation; verify resizing and absence of blank space.
- [ ] Embedded POST validation retains the embedded layout. Confirmation links
  lead only to enabled capabilities; check the destination, not just the label.
- [ ] Native selects have one arrow, and public form fields have readable input
  text and touch-sized controls. Check standalone and embedded variants.
- [ ] Open, fill, close and reopen popup; no clipped controls or lost navigation.
- [ ] Admin dashboard, lists, reports and enabled scheduling are usable.
- [ ] Roles are school-scoped; restricted accounts cannot access owner pages.
- [ ] Desktop and phone 390x844 for every demo, including enabled admin flows:
  no overflow, readable text, 44px touch targets, reachable actions. Inspect the
  entire page, not just the first viewport.
- [ ] Tablet portrait 768x1024 and landscape 1024x768 are additionally required
  for Plushie or an explicitly identified tablet workflow, not all prospect demos.
- [ ] Record browser/viewports/screenshots. Physical Android Chrome, virtual
  keyboard and printing remain pending unless actually tested.

Correct defects before presenting. Do not rely on the owner to discover missing
links, distorted fonts, oversized embeds or broken submissions.

## 7. Deliverables and Release

### Staff Scheduling Opt-in

When approved, enable staff scheduling separately from public self-booking using
existing school capabilities. Reuse the enrollment header, typography, tables,
forms and services; enabling scheduling must not switch the school into another
admin design. Preserve other schools' configuration and location controls.

Check shared forms both standalone and inside inline editors: a standalone
white panel must not become a second framed panel inside a table row. Verify
action-column width and button wrapping on phones as well as desktop; use the
existing table scroll container without making rows unnecessarily tall.

For a tutoring demo, demonstrate inquiry review, contact/student creation,
teacher hours/time off, and one-off or weekly lesson creation/reschedule/cancel.
State explicitly whether student self-booking, fees, email delivery and automatic
enrollment-to-student linkage are supported, disabled or not implemented.
Do not imply that enabling the calendar enables those separate workflows.

For an explicitly approved paid-trial demonstration, reuse the demo-only
`demo_trial_checkout` workflow with `lesson_self_booking`, existing trial offers,
teacher availability and shared test checkout. Configure the inquiry's
`booking_instrument_field` and `booking_subjects` mapping; retain its public theme
through teacher/time/payment screens. Require an isolated demo school and a
configured Stripe platform sandbox account. Enabling staff scheduling alone must
not enable this flow. Production is refused by the trial adapter.

Trial confirmation delivery is a separate explicit preference:
`scheduling.workflows.demo_trial_emails: true` requires `demo_trial_checkout` and
only operates on active demo schools in the hosted demo environment. Verified
test payment queues the existing booking outbox; `process_trial_notifications`
runs through `process_booking_maintenance` and shares reservation delivery,
branding, leases and retry protection. It does not release historical drafts or
change saved templates. Demo mail connections reject simulated/loopback delivery;
configured absolute-link bases must be public HTTPS URLs. Verify a new paid trial
and its actual outbox delivery, not merely the presence of a lead or template.

Apply `scheduling.0068_demo_trial_checkout` before setup. Never create fake success
responses in the demo app when credentials are missing: verify controlled provider
responses in tests, report actual checkout as pending, then exercise the real
sandbox after deployment. Verify holds, retries, signed settlement, expiration and
late-payment review. Embedded handoff must keep personal data out of URLs and
work without depending on third-party cookies. See
`docs/sbmc-tags-and-trial-demo-plan.md` for the tested setup and hosted acceptance
checklist; do not replace a live school's external scheduler during demo setup.

Use realistic fictional names in reusable fixtures. Review manual-testing data
before presenting; rename only explicitly identified synthetic records in the
intended demo, never broadly delete or rewrite customer records. Production
provisioning must not create demo contacts, submissions or lesson fixtures.

Deliver locally before publication unless explicitly directed otherwise:

1. Scoped YAML/configuration and any public brand assets/CSS.
2. Shared preview changes and scoped, repeatable seed procedure.
3. Tests and durable results with desktop/phone screenshots (tablet when applicable).
4. `docs/<school>-demo.md`: sources, assumptions, enabled/excluded journeys,
   setup command, local links/accounts, test steps/results and limitations.
   Separate verified behavior, intentionally disabled features and untested
   behavior. Include a local-to-hosted checklist; do not imply deployment enables
   excluded features or transfers local database records.
   Never store live secrets in this file.
5. `docs/release-tracker.md` entry separating local review, demo publication and
   production approval.
6. Concise prospect email draft only when requested; never send automatically.

Before an authorized push, run the full release batch on the final code and
inspect the diff. Main deploys demo after CI; production stays manual. Follow
`docs/demo-production-separation.md`. Use an approved hosted setup procedure, not
the guarded local seed. Verify hosted routes, records, assets, roles and any
authorized email behavior after deployment.

Code deployment is not school provisioning. Explicitly inventory hosted school
records, accounts, programs, fixtures and scoped settings. Email delivery, payments,
public booking and status portals must retain their agreed defaults until
deliberately configured and verified. Unverified physical-device behavior does
not become verified merely because the same code is hosted.

Only then provide verified `https://demo.mypontora.com` links and approved demo
access. Never put prospect fixtures on `app.mypontora.com`, invent a magic link,
or claim hosted readiness from local checks alone.
