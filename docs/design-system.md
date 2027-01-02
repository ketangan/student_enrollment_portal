# Pontora design system in code

The visual reference is the **Pontora Design System** artifact
(https://claude.ai/artifact/HE6YdB9pTVMvXrMEmr1HQn): components, usage rules and the
old-to-new class mapping. This page explains how product code uses it. A live
gallery rendered by the real templates and CSS is at **`/ops/design-system/`**
(Ops access).

## Pieces

| Piece | Where | Notes |
|---|---|---|
| Tokens (source) | `core/design_system/tokens.json` | Base (staff) theme only. Never add a school here. |
| Tokens (CSS) | `static/pontora/tokens.css` | Generated: `python manage.py design_system build`. Every name starts `--pt-`. |
| Components | `static/pontora/components.css` | Every selector starts with a `pt-` class, so it changes nothing until markup opts in. |
| School brand values | school YAML `branding.tokens` and `branding.fonts` | Emitted by `{% pontora_brand school %}`; validated, see below. |
| Template tags | `{% load pontora %}` | `pontora_tokens`, `pontora_components`, `pontora_brand`, `brand_style`, `pt_backdrop_style`, `pt_image_src`, `pt_icon`, `pt_dialog`, `pt_capture` |
| Partials | `templates/ui/` | `alert.html` (optional `action_url`/`action_label`), `badge.html` (`tone` success/info/warning/danger/neutral; warning and danger add their icon), `dialog.html` (via `pt_dialog`), `messages.html`, `app_header.html`, `customer_header.html`, `customer_footer.html`, `forms/` (`forms/input.html`: one FormField for a view that validates by hand, without a Django form) |
| Forms | `core/design_system/forms.py` | `default_renderer = PontoraFormRenderer` on a form renders FormField markup |
| Dialog behaviour | `static/pontora/dialog.js` | `data-pt-dialog-open="id"` opens, `data-pt-dialog-close` closes; `data-pt-dialog-validate="form-id"` runs that form's browser validation before opening |
| Disclosure behaviour | `static/pontora/disclosure.js` | `data-pt-toggle="id"` toggles `data-open` on the target and keeps `aria-expanded` in step. A target with `data-pt-dismiss` also closes on outside click or Escape (focus returns to the trigger). Used by the app header menus and expandable table rows (`tr.pt-collapsible`). |
| Copy behaviour | `static/pontora/copy.js` | `data-pt-copy="id"` copies the target's value or text; `[data-pt-copy-label]` inside the button reads "Copied" for 1.5s |
| Page layout | `components.css` | `pt-main` (`--form`, `--wide`), `pt-stack`, `pt-columns` (`--aside`), collapsing to one column at 900px; `pt-appbar--wide-nav` collapses a long nav at 1180px |
| Icons | `core/design_system/icons/` | Approved Lucide subset (ISC). `{% pt_icon "trash-2" %}`, `size="sm"` for 16px. Added in Ops migration: `menu`, `external-link`, `copy`, `log-out`; in step 6a: `rotate-cw`, `inbox`; in step 6d: `layout-dashboard`, `calendar-days`. Copy the SVG from the bundled Lucide (`static/demo/plushumi/assets/lucide.js`, v0.468) so paths match. |

## Using it on a page

```django
{% load pontora %}
<head>{% pontora_tokens %}{% pontora_components %}{% pontora_brand school %}</head>
<body class="pt-page">
  <button class="pt-btn pt-btn--primary">{% pt_icon "plus" %}Add material</button>
  {% include "ui/alert.html" with variant="danger" message=error only %}
  {% pt_dialog "cancel-booking" title="Cancel this booking?" danger=True %}
    <p>The family is emailed.</p>
  {% pt_dialog_footer %}
    <button class="pt-btn pt-btn--secondary" type="button" data-pt-dialog-close autofocus>Keep booking</button>
    <button class="pt-btn pt-btn--danger" type="submit" form="cancel-form">Cancel booking</button>
  {% endpt_dialog %}
  <script defer src="{% static 'pontora/dialog.js' %}"></script>
</body>
```

`pontora_brand` must come after `pontora_tokens`. Destructive actions always go through a
danger dialog with `autofocus` on the safe button.

Touch and layout rules built into the components (do not re-implement per page):

- Under `pointer: coarse`, a `.pt-link` that leads a table cell or a `<dd>` grows to 44px
  using the cell padding. Give every table row an identity link to its detail page (as
  the Ops tables do), so phones never depend on an action column scrolled off-screen.
- Use `.pt-table--flush` on a `.pt-table` inside padded content to align the
  outer cells with adjacent totals. It narrows phone gutters and keeps amounts intact.
- `.pt-table-scroll` and `.pt-table-wrap` are positioned, so they also clip `.pt-sr-only`
  text in cells; an unpositioned scroll wrapper lets that text widen the whole page.
- `.pt-tick` is 24px visually with a 44px hit area (`::after`, inset from the padding box).
  Capture reports still list it at 24px because they measure the visible box.
- Muted ink (`--pt-ink-muted`) passes contrast only on `surface`. Text on the canvas or
  on `accent-soft` uses `--pt-ink-secondary` (tabs, pagination status, selected list rows).
- **Segmented controls.** Add `.pt-segmented--strong` to `.pt-segmented` for
  compact range buttons with a filled selected state. Use `.pt-segment` buttons
  with `aria-pressed` (one true). Header view switches deliberately keep the
  default selected style. Data attributes are behavior hooks, not styling hooks.
- **Touch sizing is by pointer, not width.** Dense controls (`.pt-btn--sm`, `.pt-segment`,
  chips with a remove button) are 36px for a mouse at every width and 44px under
  `(pointer: coarse)`. Page stylesheets follow the same rule: put touch sizes in a
  `@media (pointer: coarse)` block, never in a `max-width` query. (The legacy school-admin
  rule, `(max-width: 1024px), (pointer: coarse)`, still applies to `.dash-main` pages only.)
- **`hidden` only works on `pt-` classes by default.** `components.css` re-asserts
  `display: none` for `[hidden]` on elements with a `pt-` class. A page class that sets
  `display` (flex bars, popovers, rows) needs its own `.x[hidden] { display: none }` (or a
  page-level `[hidden]` rule), otherwise `el.hidden = true` silently does nothing. Toggle
  visibility with `hidden` (and `aria-expanded` on the trigger), not inline `style.display`.
- **No global margin reset.** Paragraphs, lists and `dl` keep browser margins. A page that
  lays out its own blocks resets them softly, e.g.
  `:where(.record-page) :where(p, ul, ol, dl, pre) { margin: 0 }`, and spaces blocks with
  `gap` or explicit classes.
- **Removable chips:** `<div class="pt-chips">` holding
  `<span class="pt-chip pt-chip--info"><span>Label</span><a|button class="pt-chip__remove" aria-label="Remove …">{% pt_icon "x" "sm" %}</…></span>`.
  The remove control covers the chip's full height, border included (32×36 mouse, 44×44 touch).
- **Tabs that switch panels in place** use `role="tablist"`/`role="tab"` with
  `aria-selected`, `aria-controls`, a roving `tabindex` and Left/Right/Home/End keys; panels
  are `role="tabpanel"` with `hidden`. Tabs that navigate are links with `aria-current`.

## Page frames

| Frame | Partial | Pages |
|---|---|---|
| AppHeader (staff) | `ui/app_header.html` with `{% account_menu %}` | `ops/base`, `school_admin/header` (school admin, and school-layout scheduling pages), `scheduling/base`, `scheduling/teacher_base` |
| Notices | `{% school_notices school billing_url trial=… as shell_notices %}` into `ui/alert.html`, plus `ui/messages.html` | Demo session, payment overdue, trial ending/expired, Django messages |
| CustomerHeader / CustomerFooter | `ui/customer_header.html`, `ui/customer_footer.html` | `scheduling/public_base` (and visits), `school/public_base` (and appointments), `family_base`, `experience/base`, `public_schedule` |
| AuthCard | `registration/auth_base.html` | Sign in and the four password-reset pages |

Customer pages show the school, not Pontora. `{% customer_presentation business as shell %}`
reads the school's configuration once: the bar colour is `branding.tokens.brand` (none gives a
plain white bar, never a colour guessed from `branding.theme`), the logo is
`scheduling.customer_experience.logo` or else the school's `logo_url` (else its name), and
Pontora appears only as the "Powered by Pontora" footer, which
`scheduling.customer_experience.show_powered_by: false` removes. The head emits
`{% brand_style shell.brand %}`.

Rules for every frame:

- **Prefix base-level variables** (`shell_notices`, `shell_billing_url`). A top-level
  `{% … as name %}` in a base template is visible to every child page and silently replaces
  the view's variable of the same name; a base `as notices` once blanked the lesson booking
  confirmation history.
- **Keep the frame self-contained.** A frame on a page whose content still uses legacy CSS
  never puts `pt-page` on `<body>` or `pt-main` on `<main>`; frame components set their own
  font and line height. Legacy element rules (`a`, `button`, `select`…) carry the guard
  `:where(:not([class^="pt-"], [class*=" pt-"], [class^="pt-"] *, [class*=" pt-"] *))` so they
  cannot restyle a frame. The capture's `styleLeaks` check (below) proves it.
- **Strict pages.** `scheduling.views_family.private_page` serves `default-src 'self'`. Emit
  styles only with `brand_style`, `pontora_brand` or `pt_backdrop_style`, and image URLs with
  `pt_image_src`: they record the exact `<style>` hash and logo origin (`core/csp.py`) and the
  policy admits only those. Never put `style=""` in a frame.
- A child's `{% block %}` can feed a component through `{% pt_capture as name %}`
  (`public_base` uses it for each page's home link).

## Page stylesheets added in step 6a (school admin)

Token-only stylesheets (no colour literals; `design_system audit` enforces it) for screens
whose layout is not a shared component:

| Stylesheet | Screens | Notes |
|---|---|---|
| `static/school_admin/records.css` | Submissions and leads lists | Search card, column menus (shared `column-filters.js`), dense table, status select, fixed bulk bar |
| `static/school_admin/record.css` | Submission and lead detail | Header card with pipeline, two-column grid (one column at 768px), snapshot tables, notes, activity, print layout |
| `static/school_admin/broadcast.css` | Broadcast compose, sent history, preview | Email-client compose rows (borderless fields underline their row on focus), audience popover, merge-field menu, sent list |
| `static/school_admin/bulk-print.css` | Bulk print document | Standalone monochrome print page; screen-only toolbar |
| `static/admin/email-template-editor.css` | School admin and bookings template editors | The shared token picker and editor body |
| `static/school_admin/settings-panels.css` | Settings panels (`school_admin/settings.html`); the recipients card also on `school_admin/email_workspace.html` | Facts rows, features checklist, copy-link rows, form-content overrides (stack at 600px). Behaviour in `static/school_admin/settings.js`; recipient validation in `static/admin/notification-recipients.js` (on submit, then on input: validating on blur moved Save under the pointer) |

### Settings chrome (step 6b)

- `shared/settings_base.html` gives school admin a `pt-main`; `shared/settings/heading.html` is a
  `pt-page-header` for every caller. Bookings keep their 20px title (`.booking-admin h1` in
  `admin-theme.css`) until bookings migrate.
- School admin sections (`school_admin/settings_navigation.html`) are `pt-tabs`. In-place sections
  are buttons with `aria-current="page"` (the URL's `?tab=` changes with them, and the nav also holds
  links), not a `tablist`. Panels are rendered with `hidden` by the server, so they work without JS.
- Bookings section tabs (`scheduling/settings/navigation.html`, `.settings-tabs`) stay as they are until
  bookings migrate: every bookings page and `reservation-workspace.js` use them.
- The team panel and its dialogs (`shared/team/*`, school admin and bookings Access) are `pt-card`,
  `pt-table` and `pt-dialog`. In bookings, keep legacy table density and typography scoped
  to tables without `pt-table`. Preserve horizontal scrolling and touch targets on wide grids.
  Use `pt-title-3` for card headings and `pt-title-2` for dialog titles. In dialogs, use a
  `div.pt-alert` so paragraph margins do not override alert spacing.
- `.pt-input.pt-mono` / `.pt-textarea.pt-mono` now render monospace (keys, links, snippets); the size
  stays 14px, 16px on touch.
- Billing (`school_admin/billing.css`): plans are `pt-card.billing-plan-card` in `.billing-plan-grid`;
  `--current` adds the accent ring. Price buttons come from `includes/billing_price_options.html`
  (current plan, custom, active subscription, monthly/annual, or an empty note), shared by every
  standard plan. The agreed-price card reuses the same card and button classes.
- `.pt-empty` centres a `pt-btn-group` placed inside it (`feature_disabled.html`).
- Reports (`admin/reports.css`, `admin/reports.js`): bar widths come from `--rp-w` set inline
  (custom properties only, which the audit allows); chart colours are classes, never JS. The five
  data fills are report-local until the design system defines data colours (see the release tracker).
- Dashboard (`school_admin/home.css`): `pt-stat`, a `dl` glance card and the work queue tablist; the
  two-column `.dash-grid` stays shared with the bookings workspace until 6d.
- `pontora/tabs.js` drives any `role="tablist"` of `role="tab"` buttons with `aria-controls` (click,
  arrows, Home/End); the server renders the selected tab. `pontora/copy.js` (`data-pt-copy`) is the
  only copy-to-clipboard handler; both load in the school admin frame.
- Removing CSS: search for dynamically built class names too (`--{{ ... }}` in templates, class
  strings in Python) before deleting a modifier. The bookings workspace builds `dash-kpi-*--{color}`.

## Legacy staff stylesheets (until step 6)

- `dashboard.css` keeps its `--dash-*` names as aliases of the Pontora tokens, so the
  tokens stay the one source of truth for the bookings, school-admin and teacher pages.
- On the bookings workspace (`.booking-admin`), text on the canvas uses
  `--pt-ink-secondary`, and KPI status links use the status tokens.
- Touch targets there (`@media (pointer: coarse)`, end of `admin-theme.css`): controls
  (back links, quick filters, menu items) take the control height; text links get a
  positioned `::after` hit area, so no layout moves. A link alone in its table cell, and
  an activity row's name, stretch over the whole cell or row. Do not change a link's
  `display` or margins for this: flex items and sized controls collapse. Captures still
  report these links at their visible size; verify them with `elementFromPoint`.
- School admin (`.dash-body:not(.booking-admin)`, end of `dashboard.css`; settings pages in
  `settings.css`) uses the same convention under `@media (max-width: 1024px), (pointer:
  coarse)`: buttons, selects and text inputs take `min-height: 44px` (it wins over inline
  heights), text links get a `::after` hit area, and a table row holding a text link is
  44px tall so its hit area cannot cover the next row's link. Inline icon buttons that
  follow a link (`.copy-btn`) keep their size and get a hit area that extends rightwards
  only. The generic table-link and KPI-link hit areas are shared with bookings; those
  bookings rows are not yet heightened (see the release tracker).
- Status colours on `.dash-body` are scoped with the `.dash-body` prefix: bookings'
  `.booking-admin a:where(...)` link colour (0,1,1) otherwise beats single-class rules.
- The lead and submission status pipeline lives in `dashboard.css` (`.sub-pipeline`); a
  step the user cannot choose is `.sub-pipeline__step--unavailable`, not faded opacity.
- Booking calendar (`calendar.js`, `calendar.css`; Plushie, school layout and bookings
  dashboards):
  - The week view uses EventCalendar's own `columnWidth` (week view only), with a minimum
    day column from `--calendar-day-min-width` (86px; 96px at ≤640px). Below that the grid
    scrolls inside `.ec-main`, where EventCalendar keeps the time labels and day headings
    pinned. Do not put a `min-width` on `#booking-calendar`: the outer box then scrolls
    instead, the time labels scroll away, and a tablet in portrait loses part of Saturday.
  - On touch screens `--ec-event-col-gap` is 2px, so two sessions at the same time each
    stay at least 44px wide (tablet portrait 44px, phone 47px).
  - EventCalendar's table roles are flattened to `presentation` after each render (events
    are labelled buttons, not table cells), and its grid-position attributes are removed.
- Sticky save bars cover the bottom of their scroller, and the browser does not scroll
  keyboard focus past them (WCAG 2.4.11). Reserve the bar with `scroll-padding-bottom` on
  the element that scrolls: a constant for a fixed one-row bar (`teacher-create.css`),
  or a measured `--save-bar-space` custom property for the calendar editor dialog, whose
  bar differs per form and wraps on phones. JavaScript sets only custom properties; CSS
  does the styling (the design audit rejects other `.style` writes).
- A chart that repeats information the page already gives in text (teacher and room week
  timelines) is hidden from assistive technology as a whole, not block by block; links
  inside it get `tabindex="-1"`. An empty labelled group is noise to a screen reader.
- A table box that scrolls sideways and holds no focusable control gets
  `role="region"`, `aria-labelledby` its heading and `tabindex="0"`.

## School brand values (YAML)

```yaml
branding:
  tokens:            # allowed: brand, brand_soft, brand_selected, brand_strong, on_brand, accent,
    brand: "#ff8a92" #   accent_hover, accent_soft, on_accent, link, focus, step_done, font_family
    on_brand: "#252525"
    font_family: "Jakarta, Arial, sans-serif"
  fonts:             # static files the font_family needs
    - {family: Jakarta, src: demo/plushumi/assets/regular.ttf, weight: 400}
```

Colours must be `#rrggbb`; font stacks are plain names; font files must be static
files. Invalid values are dropped and logged, and `core/tests/test_design_system.py`
rejects them in every repository config, including on-brand and focus contrast.

In the booking flow (`scheduling/experience.css`), primary actions (Continue, Pay) use
`accent` / `accent_hover` / `on_accent`. A school that sets none gets the Pontora blue
default. The participant tab and boundary notes use `brand` / `brand_soft`, and completed
steps use `step_done`.

`branding.tokens` styles Pontora-hosted pages (booking, parties). It is a different
setting from `branding.theme` / `branding.custom_css`, which style the **embedded
enrollment and trial forms** to match each school's own website. Those forms are
deliberately outside the design system.

## Rendered review gate

The browser jobs run the `designGate` inventory states on local synthetic data. Each lists
components that must be visible. To run both groups together from the repository root:

```sh
PONTORA_BROWSER_QA=1 PONTORA_VISUAL_OUTPUT=test-results/design PONTORA_VISUAL_LABEL=review PONTORA_DESIGN_GATE=1 python -m pytest -p testing.browser --liveserver=localhost:8765 --maxfail=0 tests/visual/capture_{shell,ops,school,admin,bookings}.py
```

Run only when no other tests are using the database. For changed states outside this set,
run the selected fixture command below too. The same checks run on every fixed-data capture.
`scripts/visual/design.js` inspects visible shared controls, including compact and touch
variants. Payments also checks closed dialog copy; do not remove provider safety notices.
Add a gate scenario for a new shared pattern and a deliberate failure test for a new rule.

Reference controls: Ops Submissions (filters, table), Enrollment Submissions (dense rows),
Team (dialog), scheduling calendar (compact toolbar), workshop calendar and Studio Prep
(touch actions), Reservations and booking-only Payments (table inheritance).
Compare Payments to those peers and the v3 pages mapped by viewport in
the inventory. A design gap is pending review, not approval. Keep original mockups local.
Include full-size evidence for all required viewports and the independent review in the PR;
list open differences explicitly. Automated style checks cannot approve wording, information
hierarchy or design fidelity. Existing differences require review, never a silent exemption.

## Enforcement (CI)

`core/tests/test_design_system.py` runs `core/design_system/audit.py` against
`core/design_system/baseline.json`:

- **Ratchet.** Per file it counts inline `style=""` (custom-property-only styles such as
  `style="--pct:40%"` are allowed), `<style>` blocks, colour literals outside
  `tokens.css`, JavaScript that sets styles, and retired classes (`LEGACY_CLASSES`).
  A count may only go down; new files start at zero.
- **Page CSS only shrinks.** Every stylesheet outside `static/pontora/` is counted by
  selector (`legacy_css_selector`), so new staff styling has to be a `pt-` component in
  `components.css`, whose selectors must all style `pt-` markup. Stylesheets that follow a
  school's own website (Plushie's parent pages, checkout, the branded trial page) and Django
  admin CSS are listed in `audit.SCHOOL_THEMED_CSS` and not counted.
- **No raised baseline.** `core/design_system/baseline_guard.py` runs in CI against the commit
  a push or pull request builds on. Any raised count fails unless a commit in the range carries
  `Design-debt-raise-approved-by-owner: <the owner's words, date>`, added only after the owner
  explicitly approved the raise.
- **Dead code.** Unreferenced static files and templates, and `pt-` classes that no
  product template uses yet (`unadopted_class`). Debt only ever shrinks.
- Paying down debt fails the test until the baseline is tightened, so it can't grow back:

```
python manage.py design_system audit            # report
python manage.py design_system audit --tighten  # after removing debt; refuses if any grew
python manage.py design_system check            # tokens.css matches tokens.json
```

Outside the rules on purpose: embedded enrollment/trial/family-status forms and their
stylesheets (`forms.css`, `static/schools/`), email bodies, demo website mocks under
`templates/demo/` and `static/demo/`, and third-party code. The list lives in
`audit.EXEMPT`; extend it, or `audit.SCHOOL_THEMED_CSS`, only for the same reasons and with
the owner's approval.

## Migrating a screen

1. Replace markup with `pt-` components; put `pt-page` on `<body>` once the whole shell is migrated.
2. Delete the old CSS rules (and files) whose last user went away, in the same change.
3. Add retired class names to `LEGACY_CLASSES` so they cannot return.
4. Run `design_system audit --tighten` and commit the smaller baseline.
5. Add or update affected screens and states in `tests/visual/inventory.json`. Verify each batch with
   browser tests (behaviour, `assert_accessible`, `assert_fits`, touch-target sweep; mouse and touch,
   1280 and 390, plus both tablet orientations for bookings). Compare captures once per slice, limited
   to the touched fixtures, before the push (owner decision, Dec 10 2026).

## Removing dead page CSS

`python manage.py design_system deadcss --coverage <evidence...> [--apply]` removes a selector
from a counted page stylesheet only when two independent checks both say it is dead:

1. **Static.** It needs a class or id that no template, Python module, YAML config or script
   (vendor JavaScript included; stylesheets and tests excluded) contains. Class names built at
   runtime (`"status-" + x`, `f"badge--{kind}"`) protect every selector with that prefix.
2. **Observed.** No captured or crawled page matched it, and it was not "unknown" (a selector the
   browser could not test, such as one using a state pseudo-class it cannot strip).

Evidence comes from capture runs taken with `PONTORA_CSS_AUDIT=1` (each screen writes
`css-audit/<screen>.json`: matched and unknown selectors plus a computed-style snapshot of
every element) and from JSON files of the same shape. Rules whose selectors are all dead go;
partly dead rules keep their live selectors; emptied `@media` blocks go. The command refuses to
write if the result differs from the original by anything but the reported selectors.

Proving the removal changed nothing:

```
PONTORA_CSS_AUDIT=1 node scripts/visual_compare.cjs --fixture bookings --label before   # every fixture
python manage.py design_system deadcss --coverage local-artifacts/ui-baselines/*-before-* --apply
PONTORA_CSS_AUDIT=1 node scripts/visual_compare.cjs --fixture bookings --label after
node scripts/visual_compare.cjs --compare <before run> <after run>     # pixels
# then compare the css-audit "styles" arrays element by element: they must be identical
python manage.py design_system audit --tighten
```

Remove section comments the deletion leaves without rules. A selector the evidence never
reached stays; widen the evidence (more fixtures, a crawl of real pages) rather than relaxing
either check.

## Before and after captures

Screens with `"fixture": "ops"` in `tests/visual/inventory.json` are captured from fixed,
fictional data (`tests/visual/ops_fixture.py`). The server and browser clocks are frozen,
the disposable test database is used, and GitHub, Google Sheets and local report sources
are stubbed. Two captures of the same code therefore match pixel for pixel, so any
difference between "before" and "after" comes from the code.

```
node scripts/visual_compare.cjs --fixture ops --label before        # before migrating
node scripts/visual_compare.cjs --fixture ops --label after         # after migrating
node scripts/visual_compare.cjs --compare local-artifacts/ui-baselines/<before run> local-artifacts/ui-baselines/<after run>
node scripts/visual_compare.cjs --fixture ops --label after --screens ops-users,ops-incidents
```

- Screens with `"fixture": "shell"` (`tests/visual/shell_fixture.py`) cover the page frames:
  five fictional schools with the states each frame can show.
- Screens with `"fixture": "bookings"` (`tests/visual/bookings_fixture.py`) cover the
  bookings workspace and customer flow of a Plushie-shaped school (fictional Stitch &
  Story Studio) at desktop, phone and both tablet orientations. Its records are made
  through the app's own services (workshop setup, inventory, reservations, payments,
  party inquiry and review), with UUIDs from a seeded generator.
- Screens with `"fixture": "admin"` (`tests/visual/admin_fixture.py`) cover the enrollment
  school admin of a fictional SBMC-shaped school (Cedar Music School: sectioned form,
  custom statuses, programs and sessions, tags, leads at each stage, templates, a sent
  broadcast) as owner, editor and viewer, at desktop and phone.
- Screens with `"fixture": "school"` (`tests/visual/school_fixture.py`) cover the
  simplified school layout with three fictional schools: Harbor Strings Academy
  (SBMC-shaped: instructors, rooms, calendar, private/trial/group sessions, the
  enrollment admin), Linden Language Studio (Brigitte-shaped: lessons only, a teacher
  login, family access, time off) and Maple Learning Center (ERD-shaped: workshops, camps,
  public pages). Desktop and phone; the Harbor calendar also at both tablet orientations.
  It reuses Cedar's submission and lead helpers from `admin_fixture.py`.
- `bk-calendar` captures Plushie's booking calendar (the bookings fixture turns
  `calendar_enabled` on, as Plushie has it).
- The capture's live server always listens on `localhost:8765`, so absolute links shown on
  pages (status and enrollment links) are identical between runs.
- `testing/settings.py` serves static files from the source folders
  (`WHITENOISE_USE_FINDERS`). A stale local `collectstatic` output would otherwise hide
  stylesheet changes from local browser tests while CI, which has none, sees them.
- `frozen_clock()` in `tests/visual/fixture_capture.py` also pins the `timesince`
  filter, which reads the wall clock rather than `timezone.now`.
- Each capture also records `styleLeaks`: the frame (AppHeader, notices, brand bar,
  footer) is cloned into a clean same-origin frame with only Pontora's CSS and the
  school's brand values, and any computed-style difference is listed. It must be empty.
- Each capture is a full-page JPEG at desktop 1280px and phone 390px (touch, mobile).
  Every capture also records axe-core WCAG 2.2 AA results and tap targets under 44px,
  shown per screen and as run totals. Links inside running text are counted separately.
- A taller or shorter page counts as changed. Pixel and control differences need
  review; they are not automatically regressions, and nothing is auto-approved.
- Reports open at `/ops/ui-baselines/` (local, DEBUG, superuser) and stay in the ignored
  `local-artifacts/` folder. They contain fixture data only, but are not committed.
- The capture refuses to start while a regression run holds `test-results/regression.lock`.
  It flushes and reseeds the test database, the same one targeted test runs use.
- Desktop and phone here are Chromium emulation. Physical phone and tablet checks stay
  pending until done on a device.
- New state: add an inventory entry with `actions` (`click`, or `submitInvalid` for
  server-side errors on the page's own form), or a stubbed `fixtureState`. A `click`
  action only reveals UI (menus, dialogs, row details): the capture refuses to click a
  link or submit button, and selectors may not mention sign-out, delete or remove.
- A capture counts as "inaccessible" (sign-in page) only when a form has a
  `current-password` field beside a visible username field. Create-user, SMTP and
  set-password forms, and dialogs that mention signing in, are not sign-in pages.
