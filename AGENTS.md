# Persistent Engineering Instructions

These are the project owner's standing requirements for all work in this repository.

## Collaboration

- Be direct and evidence-based. Do not agree merely to be agreeable or claim
  verification that was not performed. Challenge weak assumptions and explain risks.
- Critically review your own implementation for correctness, security, performance
  and reuse before presenting it as complete.
- When requesting an independent review, ask the reviewer to challenge the
  requirements and assumptions as well as the implementation. For UI work,
  provide rendered examples and ask what a user could misunderstand or get wrong.

## Configuration Architecture

Before implementing or reviewing module access, tenant configuration, provisioning
or related operational controls, read `docs/architecture/feature-configuration.md`
and `docs/roadmaps/configuration-consolidation.md`. The target architecture is
owner-approved; changes require explicit owner approval. The roadmap records
progress, not authorization to implement or release. In Phases 1-3, run the
relevant business-profile regressions with each package. Document every temporary
migration path's purpose, affected workflows and removal condition.

Enrollment is standard, not a commercial switch. The three commercial controls
are Lead Management, Scheduling & Booking and Inventory. Preserve agreements,
role boundaries and existing records. Use existing navigation, form definitions
and publication rules for new public applications; never hide history or block
authorized servicing just because intake is unavailable. Do not add a flag for
this. Reuse scheduling participants, households and the shared program catalog
without manufacturing applications or duplicating customer directories.

## School Configuration and Shared Behavior

- School, studio, location, workshop and client-specific values and policies belong
  in a scoped YAML configuration section or database settings/records, never in
  hardcoded application logic or reusable UI components.
- Do not branch shared behavior on a customer's name, slug or ID. Use validated,
  explicit configuration and existing capabilities/permissions instead.
- Prefer database-backed settings for values authorized users must edit. Use YAML
  for operator-managed policies where no settings UI is needed. Follow existing
  configuration conventions and keep one authoritative source per setting.
- Do not make production behavior depend on a demo-only configuration loader.
  Preserve agreed reservation prices/policies when defaults change later.

## Extend Before Adding

- Before extending a shared feature for one school, compare the existing enrollment,
  booking and mixed-workflow screens and callers. Record which controls, validation,
  persistence and delivery services will be reused; explicitly justify differences.
- Preserving another school's defaults is not permission to build a parallel settings
  implementation. Share common UI and services; vary domain fields and triggers by
  capability. Review cross-configuration behavior before calling the work complete.
- Separate feature availability from a user's active preference. Enabling a capability
  must not silently activate new behavior or change existing outgoing messages.
- For email work, verify preview, test delivery and real event delivery use consistent
  rendering and settings. A template's existence does not prove its trigger runs.

- Before implementing any change, inspect existing models, services, forms,
  templates, configuration, permissions and tests for that feature and its callers.
- Extend or reuse the established behavior. Do not create competing implementations,
  duplicated business rules or a separate workflow when the existing one can serve.
- Keep code generic and expandable to other schools, studios and workshops without
  speculative frameworks or unrelated refactoring.

## Design System (Pontora)

- Staff, teacher and Ops UI uses the Pontora design system. Before building or changing UI, read
  `docs/design-system.md` and check the gallery at `/ops/design-system/`. Reuse tokens, `pt-`
  components (`static/pontora/components.css`), `templates/ui/` partials and `{% load pontora %}`
  tags (`pt_icon`, `pt_dialog`, ...) before writing anything new.
- New staff styling is a `pt-` component in `static/pontora/components.css`, never page CSS.
  CI counts the selectors in every other stylesheet and fails if any file grows. It also fails new
  colour literals, inline styles, `<style>` blocks, JavaScript style writes and retired classes
  (`LEGACY_CLASSES` in `core/design_system/audit.py`). Paying debt down is welcome: run
  `python manage.py design_system audit --tighten` and commit `baseline.json`.
- Never raise `core/design_system/baseline.json`, by hand or to make CI pass. A raise needs the
  owner's explicit approval in the conversation, recorded in the commit message as
  `Design-debt-raise-approved-by-owner: <their words, date>`; CI refuses a raise without it. Never
  add that trailer on your own judgement. The same approval is needed to add a file to `EXEMPT` or
  `SCHOOL_THEMED_CSS` in `audit.py`.
- Out of scope: embedded school forms, the family status page, the branded trial page, email
  bodies and Plushie's parent-facing pages. They follow each school's own website.
- Consistency is reviewed, not only diffed. Before/after captures prove a screen did not change,
  not that it matches the rest of the product. When touching a shared element (back links, table
  headers, buttons, dialogs, empty states), compare it with the same element on other screens.
- Review the rendered screen in the intended user's role. Check that each label,
  column, value and action answers the right question, and that the same record
  is identifiable across related workflows. An unchanged baseline can still be wrong.
- UI release gate: run the affected synthetic captures and the rendered checks in
  `docs/design-system.md`. Compare at full size for each required viewport: approved
  design (or document the gap), existing Pontora equivalent, and current screen.
  Request an independent visual review before sharing your conclusions. Record the
  revision, screenshots, differences and decisions with the review. Missing evidence,
  unexplained differences, failed checks or an unreviewed new state block sign-off.
  Never treat a passing capture or a mockup as approval to override product instructions.

## Quality and Stop Conditions

- Code must remain clean, readable, maintainable, reliable and performant. Check
  query counts and avoid per-row queries or unnecessary remote calls in shared paths.
- Preserve school/environment isolation and existing enrollment, SBMC, Stripe and
  subscription behavior unless the user explicitly requests a change to them.
- Scale tests to risk: exercise affected flows, authorization, invalid input,
  regression behavior and migrations. For money, also verify retries, concurrent
  writes, immutable payment evidence and accurate totals. Inspect changed UI manually.
- Test the meaning of displayed information against known fixture data, not just
  its presence. Verify essential information is visible at each required viewport
  before interacting with it. For example, verify that viewing and editing the
  same record show the correct school and identifier, and links open that record.
- Reuse the existing local server and database; do not create additional ports,
  databases or customer-specific implementations as an unrequested shortcut.
- If a proposed change breaks these rules, stop and re-evaluate the design. If the
  conflict cannot be resolved cleanly, explain the tradeoff and ask the user before
  proceeding. Do not conceal uncertainty or broaden scope silently.

## Iterative Test Workflow

- When the owner asks for manual testing, verify the customer journey end to end,
  from its public entry point through the resulting confirmation and persisted
  outcome. Staff-only controls and screenshots are supplemental, not a substitute.
  Identify missing test data and blocked checkout/delivery steps explicitly.

- For UI changes, review `tests/visual/inventory.json` in the same change. Add,
  update or remove affected screens, shared-component callers and reachable states.
  Exercise representative school configurations, not only the requesting school.
  Run affected visual comparisons; report inaccessible, unmatched or unverified
  states explicitly. A new local-only screen gets a local capture and a pending
  demo comparison, never an invented match. Do not auto-approve differences,
  broadly mask application UI, or loosen thresholds to make comparisons pass.
  Retain reference revisions and keep credentials/authentication state outside
  source and reports. Production capture requires explicit read-only authorization.

- UI verification must cover desktop browsers and phones for every school/demo.
  Tablet testing is additionally required for Plushie and other schools with an
  established tablet workflow, not automatically for every prospect demo.
  Test tablet portrait and landscape layouts, initially at 768x1024
  and 1024x768 CSS pixels; add the actual device viewport/browser when known.
- Verify touch usability, not only screenshots: comfortably sized tap targets
  (aim for at least 44x44 CSS pixels), no hover-only actions, accessible menus and
  dialogs, readable tables, usable inline editing and virtual-keyboard behavior.
  Check calendar actions, reservation/party details, notes, payments and Studio Prep
  where affected. Essential actions must remain reachable without clipped content.
- Record which viewport/browser/device was tested. Desktop responsive emulation
  does not prove Android Chrome or physical-tablet compatibility. Keep actual-device
  checks explicitly pending when unavailable, including printing where applicable.

- Complete targeted tests and relevant manual UI checks for each change. Do not
  start or wait for a full regression unless explicitly requested by the owner.
  When requested, start it detached and return; check its results only when the
  owner asks. Report any known failures honestly, without implying a pending run
  passed. Coordinate active runs before modifying their source or test database.
- Keep a durable log, completion/exit status, and code revision plus working-tree
  fingerprint for each run. Report full-suite verification as pending until checked;
  never attribute an earlier passing run to newer or concurrently modified code.
- On macOS, start bounded `caffeinate -i -t 7200` automatically before long or
  release-critical work. Verify its assertion with `pmset -g assertions` and
  renew before expiry while work continues. Recheck at handoffs: a CI monitor
  ending must not leave deployment or post-release checks unprotected.
- On macOS, attach bounded idle-sleep prevention to a detached test runner
  (`caffeinate -i -t 7200 -w <runner-pid>`). It must end with the runner or timeout;
  never change permanent power settings. Lid closure can still suspend execution.
  For an unexpectedly long run, inspect log modification times, child-process CPU
  time and sleep/wake history before calling it active, stalled or slow. GitHub CI
  remains the laptop-independent release check.
- Do not overlap test runs against the same test database. If the prior run is still
  active, coordinate its completion or cancellation before starting another run or
  changing the code it is testing. Do not create extra databases as a workaround.
- Before an approved release or push, report targeted results and the status of
  any explicitly requested regression. Do not claim older runs cover newer code;
  preserve GitHub CI and production-promotion checks.

## Release Tracking

- Maintain `docs/release-tracker.md` for changes awaiting demo review, production
  approval or activation; do not rely on chat history as the release record.
- Pushes to main automatically deploy demo web and maintenance after CI passes.
  Production web and maintenance remain manual, pinned to an approved revision.
- Before production promotion, review every intervening change and its migration
  dependencies. Keep unapproved workflows disabled using scoped configuration;
  if the code itself must be excluded, follow the release-branch procedure in
  `docs/demo-production-separation.md` and test the exact resulting revision.
