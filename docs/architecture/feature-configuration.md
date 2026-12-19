# Pontora feature configuration

**Owner-approved target architecture.** Original proposal: 17 December 2026. Changes to the approved direction require explicit owner approval. This describes the target, not today's entitlements or permission to migrate them. See the [execution record](../roadmaps/configuration-consolidation.md) for authorization and the [dated evidence](../roadmaps/configuration-phase-0-evidence.md) for current behavior. Earlier audits are evidence, not alternate specifications.

## Product boundary

Capture, Book and Operate describe customer outcomes, not pricing tiers. Build one opinionated product for schools, studios and activity providers. In order: protect existing customers and production; protect quality, security and data integrity; simplify onboarding; reuse working components and services; minimize configuration; keep the experience consistent. Prefer one supported workflow or decline a request over building a hypothetical variant.

### Decision tree

**Approved decision, 19 December 2026 (Option A).** Enrollment is part of the standard foundation. Formal admissions are optional for a business, not a product to buy or switch off. Only the three numbered lines are commercial access decisions. This supersedes the original four-control proposal without changing existing agreements, access, permissions or data.

Children describe included work and where to configure it, not nested entitlements. DB means validated, tenant-scoped records edited through an authorized workflow, not a database console. This tree assigns responsibility; it does not require new tables or pages.

```text
Pontora Ops / business account
  Standard foundation (no commercial switch)
    Enrollment                                Capture / Operate
      Applications, shared programs, approvals, student records
      School: Settings > Forms > Programs, capacity, waitlist, publication,
              approved status choices, review and student records (DB)
      Engineering: schemas, field bindings, workflow templates (YAML/code)
  Commercial access (DB, with plan, exceptions and effective explanation)
    1 Lead Management                         Capture
      Inquiries, pipeline, follow-ups, conversion
      School: lead settings, routing, publication and follow-up timing (DB)
      Engineering: supported form and pipeline definitions (YAML)
    2 Scheduling & Booking                    Book / Operate
      Private lessons, recurring sessions, group classes, workshops,
      parties, camps, tours, reservations, calendar and customer management
      School: team, locations, resources, instructor availability, rooms (DB)
              offerings, schedules, rosters, capacity, attendance (DB)
              prices, deposits, tax, supported change/cancellation rules (DB)
              public intake and offering publication, separate from staff use (DB)
      Engineering: supported modes, terminology, layout defaults (YAML/code)
    3 Inventory                               Operate
      Materials, recipes, stock, allocations and location controls
      School: inventory editors and per-location enforcement (DB)
      Engineering: stock and allocation invariants (code)
  Shared across eligible workflows, never an extra commercial tier
    School: staff permissions within grants, templates, notification choices,
            email brand, filters and supported operational preferences (DB)
    Engineering: shared UI, validation, rare structural defaults (code/YAML)
  Separate privileged decisions, not products
    Ops: provisioning, activation/suspension, trials, subscription and terms (DB)
         provider approval, live collection approval, outbound safety, AI approval
         (audited DB decisions within engineering limits)
    Engineering: credentials, environment boundaries, emergency stops,
                 controlled releases and integration safety (secret store/env/code)
```

**Why these boundaries:** a business can capture prospects without accepting applications, accept applications without a sales pipeline, run schedules without admissions, and sell seats without material stock control. Converting a lead requires Lead Management access and permission to start an application. A visit sourced from a lead needs the relevant scheduling capability to reserve time; offering a tour does not grant access to the pipeline.

Scheduling manages participation independently of formal admissions. Reuse participants, households and the shared program catalog. Link an authorized student record when available; never require a placeholder application or a second directory. These are targets: some roster paths still depend on enrollment access (Phase 3b). Inventory linked to reservations requires compatible locations and stock records. **Non-goal: inventory is not instrument rental.** Materials and stock management do not provide instrument lending, rental billing or returns. No standalone inventory sales promise follows from this tree.

## Inclusion, ownership and precedence

- Include ordinary status tracking and custom statuses, appropriate audit history, CSV exports, reports, analytics, tags, attachments, multiple forms, save/resume, branding, templates, broadcast messaging, scheduling recurrence, attendance and resource management where relevant. Included means eligible within the source workflow, **not** enabled, automatically published, or visible to every user. Reports, exports, audiences and history inherit source, field, location and role restrictions. Operational audit access is not access to platform security logs.
- **Enrollment:** use existing navigation, form configuration and publication controls to determine which new application journeys to offer. No new feature flag or navigation system. Never infer admissions access from scheduling rights, or treat closing public intake as withdrawing staff permissions.
- Ops owns **what** is granted, negotiated terms and privileged approvals. Distinguish account status and billing grace from module access. A trial does not approve live processing, sending, AI or access beyond the agreement. Preserve existing plan defaults, trial windows, grandfathered overrides, negotiated prices, payment arrangements and exceptions until separately approved per migration. No automatic upgrades or downgrades.
- **Scheduling & Booking:** Super Admin enables the module in Ops. School Admin configures supported offerings and operational workflows, including publication and intake. Existing technical grants may be needed for onboarding or compatibility; individual scheduling capabilities are not additional commercial entitlements.
- School Admin owns **how** a granted activity runs. Delegate within role and location boundaries. Keep high-frequency choices in existing Settings sections and domain editors. Availability belongs on the instructor, capacity on the room or session, publication on the offering. Do not put copies on a global page. Use shared Settings for business-wide defaults such as message identity. Hide irrelevant creation controls when disabled, but retain necessary service and history paths. Staff cannot self-grant modules, broaden their scope or approve external processing.
- Engineering owns enforcement, supported workflow shapes, validation, integration boundaries, deployment and rollout. YAML is appropriate for reviewed structural forms, templates, terminology, layouts and infrequent operator settings. Do not migrate every field. For each value identify its authoritative writer, default, scope and explicit fallback. During transition name the legacy reader and prove precedence, including explicit false and empty values. For every temporary compatibility path, document its purpose, affected workflows and verifiable removal condition in the migration package before introduction. Derive presentation from the effective result. Do not reinterpret saved quotes, agreements or prior transactions when defaults change.
- For each action first identify tenant and environment, distinguish new work from servicing, apply account and contracted rights appropriate to the action, check actor/record/location and operational prerequisites, then check any external-effect approval and safety limits. A preference, UI flag, plan, role or deployment switch alone cannot authorize the action. Deny unverifiable new privileged actions. Preserve an explicitly authorized service path or block the transition. This is a decision order, not a mandate for a new policy engine.
- Enforce on direct URLs, POSTs, APIs, embedded forms, signed links, bulk operations, exports, jobs and callbacks as well as navigation. Check authority again at execution, including queued work. A tenant membership is not authority over another membership or a shared login's recovery identity. Scope lookups, caches, recipients, files and provider accounts. Record actor, tenant, decision, time, reason and safe changes. Log only allowed fields; never credentials, tokens, message bodies or unfiltered payloads.

## Lifecycle contract

**Before disabling:** identify outstanding obligations, queued effects, publications and accessible history. Explain impact. Block unsafe transitions until an authorized completion path exists. Recheck on write against concurrent activity. Disabling never deletes records. Preserve configuration and historical commitments separately from permission to initiate new work.

| Decision | New activity | Existing work, visibility and restoration |
|---|---|---|
| Lead Management off | Previously published inquiry forms may still capture; no new publication. Only a count and enablement route for restricted staff. | Keep details restricted across URLs, searches, exports, logs, email, audiences, conversions and alternate screens. Provide a separate authorized, identity-checked data access/export process. Failed billing follows account policy instead. No backlog mailing on restore. |
| New public applications unavailable | Do not offer or accept new public starts for an unavailable form, including embeds. This is an operational rule, not a commercial switch. | Retain authorized access to existing applications, students, files, decisions and history. Preserve legitimate staff work, issued links, drafts, pending payments, callbacks and reconciliation under their existing terms. |
| Public booking paused | Refuse new public starts without closing internal scheduling. | Retain staff schedule and servicing of reservations, existing links, holds, changes, credits and balances under their agreed terms. A hold follows its expiry rules, not a silent cancellation. |
| Scheduling & Booking off | Stop new scheduling and reservations across entry points. | Keep instructors, rooms, rosters, future lessons, tours and financial evidence. Permit narrowly scoped completion and history or block. Reconcile obligations before opening new intake. |
| Inventory off or enforcement paused | Distinguish stopping the stock check from losing module access. | Preserve transactions, allocations and stock history; service prior allocations safely. Reconcile outstanding demand before enforcing again. Do not double deduct. |
| Restore any module | Re-evaluate access and dependencies. | Preserve saved choices without automatically republishing, sending missed messages, initiating payments or replaying actions. Require deliberate reactivation of external effects. |

### External effects

**Money.** Customer collection is not Pontora subscription billing. Separate the underlying activity, configured provider/account, authorization for live transactions and collection preference. Bind displayed totals and charges to the same accepted price, currency, tax and deposit terms. Stopping new collection must preserve authenticated callbacks, idempotent reconciliation, legitimate balance handling, refunds and history. Do not reroute prior orders to a new provider. Test/demo access is never live approval.

**Email.** Separate module rights, school-wide outbound safety, permitted event preferences, audience authorization and deployment safety. A module grant is not consent to send. Apply safety at enqueue and delivery, including scheduled, manual, broadcast and retry paths. Preserve delivery evidence and deduplication. Do not replay suppressed history on restore. Define an explicit, approved handling path for essential obligations; no implicit exception to a stop.

**AI.** Availability of a key, trial or staff role is not approval. Require affirmative processing authority for the subject tenant, purpose and actor, including diagnostics. Minimize input and prevent unrelated tenant data or secrets entering prompts, logs or reports. Deny transmission when attribution or approval is uncertain.

## Reuse and retirement

Compare enrollment-only, booking-only and mixed callers first. Document the shared behavior, validation, persistence and delivery that will be reused and justify deviations. Starting points, not mandates to merge:

| Concern | Inspect before extending |
|---|---|
| Calendar, event cards, recurrence, dates, times and validation | `templates/scheduling/calendar_surface.html`, `static/scheduling/calendar.js`, `scheduling/calendar_presentation.py`, `session_editor_forms.py`, `session_editor.py`, `group_session_editor.py` in scheduling. Keep roster differences explicit. |
| People, resources, programs and capacity | `core/services/programs.py`, `scheduling/team_access.py`, `teacher_availability.py`, `lessons.py` and group editor. Share identity, scoped search and conflict checks where equivalent; admissions and participant assignment remain different decisions. |
| Forms, bookings, prices and payments | `core/views_public.py`, `core/views_school_submissions.py`, `scheduling/checkout.py`, `core/payments/`. Reuse supported form bindings and payment controls; validate price, stock and capacity on the server. Keep subscription billing separate. |
| Communication and UI | `core/services/notifications.py`, `scheduling/notification_preferences.py`, `templates/ui/`, [design system](../design-system.md). Verify preview, test and event delivery together. Respect staff versus public branding boundaries. |

No customer-name, slug or ID branches for product behavior, demo loader as production policy, parallel settings systems, generic builders, speculative flags, unvalidated JSON entitlements, UI-only authorization or merging unrelated business rules. A new option needs a demonstrated operational difference that cannot be standardized or derived.

**Django Admin:** keep available under existing controls until legitimate routine tasks have validated, audited, least-privilege alternatives in Ops or the appropriate school workflow. Do not copy raw record editing, arbitrary deletion or privilege escalation. Keep exceptional migrations and recovery controlled. Verify onboarding and support without Django Admin and prove recovery before requesting specific retirement approval. No removal by implication.

## Owner decisions still needed

1. Approve customer-by-customer access and price mappings, exceptions and the exact main revision before migration. The three commercial controls are settled; legacy keys are not pre-approved for removal.
2. Approve exact suspension, completion-only rights, inquiry export authority, issued-link and essential communication policy. When uncertain, block unsafe transitions rather than invent defaults.
3. Decide supported live trial checkout and pricing policy, AI purposes and privileged approval roles before any expansion. No live activation follows from this document.
4. Confirm the minimum scheduling-only roster/catalog workflow and validated demo scope before promising it. Approve retirement and exceptional recovery procedure separately.

The repository's standing engineering and design instructions are compatible with these constraints. Earlier audits are supporting evidence only; none of their packaging recommendations authorize changing access.
