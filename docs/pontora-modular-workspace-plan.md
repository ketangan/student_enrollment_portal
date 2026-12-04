# Pontora Modular Workspace Plan

Updated: December 1, 2026.
Status: part 1 baseline recorded; prioritized student-detail tags implemented
locally for review. Broader workspace changes and tag-based Broadcast are pending.
Starting revision: `91750d10ab8ce8b0cacc6ad546c5d3ae8a57bec2`.

## Objective

One consistent Pontora admin experience, reusable school configuration presets,
and clean sample data. Enrollment Request Demo is the local reference showcase.
Do not create a separate customer-specific application or redesign SBMC/Plushie
as a side effect. Public branding may vary without changing admin design tokens.

Proposed product destinations: Dashboard, Admissions, People, Schedule, Bookings,
Inventory, Communications, Reports and Settings. These are product groupings,
not a requirement to fit nine links into the existing horizontal header.
Admissions groups leads and applications conceptually; moving existing navigation
is a separate review, not authorized by this document.

Schedule answers when/where an activity happens; Bookings answers who reserved
it and what action is needed. Both must use the same records, availability rules
and edit actions. Public self-booking is independent of staff-managed scheduling.
Bookings may require scheduling infrastructure even if its calendar is not shown.

## Non-Negotiable Compatibility

- Preserve SBMC and Plushie appearance, enabled features, permissions, defaults,
  outgoing messages, booking policies, historical records and payment evidence.
- Cosmetic does not mean risk-free: shared CSS/templates/scripts can affect both
  clients. Compare actual callers and use existing components before extending.
- No customer-name/slug/ID conditionals in shared behavior or styling. Use existing
  validated presentation policies where sufficient; any new opt-in preset must
  be generic, narrowly scoped, and default to existing behavior.
- Separate capability availability, active preference and role permission.
  Navigation visibility is not authorization. Disabling new intake must not make
  outstanding bookings, payments, credits or historical records unmanageable.
- Keep one authoritative source per setting. Do not introduce a second flag store
  or a competing configuration service. New controls should compose existing
  capabilities, settings and policies with validated dependencies.
- No live-client configuration/data writes, no customer email or payment activity,
  no push or production deployment under this plan. Local sample credentials only;
  reset Enrollment Request Demo's local password to `admin` only if necessary.
- Every batch needs targeted tests and relevant manual UI checks. Full regression
  only when requested; previous passing results do not cover subsequent changes.

## Source Audit Findings

- Enrollment and scheduling share headers/tokens but use separate base templates
  and styling layers. Page-local inline styles add further drift. Start from
  `templates/school_admin/base.html`, `templates/scheduling/base.html` and the
  established contract in `docs/shared-settings-ui.md`.
- Access/configuration is split across `core/services/feature_flags.py`,
  `scheduling/capabilities.py` and `scheduling/school_navigation.py`. These serve
  different purposes but do not yet provide one complete operator workflow.
- Inventory's optional policy removes a workshop form control; it is not a
  universal inventory URL access gate. Do not describe it as full disablement.
- `core/views_broadcast.py` builds audiences from leads and submissions, not all
  lesson households/students or reservation customers. Reuse its preview,
  delivery and history flow when extending audiences; preserve SBMC behavior.
- Identity spans leads, application JSON, lesson households/students and booking
  records. Existing verified application links should be reused. Shared email
  addresses are not sufficient evidence to merge people or children.
- `scheduling/inventory_models.py` already separates stock/materials/deliveries
  from booking allocations, but ownership uses SchedulingProfile and allocations
  reference Reservation. General equipment lending, valuation and purchasing
  workflows are not established by those models.

These are source findings, not a completed browser audit or production-readiness
claim. Historical findings remain in `docs/enrollment-demo-product-audit.md`.

## Work Packages

### Priority Update: Emily's Feedback

Bring student tags + tag-filtered Broadcast (package 4) and an isolated teacher
availability/trial-booking demo (packages 3/7) ahead of broad Inventory/reporting
expansion and a full People redesign. Preserve the existing workflow and reuse
current screens. See [the focused SBMC proposal](sbmc-tags-and-trial-demo-plan.md)
for scope, record-identity limits, recipient safety, hosted-preview restrictions
and live MakeMusic preservation. These are planned features, not cosmetic changes
or authorized live activations. Complete only bounded presentation prerequisites.

### 1. Baseline and Screen Inventory

Status: complete for the bounded local baseline. See
[the December 1 screen inventory and findings](enrollment-demo-ui-baseline-20261201.md)
for captured pages, client references, configuration fingerprints and explicit
limits. This is not full behavioral or hosted-client acceptance.

- Capture local configuration and representative UI baselines for Enrollment
  Request Demo, SBMC and Plushie without changing their settings.
- Inventory every enabled demo destination and its list/detail/create/edit paths:
  dashboard, leads, applications, schedule, bookings, teachers/availability,
  programs, reports, communications and each settings tab. Record inaccessible
  or disabled screens separately rather than claiming they were tested.
- Record shared templates/forms/services, visual discrepancies and behavior gaps.
  Classify each proposed fix as presentation-only or behavior/configuration work.
- Completion: a screen/check matrix with screenshots, expected defaults, proposed
  scope and outstanding questions. This establishes the first cosmetic batch.

### 2. Consistent Demo Presentation

Status: pending package 1; first implementation batch.

- Reuse existing SBMC/Pontora headings, fields, buttons, tables, page widths,
  spacing, tabs, inline editors and responsive navigation. No replacement theme.
- Correct demo inconsistencies in small screen-family batches. Preserve form
  actions, validation, persistence, permissions and notification behavior.
- Completion: enabled demo screens are visually consistent, save/reload and
  validation paths work, and affected SBMC/Plushie screens match their baselines.
- Explicitly excluded: feature activation, menu reorganization, identity changes,
  new Broadcast audiences, Inventory lifecycle rules and new report calculations.

### 3. Coherent Feature Configuration and Navigation

Status: proposed; design/behavior approval required before implementation.

- Define a module/dependency matrix over existing capabilities and policies.
  Specify unavailable, available-but-inactive, active and intake-paused behavior.
- Provide an operator configuration entry point using existing authoritative
  stores; derive navigation from effective features and staff permissions.
- Introduce the Schedule/Bookings grouping and other navigation changes as an
  opt-in presentation where approved; no automatic migration of live clients.
- Completion: enable/disable and direct-URL tests, dependency validation,
  historical-access preservation and unchanged legacy configurations.

### 4. People and Communications

Status: proposed; split into separately reviewed identity and audience batches.

- Start with linked views of existing records, not a wholesale identity migration.
  Keep adults, guardians, children and staff roles distinct and school-scoped.
- Group existing Broadcast, templates, notifications and history coherently.
  Extend existing audience selection only with explicit approval and previewed
  recipients; preserve existing SBMC audiences and sending semantics by default.
- Completion: correct cross-links, verified identity handling, audience/deduplication
  rules, consent/suppression review, role isolation and consistent preview/send
  behavior. Do not promise a unified inbox that is not implemented.

### 5. Inventory as a Reusable Module

Status: proposed; behavior approval required.

- Expose existing stock counts, adjustments, thresholds and deliveries without
  requiring staff to configure catalog recipes for basic stock management.
- Keep reservation allocations and consumption an optional integration, reusing
  current services. Preserve Plushie's allocation/consumption behavior exactly.
- Resolve access and disablement semantics explicitly, including existing stock
  commitments. Do not silently repurpose the current control-visibility option.
- Completion: standalone stock and booking-linked scenarios, location isolation,
  historical commitments and Plushie compatibility verified. Asset lending,
  purchasing and financial valuation remain out of scope.

### 6. Reports Across Enabled Modules

Status: proposed; audit definitions before adding calculations.

- Inventory existing reports and reuse them before introducing new metrics.
  Define lead conversion, enrollment, bookings, attendance and stock measures;
  prevent double counting a person or transaction across linked records.
- Completion: enabled-module navigation, permissions, filters and reconciled
  totals/exports. Existing SBMC report definitions remain unchanged by default.

### 7. Repeatable Demo Presets and Handoff

Status: pending validated preceding batches; can ship incrementally.

- Provide reusable presets such as admissions-only, lessons and studio workshops
  through existing provisioning/configuration conventions, not copied screens.
- Reuse seed commands with clean fictional data, current useful dates and safe
  repeatability. Preserve customer data and distinguish fixtures from migrations.
- Document supported workflows, unavailable capabilities, local/demo delivery
  safeguards, reset steps and an end-to-end demo script. Never imply that a
  feature toggle removes preview-only restrictions or configures providers.
- Completion: a preset can be provisioned and demonstrated with documented
  commands and no manual database repair; release/activation still needs approval.

## Verification and Progress

For each batch, record changed files, reused components, configuration changes
(including an explicit none), targeted results, browser/device/viewports,
screenshots, limitations and rollback steps in `docs/release-tracker.md`.
Check desktop and phone for affected schools. For affected Plushie workflows,
also check 768x1024 and 1024x768 tablet layouts and touch interactions. Label
emulation honestly; physical-device and printing checks remain pending if absent.
Test action reachability, focus, validation, menus, overflow and save/reload,
not only page-load screenshots. Coordinate active test runs before source edits.

Part 1 completed read-only local browser checks and representative visual review;
evidence and limitations are in the baseline report. No application test suite was
started. No application code, business settings or feature availability changed;
normal local login/session/page-view audit records may have been written.
