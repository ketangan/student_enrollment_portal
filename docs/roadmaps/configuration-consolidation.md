# Configuration consolidation | execution record

**Owner-approved [target architecture](../architecture/feature-configuration.md).** Original review: 17 December 2026. This public review copy tracks scope and decisions, not permission to implement or release. The two dated audits are supporting evidence, not competing specifications. Private findings and tenant-specific records are retained outside the public branch.

| Phase | State | Exit evidence |
|---|---|---|
| 0 Baseline | Closed | Architecture accepted, corrections reconciled, both audit sets preserved |
| 1 Safeguards | [1a](#phase-1a-review-record), [1b](#phase-1b-review-record), [1c](#phase-1c-review-record) and [1d](#phase-1d-review-record) merged; [1e](#phase-1e-review-record) local; 1f–1h pending | Synthetic proofs and independent review for each package |
| 2 Ops consolidation | Not authorized | Effective-access comparison, approved customer mappings and guarded provisioning |
| 3 School Admin self-service | Not authorized | One authoritative writer per setting and demonstrated workflow parity |
| 4 Product validation | Not authorized | Complete synthetic journeys across all four profiles and approved sales scope |
| 5 Legacy retirement | Not authorized | Verified disuse, support parity, rollback and explicit retirement approval |

## Release order and cutover check

Use a clean branch from the exact remote main revision. Preserve unrelated work. Record the approval, revision, tested scope, gaps, rollback, independent review and owner disposition per package. Do not bundle migration, activation and retirement. Keep [release approvals](../release-tracker.md) separate. The pending production promotion is independent; never promote moving main. Follow [deployment separation](../demo-production-separation.md).

Use the [cutover plan](../workshop-production-enablement.md#ordered-launch-plan-december-14) before any Phase 1 change affecting payments, imports or notifications in a launch window. Verify release lead, timing, revision, account and location routing, callbacks, recovery, imported records, prior obligations and future-only communication handoff. Require evidence against duplicate sales or messages and a rollback preserving service. Hold affected work if timing or evidence is uncertain. Phase 1 uses planning records and isolated synthetic verification only.

## Phase 0. Baseline and architectural readiness

- **0a** Reconcile revisions, plan resolution, profile grants, workflow policy, four business profiles and existing cleanup. Distinguish configured values from runtime evidence.
- **0b** Trace findings 1-14, enumerate registered administrators, custom actions, commands and legitimate destinations. Map every prior ID to a practical decision group.
- **0c** Record the approved architecture, add the reading rule and prepare this handoff. Verify inventory coverage, links, phase status and document consistency.

The [evidence index](configuration-phase-0-evidence.md) maps both dated reviews to decision groups. The Phase 0 review reconciled the documentation base, release ordering, cutover continuity, role-specific Ops parity and inventory scope. Source inspection and migration-name comparison were not runtime or production proof. Preserve existing workflows until approved replacements are demonstrated.

## Phase 1. Security and operational safeguards

Separate authorization and independent review per package. Confirm isolation, synthetic fixtures, fake provider clients and captured delivery before starting. Reproduce safely first. Verify supported and denied operations for each relevant business profile. Detailed negative cases stay in the private review record.

| Package | Required outcome |
|---|---|
| 1a | Replacement-only credential handling, attributable audit history and safe diagnostics. |
| 1b | Keep legitimate membership management separate from global identity authority. Cover recovery and multiple memberships in both role systems. |
| 1c | Confirm consistent approval, placement and waitlist rules including program-dependent workflows. |
| 1d | Establish the agreed relationship between inquiry capture, visibility and permitted follow-up. |
| 1e | Make the legacy scheduling master read-only after verifying provisioning continuity. Build the guarded replacement in 2d. Preserve outstanding commitments. |
| 1f | Coordinate separate application, booking and subscription tests with the [cutover payment checks](../workshop-production-enablement.md#payment-and-activation-checks). |
| 1g | Verify delivery preferences and safety through retries and restore, without replay. |
| 1h | Confirm permitted AI purposes, authority and isolation with fake clients only. Ship with 1g, not 1f. |

**Owner decision (2026-12-18):** Include 1h in the 1g PR as two separate commits: trial summary defaults and Ops diagnostics scoping. Keep 1f independent. The owner reports no AI use by schools and no provider key in demo or production. This is not approval to enable AI.

**Release gate:** 1h must be complete before `ANTHROPIC_API_KEY` is set in any environment with real data.

**Local 1h verification:** 456 targeted tests plus two Chromium cases passed for the trial default. The combined check passed 294 tests, including overlapping coverage, school and operator permissions, and synthetic desktop and phone journeys. Provider tests use fakes. Independent review, CI and hosted comparison remain pending. [Release record](../release-tracker.md#december-18--ai-safeguards-phase-1h-local-only).

If verification fails, isolate the affected operation and correct forward. Preserve data formats and existing obligations. Do not revert to unsafe processing.

## Phase 1a review record

[PR #33](https://github.com/ketangan/student_enrollment_portal/pull/33) implements write-only replacements in the two school administration editors and scoped diagnostic filtering. Safe changes remain attributable, including per-key boolean override history. Blank credentials preserve saved values. Use existing authorized School Settings removal actions for the application-fee account and SMTP delivery. The view-only staff editor omits raw flags.

Claude's initial R1/R2 requests were corrected. The owner accepted the independent re-review. The original 365 targeted tests used simulated event capture and excluded an unrelated email-branding migration round trip. On reviewed head `84b9286`, **367 passed**: 360 application, six Chromium and the migration test run separately on the isolated migration worker. Two SDK-related deprecation warnings. The new WSGI test verified automatic Django exception collection with synthetic data and memory-only delivery, not hosted ingestion, retention, async paths or every endpoint. The migration test does not verify a live schema or production rollback.

**Merge:** The four Python partitions and the final combined test gate [passed on the unchanged review head](https://github.com/ketangan/student_enrollment_portal/actions/runs/50236267489). With owner authorization, PR #33 was squash-merged to main as `ed87a62` on 18 December 2026 UTC. The merged file tree matches the reviewed head.

**Demo:** All five [post-merge checks](https://github.com/ketangan/student_enrollment_portal/actions/runs/50239571007) passed. Render identified `ed87a62` as the last successfully deployed commit on demo web and maintenance. Health and login returned 200. Signed-out Ops school list, both editors and audit redirected to login. Signed-in Chrome loaded the list and audit heading. Two distinct business profiles each showed both replacement password controls, no preset value attributes and blank-to-retain guidance. No hosted save, credential inspection, error injection, job execution or historical assessment was performed by the reviewer. A deployed worker is not proof of task execution.

**Production:** Not promoted or authorized. Review the pinned candidate, intervening changes, older writers, cutover, backup and recovery checks, combined Ops UI and both service revisions before any separately approved release. If recovery is needed, hold edits and correct forward without restoring unsafe logging.

**Separate security task: credential remediation (open, deferred until further notice).** The [historical assessment](phase-1a-historical-exposure-plan.md) is limited to identifying potential exposure and documenting risk. Hosted checks require separate approval. Do not change existing credentials or historical audit records. Immediately escalate confirmed exposure, evidence of misuse or urgent material risk to the owner for a decision. Neither the assessment nor remediation blocks Phase 1b or later consolidation unless a material security risk requires immediate attention.

## Phase 1b review record

**December 18 correction (supersedes the email policy in the original review below).** [#35](https://github.com/ketangan/student_enrollment_portal/pull/35) merged as `98d0391`; [main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50314905938) passed. A separate follow-up from that revision applies the owner's revised rule:

- [Both Team editors](../../core/services/team_identity.py) preserve authorized names, local roles, locations and removal. Existing login email corrections, including self, require verified support. Team creates accounts, not independently verifiable unaccepted invitations. An unused onboarding link is not proof. No new account framework or migration.
- Support changes invalidate previous sign-in links for the account and applicable legacy unaddressed links. Verify identity independently before correction. Password recovery remains available. Do not treat an address edit as remediation of suspected unauthorized access; escalate separately.
- **Approving review:** Claude, VS Code conversation with tools (18 December), 305 targeted checks on `c23353d`. Earlier no-tools sessions were source-only reads, not approval. [Team](../../scheduling/tests/test_team_identity.py) and [portal](../../core/tests/test_demo_portal_access.py) tests include direct requests, retained role management, support corrections, unaffected accounts and PostgreSQL contention. Earlier local run: 644 passed (one warning; fingerprint `2f050eb4053b`). No full local regression.
- [#37](https://github.com/ketangan/student_enrollment_portal/pull/37) merged as `31c6351` with identical tree to `c23353d`. Five checks passed on [PR](https://github.com/ketangan/student_enrollment_portal/actions/runs/50345256732) and [main](https://github.com/ketangan/student_enrollment_portal/actions/runs/50350115809). Demo web and maintenance confirmed before #36. Hosted synthetic requests passed for support corrections, old links, second user, Team permissions across all three profiles and masked fields/history. Rollback confirmed; no mail. Local typo check: use [verified support](../demo-production-separation.md#login-email-corrections), not membership replacement.
- Compared 20 local Chromium references to the prior 1b captures: 12 identical, eight expected dialog changes inspected across enrollment, scheduling and mixed profiles, including workshop tablet orientations. Hosted visual comparison still pending. Only `31c6351` is proposed for production, subject to separate owner approval. No activation or data cleanup.

**Original review history (through #35):**

- **Entry:** Owner authorized local work after [PR #34](https://github.com/ketangan/student_enrollment_portal/pull/34) passed its checks and merged. Confirmed documentation links, #33 ancestry and an idle test worker. Started clean on `codex/config-phase1b` from remote main `fddad8d`. No hosted verification or release of 1b.
- **Policy:** An owner may correct a login's name or recovery email only with an independent active Team membership at their school and authority over every applicable team. An active instructor also requires instructor setup authority and all-location access. An instructor link alone never confers identity authority. Other schools' affiliations, even paused ones, and protected accounts require Pontora support. Local role, location and removal controls remain separate. Keep a usable owner when changing enrollment membership.
- **Reuse:** Enrollment and scheduling use [one authorization policy](../../core/services/team_identity.py), the existing shared team dialog, email form, local role checks and audit services. No new account store, migration, temporary compatibility path, password-reset mechanism or message trigger.
- **Initial review:** 343 local tests; Claude reported 161 passing checks and approved with follow-ups. Owner accepted subject to P1-P4. P1 replaces blanket instructor exclusion with the shared rule above. [Linking](../../scheduling/lessons.py) and both Team editors serialize changes on the login. P2 is tracked in Phase 2; P3 is in the [release tracker](../release-tracker.md).
- **Correction evidence:** 566 targeted tests passed, zero skips on application/test fingerprint `c9c7350f0fd1`. Includes [both team systems](../../scheduling/tests/test_team_identity.py), [instructor linking](../../scheduling/tests/test_teacher_self_service.py), paused affiliations, concurrent changes, direct requests, captured recovery mail, support and Chromium interactions. No full regression or hosted checks.
- **P4:** Retain the original local captures (14 unchanged comparisons; six new captures without prior baselines). After authorized demo deployment, compare Team list and member dialogs for enrollment, booking and mixed profiles, including protected and eligible instructors, on desktop/phone and workshop tablets. Pending comparisons are not matches. No physical-device claim.
- **Focused P1 re-review:** Claude approved with follow-ups, no blockers in the supplied source. Source review only, not an independent rerun. The full concurrency test also reloads the account and verifies the original email, beyond the excerpt reviewed. Local paused memberships and inactive instructor links require support, as do standalone staff privileges. Authorized users retain personal recovery and Ops assistance.
- **Owner decision after independent review:** Claude reported 306 checks passing on `af86a48`. Only support may change another current owner's recovery email, including ownership in the other team. Existing self-service checks and authorized name corrections remain. This is a current-role check, not protection for former owners. Review owner role transitions separately.
- **Follow-up verification:** 204 targeted tests passed on fingerprint `807bac2d38e1` after correcting a mixed-team fixture that defaulted to owner. Covers both teams, stale dialogs, direct requests, self-service and support. Sixteen existing local Chromium captures were byte-identical; four new co-owner captures reviewed on desktop, phone and both tablet orientations. Hosted comparison pending.
- **Follow-ups:** inactive-school booking behavior, new login associations, name validation and additional concurrency coverage. Preserve the current notification policy pending a decision.
- **Merge:** All five [checks](https://github.com/ketangan/student_enrollment_portal/actions/runs/50310079137) passed on `fadc0d0`. [PR #35](https://github.com/ketangan/student_enrollment_portal/pull/35) merged 18 December as `98d0391` with identical file contents. Post-merge CI and demo verification tracked separately. No production approval for 1a or 1b. If blocked, hold affected identity edits and use authorized support; do not restore unrestricted writes.

## Phase 1c review record

- **Entry:** Owner authorized starting 1c after #35. Clean branch `codex/config-phase1c` from `98d0391`. Local, synthetic checks only; release approval outstanding.
- **Independent review:** Initial review with follow-ups (636 tests), then APPROVED by Claude, VS Code conversation with tools (18 December): 640 tests on `0e57707` with unchanged application code at `d1370a2`, plus a last-seat negative control. Counts overlap. Keep detailed negative cases private pending promotion.
- **Scope:** [New intake](../../core/services/programs.py) shares the [existing approval rule](../../core/services/admissions_workflow.py) across [staff](../../core/views_school_submissions.py), [public and draft submissions](../../core/views_public.py), including converted leads. Resolve active options, recheck automatic placement under lock, update only New records and retain one placement audit. Lead linkage is not an approval. No historical reprocessing or change to payment, visit, conversion or mail triggers.
- **Confirmation:** A saved program decision takes priority over legacy capacity estimates. Keep the existing capacity fallback for unmatched, non-review intake. One-use receipt data is scoped by school. No compatibility reader for unscoped receipts: a redirect spanning a revision change can lose the reference, notice or form-specific redirect, but not the application. No migration or new switches.
- **Verification:** 766 targeted tests passed on application/test fingerprint `69881e135532`, including admission gates, program/session rules, captured mail, payment protections, mixed scheduling, SBMC workflows, duplicate submission and school isolation. Six synthetic Chromium captures (1280 desktop, 390 phone) for staff creation, received and waitlisted matched before/after the receipt isolation edit, not a hosted comparison. Initial visual run lacked a local dependency; repeated successfully with locked dependencies. No full regression, live transactions, physical-device or hosted checks for 1c.
- **Follow-ups:** 770 targeted tests passed on fingerprint `a29a8c0b6b46` (not additive). [Concurrent placement tests](../../core/tests/test_placement_approval.py) assert distinct PostgreSQL backend and transaction IDs, four contenders for one program or session seat and two attempts on one submission, with one placement audit in each case. Both last-seat cases detected overbooking in an earlier isolated negative control. Synthetic [SBMC](../../core/tests/test_sbmc_workflow.py) and [Kid Works](../../core/tests/test_kidworks_playdates.py) public submissions verified the rendered confirmation and no waitlist notice for New applications. No real applications or booking-only changes.
- **PR check:** [#36](https://github.com/ketangan/student_enrollment_portal/pull/36) initially failed the visual inventory contract. The [contract](../../tests/visual/comparison.test.cjs) now requires both anonymous, action-free receipt states on desktop and phone. All 16 local contract tests passed. After #37 demo verification, refreshed `d1370a2` with `31c6351`. Separate focused Claude read-only review approved the combination. 182 local targeted checks passed on `7e26181` (fingerprint `5dc6756bbe66`). An additional synthetic check confirmed pending receipts survive first and same-user sign-in but not an account switch; placement persists. Five [fresh PR checks](https://github.com/ketangan/student_enrollment_portal/actions/runs/50355574092) passed. Merge `17d3634` matches the refreshed tree exactly. Excluded from the security promotion.
- **Demo:** [Main CI](https://github.com/ketangan/student_enrollment_portal/actions/runs/50359389713) passed all five jobs. Confirmed web and maintenance at `17d3634`. Synthetic requests in the deployed Django process passed for staff and public intake (approval stays New, last seat Enrolled, next Waitlisted), one-use school-scoped receipts, SBMC registration without a waitlist notice and Kid Works application without an enrollment promise. Synthetic schools used repository form definitions, not customer records. Verified rollback and no email. Not a hosted browser comparison or production approval.
- **Rollback:** Hold rollout on a mismatch; restore the prior reviewed revision only with affected automatic placement paused or staff intake held for manual review. Never replay decisions, payments or mail as a rollback.

## Phase 1d review record

- **Scope:** Owner authorized implementation on `codex/config-phase1d` from `fc7e367`. Use existing Lead Management access, not a new switch. With access off, [configured inquiry forms](../../core/views_public.py), embeds and existing intake connections can collect. A missing or empty default form definition is not publication. The older generic `/interest/` stays unavailable. Independent application and trial booking workflows remain available under their own policies.
- **Staff:** Show an aggregate count when nonzero and a plan link for owners. Restrict pipeline details, alerts, conversion and lead audiences. Keep existing records and settings; restoring access does not send backlogged notifications. Keep configured family acknowledgements subject to existing delivery preferences. Review promises of follow-up before disabling access. Handle identity-checked exports separately through support; do not grant routine staff access.
- **Review:** Claude approved after corrections and checked the final empty-section rule and [browser coverage](../../core/tests/test_inquiry_access_browser.py) on 18 December. Code review only, not a second test run.
- **Initial local evidence (before CI corrections):** 796 targeted tests passed, plus six distinct SBMC trial browser cases on the same code and 16 visual comparison tooling checks. The initial combined run stopped on missing local accessibility tooling; after installing locked dependencies all affected tests passed without changing the tests or application. [Access and delivery checks](../../core/tests/test_inquiry_access.py) used synthetic records, captured mail and mocked providers. Enrollment Request Demo desktop and phone captures reviewed locally. Equivalent hosted visual comparison pending; see subsequent manual review below.
- **Additional verification:** After the local review, the browser test was extended to use the actual Ops school editor to switch Lead Management off and restore the original overrides. All 14 focused checks passed, including both desktop and phone. No application code changed in this follow-up.
- **CI correction:** The worker reads current settings on a separate connection. Start it only after the inquiry commits; rollback starts no worker. Reproduced the resulting Ops test interference and separated pipeline denial from the email-disabled warning. On the corrected code, 180 targeted checks passed, including both browser sizes, Ops errors and synthetic delivery.
- **Release:** Hold on mismatch, prefer a reviewed forward fix and require owner authorization before reverting. No schema change, backfill, temporary migration path or replay. Recheck notification cutover timing before release.

- **Merge:** Claude approved the CI correction. All five [PR checks](https://github.com/ketangan/student_enrollment_portal/actions/runs/50427201481) passed on `abdb219`. [#39](https://github.com/ketangan/student_enrollment_portal/pull/39) merged as `87ce24a` with the same tree. [Main CI rerun and hosted demo verification](../release-tracker.md#december-18--inquiry-access-phase-1d-demo-verified) passed; original overrides restored. No production approval.

## Phase 1e review record

- **Local only.** [Scheduling profile admin](../../scheduling/admin.py) displays the master setting. No profile transfer, deletion (including bulk), or activation through add/edit. Existing statuses and assignments are unchanged. Fee edits and membership management stay available. Save only changed model fields to avoid a stale save undoing a switch. No migration, new flag, credential changes or hosted scheduling tests.
- **Provisioning gap:** Owner confirmed no planned activation. This affects every installation that adopts it, not just the review school. Operators can create inactive profiles but cannot activate them via legacy admin. Demo seed commands are not a substitute. Reconfirm no onboarding or [workshop cutover](../workshop-production-enablement.md) conflicts before release. Hold if an activation is needed. Replace the temporary freeze in 2d with the guarded Ops writer; do not restore the legacy switch. In particular, current disabled profiles deny old workshop receipt links, so a real transition must protect obligations or refuse the switch. Prefer a forward correction; rolling back code requires approval and would reopen the legacy writer.
- **Verification:** Claude approved the change and the expanded [browser matrix](phase-1-browser-matrix.md). On local `ec2cda7` based on merged `87ce24a`, 642 targeted tests passed (46 Chromium cases included), plus 16 visual tooling tests. [Admin safeguards](../../scheduling/tests/test_admin.py), [workspace, anonymous request and receipt](../../scheduling/tests/test_profile_access_browser.py), [mixed dashboard and trial routes](../../scheduling/tests/test_trial_journey_browser.py). Synthetic profiles only. No full local regression. Emulated desktop, phone, portrait and landscape tablet where applicable. Real devices and hosted visual comparison remain pending. At 1024px the legacy theme clips two auxiliary Save labels; primary Save works. No theme redesign in this scope.

## Phase 2. Super Admin consolidation

**Entry gate:** complete relevant Phase 1 checks and obtain Phase 2 authorization. Before 2a, establish [operational continuity](configuration-phase-0-evidence.md#operational-continuity). Production inspection requires explicit owner authorization for counts only. Use non-sensitive owner attestations for needed facts, not individual records. Hold if evidence is incomplete.

**Dependencies:** approved role policy, terms and snapshot method. Risks: accidental upgrades, dropped exceptions, auto-sending, loss of access.

- **2a** Read-only Ops explanation first: current plan, overrides, account limits, grants, activation, presentation differences and role restrictions. Show why access differs. Compare against actual readers before adding writers (12-14).
- **Identity follow-up (1b P2):** Review [instructor username lookup and linking](../../scheduling/lesson_forms.py) for account-discovery feedback, mistaken links and verification by the account holder. Test indistinguishable responses and authorized linking without changing Team or recovery rights. No workflow redesign in 1b.
- **2b** Replace risky raw entitlement entry with validated choices and impact preview; preserve unknown extension data and explicit false. Separate provider, outbound and AI authority. No new commercial switches beyond the approved tree.
- **2c** Map legacy rights to the four modules incrementally, one approved cohort at a time. Compare before/after including negotiated terms. Leave ambiguous exceptions on the existing path. No synthetic approval from plan defaults.
- **2d** Build the guarded scheduling profile create/enable/disable writer in Ops. Check roles, commitments and stale edits, log safe changes and preserve inactive defaults. Super Admin enables Scheduling & Booking. Reuse the existing protected grant form (`scheduling/features.py`) in Ops for technical onboarding where needed, not additional commercial entitlements. School Admin configures supported offerings and workflows. Reuse dependency/removal checks, provider/calendar handlers and readiness. Keep grants separate from owner publication and intake. Cover initial ownership, trials and support without arbitrary commands.
- **2e · Enrollment on/off.** After 1c, 1e and 2a-2c, introduce the Enrollment module decision with current access preserved by default for existing customers. Preview pending applications, drafts, fees and issued links. Off stops new public, embedded, staff and conversion intake at the server; retain students, history and authorized completion or block the transition if unresolved work cannot be served. Restore saved configuration without publishing, replaying messages, making automatic placements or initiating charges. Test both directions, direct requests, cross-tenant denial, concurrent intake, issued-link handling, payment callbacks and old-reader rollback. No new admissions requirement for scheduling-only work.

**Exit/tests:** all plan and override combinations relevant to existing agreements, expired/deferred trials, account grace, mixed non-boolean extensions, dependency refusal, old writer compatibility, no-effect save, stale edit, access preview versus direct endpoint, duplicate provisioning and redacted history. No rights, amount, publication or message delta without explicit approval. **Rollback:** retain original inputs and readers until verified; use approved inverse mappings without overwriting intervening edits. Ops parity before removal. **Review:** Claude compares actual access and exceptions, not just controls; owner signs each migration.

## Phase 3. School Admin self-service

**Dependencies:** stable access explanation, role and source-of-truth decisions. Protect stored choices and old links; avoid a blanket YAML migration.

- **3a** Resolve catalog binding and approvals first. Keep Forms > Programs canonical. Reconcile legacy readers and show only eligible settings without hiding outstanding reviews.
- **3a migration: enrollment capacity.** Owner direction: use one operational source and one shared calculation for staff badges, placement and family notices. [Staff summaries](../../core/services/capacity.py) still use YAML `capacity.programs` limits. They count bare and namespaced values only when the field is recognized; the standard SBMC profile's top-level `instrument` binding is not recognized by that reader. The review profile also sets `leads.program_field_key`. The legacy family lookup cannot match `program:piano` to the bare key `piano`; for linked DB programs [confirmation](../../core/views_public.py) follows saved placement, so manual intake stays New without a notice. Prefer [DB program/session capacity](../../core/services/programs.py) for DB-backed enrollment, retaining YAML only for YAML-only profiles. Reconcile existing limits before switching readers; compare results side by side and retain a reversible transition. Decide which statuses consume seats and whether a full manual program should offer a waitlist. Compare both profiles at and below capacity **before changing SBMC family behavior; explicit owner approval required**.
- **3b** Keep instructors, resources, recurrence and conflicts in current editors. Demonstrate a real operator blocker before moving a structural workflow choice. Define the scheduling-only participant need (11).
- **3c** Check one pricing or publication decision at a time. Preserve historical fees and tax snapshots. Retain supported booking and inventory policy editors; distinguish stock enforcement from stock history.
- **3d** Unify operational recipients, templates and event preferences where readers disagree. Test explicit empty vs fallback before adopting a new writer (13). Do not treat templates as triggers.
- **3e · Verified self-service email change (backlog only).** Revisit if support requests recur or a customer asks for it. Until separately approved, keep changes support-only. Require current password re-entry, confirmation by expiring link to the new address before applying the change, and notice to the old address with cancellation or a support contact. Expire outstanding links, terminate other sessions, rate-limit attempts and audit the outcome.

**Exit/tests:** authorized owner can complete the approved everyday task without Ops or redeploy, lower roles cannot elevate, public/staff readers agree on intended values, unchanged clients and old links still work. Test enrollment-only, booking-only and mixed workflows, scope, invalid input, concurrent capacity and existing records. **Rollback:** preserve old fields, snapshot provenance and reversible per-setting transition; never replay messages, republish or silently undo customer edits. **Review:** Claude checks reuse and asks whether the option can instead be standardized. Owner approves any altered behavior.

## Phase 4. Product validation and sales demos

Comprehensive end-to-end verification, not the first test of compatibility. Use Enrollment Request Demo as the isolated configuration test bed after confirming its local binding and permission. Snapshot, exercise one change, restore and compare. No customer experiments. Verify each profile through persisted outcomes:

- Preschool: inquiry, approval, waitlist, issued draft and permitted follow-up.
- Music: embedded form, instructor availability, trial, simulated payment, calendar and one receipt.
- Activity studio: recurring group roster, last place, individual edit and attendance without requiring admissions access.
- Workshops: multiple locations, restricted staff, party, materials, deposit, guest links and refunds.

Only after evidence, review and separate authorization, create a stable, independent sales demo. Publish actual limitations; do not simulate unsupported behavior.

## Phase 5. Legacy retirement and commercial cleanup

Verify every temporary path's removal condition, old callers, saved links, background jobs, callbacks and recovery access. Replace demo-specific routing only after proving isolation and equivalent behavior. Confirm existing staff deep links and legitimate workflows have permission-correct alternatives before retiring routine Django Admin functionality. Retire each proven unused path individually with an approved recovery route. No history deletion.

## Incremental regression and compatibility

For **every package in Phases 1-3**, identify affected business profiles before editing, run the relevant cross-module regressions in that package and record results, gaps and why any profile is unaffected. Use isolated synthetic equivalents of the Phase 4 profiles. Shared access or identity changes require all affected combinations, not just the requesting tenant. Phase 4 repeats and integrates these checks end to end.

| Phase | Minimum relevant checks alongside each change |
|---|---|
| 1 | For 1a, exercise synthetic school edits and safe audit history across enrollment-only, scheduling-only and mixed use. For other packages cover preschool approvals, music trial handoff, activity-studio rosters or multi-location workshop commitments as affected. Include negative roles, tenant separation and fake external effects. |
| 2 | Compare before/after effective rights, existing exceptions, onboarding and disable/restore for affected profiles. Check Enrollment independence from scheduling and internal servicing during public intake pause. |
| 3 | Exercise the actual settings writer and downstream staff, public and job readers for each affected profile. Check unchanged defaults and shared component callers, including booking without enrollment. |

**Temporary path rule:** before introducing any migration fallback, adapter, dual reader/writer or other temporary compatibility path, record in the package its **purpose**, **affected workflows** and **testable removal condition**. Cover old and new behavior and rollback. Do not accept an undocumented path or remove it without evidence the condition is satisfied.

## Verification protocol for future changes

These are **planned**, not executed tests. Extend current suites; names identify starting points, not assertions of coverage. C = `core/tests/`, S = `scheduling/tests/`.

| Boundary | Existing test anchors |
|---|---|
| Privilege, identity and isolation | C/test_admin_scoping.py, C/test_deployment_isolation.py, C/test_ops_audit_browser.py, S/test_team_email.py, S/test_access.py, tests/e2e/school_admin_isolation.spec.ts |
| Access, onboarding, trials and pricing | C/services/test_feature_flags.py, C/test_provision_configured_school.py, C/test_customer_trial_activation.py, C/test_school_pricing.py, C/test_billing.py, tests/e2e/feature_flags.spec.ts |
| Leads, approval and forms | C/test_lead_admin.py, C/test_lead_reports.py, C/test_programs.py, C/test_export_csv.py, C/test_school_admin_forms_browser.py, tests/e2e/student_apply.spec.ts |
| Calendar, recurrence and rosters | S/test_shared_calendar.py, S/test_session_editor.py, S/test_recurring_session_editor.py, S/test_group_session_editor.py, S/test_reservations.py, S/test_inventory_control.py |
| Checkout and servicing | C/test_application_payment_protections.py, S/test_open_trial_booking.py, S/test_trial_checkout.py, S/test_trial_journey_browser.py, S/test_booking_refunds.py, S/test_wix_review_import.py |
| Messages, AI and support | C/test_notification_recipients.py, C/test_ops_errors.py, S/test_notification_preferences.py, S/test_financial_notifications.py, S/test_notification_journeys.py. Add missing redaction and no-transmission assertions with fakes. |
| Ops parity and UI | C/test_no_django_admin_exposure.py, C/test_ops_phase1.py, C/test_ops_phase2.py, S/test_payment_account_admin.py, C/test_design_system.py, tests/visual/inventory.json |

1. Confirm base, approvals, revision, existing work and test isolation. No overlapping database runs. Stop if environment, credentials, listeners or worker isolation are uncertain. Use synthetic records, captured mail, local fake providers and stub AI only.
2. For each setting record explicit false, missing/default and allowed override. Capture pre-state of permissions, counts, obligations, notifications, agreed prices and scoped history. Exercise owner, restricted staff, second tenant, logged-out, embedded and token access. Check reads, writes, jobs and restoration independently.
3. Compare visible access with direct endpoints, exports and actual outcome. Repeat across relevant client-shaped fixtures including legacy catalog and negotiated terms. Test retries, concurrent writes and unchanged unrelated tenants. Require zero unintended external effects.
4. For later UI changes maintain the existing visual inventory and design checks. Desktop and phone across affected profiles; workshop tablet portrait and landscape too. Check keyboard, touch, dialogs, shared callers and end-to-end state. Distinguish emulation, unavailable devices and unverified screens. No auto-approved baselines.
5. Record targeted results and gaps. Full regression only on explicit request following AGENTS.md; no old result represents a changed tree. Release, migration and live activation each require their own permission.

## Decisions and independent handoff

See the [remaining owner decisions](../architecture/feature-configuration.md#owner-decisions-still-needed) before migration, sales or retirement. Revisit the three blank-preserving credential controls together in Phase 3, not during the review of 1a.

The approved direction does not authorize later work, production access, activation, retirement or deployment.
