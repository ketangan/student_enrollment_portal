# Shared Settings UI

## Source of Truth

Settings pages extend `templates/shared/settings_base.html`. It supplies the
heading, navigation and content container using the existing SBMC dashboard
tokens. `static/admin/settings.css` owns settings typography, spacing, fields,
tabs, switches and section boundaries. This is a presentation contract, not a
new settings service or feature flag.

The default outer shell is `school_admin/base.html`. Booking views set the
constant `settings_base_template` to `scheduling/base.html` through their existing
context helper. Neither the parent template nor appearance depends on a
customer's name, slug or ID.

## Extending a Page

- Put content in `settings_content`, specialized CSS in `settings_css`.
- Override `settings_navigation` only for a different existing navigation mode;
  preserve its capabilities and role checks. Do not override `content`.
- Use `settings-surface` for an unframed content band, `settings-section` for
  divisions and `settings-form` for shared controls. Keep legacy SBMC content
  markup intact when moving its shell; do not silently restyle unrelated panels.
- Reuse `shared/settings/field.html`, `switch.html` and `switch_row.html`.
  These accept existing bound fields; validation, names, POST actions and
  persistence stay with the current forms and views.
- Keep dependent controls together: `switch_row.html` accepts `inline_field`
  for limits and an optional `description` for trigger context. Booking reminders
  are fixed at 24 hours and do not expose a timing field. Use `settings-actions` for related actions/status and
  `settings-file-action` for file selection with its submit button. These wrap
  on narrow phones, not prematurely on tablets. Keep email subnavigation outside
  the white content band; do not stack container padding and section padding.
- Keep domain styles limited to actual domain layouts: email preview/editor,
  reminder controls, guide history and delivery metadata. Avoid another global
  input/button/heading rule. Generic control rules use low specificity so
  specialized controls such as color swatches can retain their appearance.
- Scope toolbar sizing to direct children, not menu buttons inside the toolbar.
  Preserve 44px touch targets and reachable, wrapping menus on small screens.
- Use native `details`/`summary` for disclosures, retaining keyboard activation,
  focus indication and an opening/closing marker. Email settings use `email-default`
  for upload history, individual email records and delivery details; size section headings
  separately from individual records. Do not add a competing accordion framework.
- Recent email disclosures lazily read the existing protected message-detail view.
  Its `?history=1` read-only presentation reuses the saved snapshot preview without
  queue/suppress controls or delivery diagnostics. The standalone operational view
  retains its confirmation, CSRF and permission checks for existing callers.
  The no-JavaScript history fallback uses the same read-only presentation.
- History previews fit their saved content rather than reserving a fixed tall frame.
  `email-preview-size.js` measures a hidden, inert, allowlisted structural copy in
  an isolated shadow tree, then discards it. The displayed shared preview retains
  `sandbox=""`; do not grant same-origin or script permissions to measure it.
  No resource elements, links, event handlers or custom attributes are copied.
- Guest communication history keeps the summary list visible and uses scoped
  status filters with 20-row cursor batches through the existing settings view.
  The same row partial serves initial and subsequent loads. Preserve server-side
  school/role/environment checks, lazy previews and safe failed-load recovery.
  A saved email's appearance must not change to match today's branding settings.

## Migration Scope

First batch: SBMC/enrollment settings, the capability-enabled enrollment email
workspace, booking email settings and fallback editor, guest communication and
message detail. Teacher schedule tabs load the common tab stylesheet because
they share the existing tab markup.

Booking Billing now inherits the shared settings shell through
`shared/settings_billing_base.html`. The original billing bodies, services, prices,
permissions and checkout/portal forms are reused. The small enrollment billing
adapter preserves its existing markup and appearance; booking-only presentation
rules are scoped to `settings-billing`.

November 29 follow-up: Locations, Team Access and Integrations now inherit the
same shell. Use `settings-group` with header/body/footer for full-width settings
bands and `settings-table` for their data. Shared fields, typography and tokens
remain authoritative; do not copy a second theme into a domain stylesheet.

The shared team panel selects a compact table/dialog presentation for booking
workspaces. Both presentations include the same `shared/team/*_form.html`
partials and post to the existing team services. Enrollment retains its inline
presentation and role autosubmit; booking dialogs use explicit Save role.
Owner checks, last-owner protection, location scoping and account validation are
unchanged. Do not enable branding or change delivery preferences during adoption.

Locations retain the existing scoped setup forms. Per-location Add room uses
`room_location`, not the reserved `location` workspace-filter parameter. Room
counts use prefetched relationships. Square account, mapping and terminal bands
retain the existing forms, revisions, actions, permissions and provider services.
The unsupported generic integration editor and its projection routes are retired;
historical records are retained without exposing editing or credential access.
The separate Workshops/Parties customer entry page and previously shared booking
links remain supported; do not conflate them with provider integrations.

The email template preview toggle only hides the existing preview and expands
the editor. It does not rebuild the form, discard drafts, alter branding, save or
send mail. Keep its button non-submitting with `aria-controls`/`aria-expanded`.

Audit: all six booking settings pages share 1200px desktop content and responsive
padding (720px at a 768px viewport, 976px at 1024px, 358px at 390px). Remaining
optional alignment: Branding's form/preview spacing and location/room edit-form
action placement. Delivery intentionally retains the same shared selector as
SBMC. Do not change SBMC's established team presentation as incidental cleanup.

## Verification Contract

`core/tests/test_settings_layout.py` checks common inheritance and enrollment
roles/preferences, including branding capability on/off.
`scheduling/tests/test_settings_layout.py` checks booking shells, switches and
saved-message preview reuse. Retain service/form tests for persistence, isolation
and delivery; a layout assertion does not prove those behaviors.

Manually compare SBMC and booking screens at desktop, 390x844 phone, 768x1024
tablet portrait and 1024x768 landscape. Check navigation, focus, dropdowns,
switches, validation, all email link choices and branded/unbranded previews.
Responsive emulation does not replace actual Android Chrome, virtual keyboard
or printing checks. Record evidence and limitations in the release tracker.
