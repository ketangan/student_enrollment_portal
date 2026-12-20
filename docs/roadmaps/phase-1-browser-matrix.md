# Phase 1a–1e | Partial verification matrix

Read with the [execution record](configuration-consolidation.md). These are synthetic checks, not instructions to change customer accounts. Keep each package and its tests together: 1d ships separately from 1e. The scenario list is not a release sign-off.

**77 scenarios: 10 for 1a, 17 for 1b, 15 for 1c, 25 for 1d and 10 for 1e.**

**Evidence.** Browser = local automated journey; never a claim of hosted coverage. Service = related non-browser test; the browser work table names the follow-up or explains why it belongs below the UI. Proposed = no pass claimed. Partial = not every exit criterion is asserted or verified. Matrix IDs describe one acceptance case per row; parameterized tests can cover multiple rows. D = desktop, P = phone, T = tablet portrait and landscape. Viewports are targets, not evidence. Use the CI browser partition (`pytest.mark.browser`, `PONTORA_BROWSER_QA=1`), scoped fixtures, the shared network guard, and no real credentials, payment or mail.

**Exit criteria per row.** Verify the user-visible outcome and persisted state, including no writes after refusal. Assert exact in-memory delivery counts and recipients (zero unless stated), no stray provider calls and no other tenant changes. Exercise keyboard or touch, check console and page errors and use `assert_fits` at each meaningful state. Review changed captures; don't mask or approve differences automatically. Browser tests alone do not replace PostgreSQL contention, audit, diagnostic and policy tests. Existing tests do not uniformly assert every exit criterion. Stop and report a newly exposed product failure; never make a test green by weakening a check.

| ID | State | Actor | Synthetic profile | Sizes | Required outcome | Test or proposed name | Evidence |
|---|---|---|---|---|---|---|---|
| A1 | Configured | Ops | Enrollment | D P | Replacement inputs start blank; replacements persist, values never echoed | test_replacement_controls_in_browser | Partial |
| A2 | Blank save | Ops | Mixed | D P | Unrelated edit preserves both secrets and has no replacement audit | test_blank_edit_preserves_credentials_and_does_not_log_false_change | Service |
| A3 | Invalid save | Ops | Enrollment | D P | Show field error, no save or value in response | test_ops_render_and_failed_validation_never_echo_credentials | Service |
| A4 | Stale editor | Operator | Workshop | D P T | A blank save cannot undo a newer replacement | test_legacy_blank_edit_preserves_intervening_replacement | Service |
| A5 | Off / denied | School staff | Enrollment | D P | No Ops access; no credential or raw overrides in legacy view | test_staff_cannot_access_ops_or_read_credentials_via_admin | Service |
| A6 | Change and restore | Ops | Mixed | D P | Only safe boolean old/new history; opaque configuration stays private | test_school_audit_preserves_boolean_history_and_non_secret_fields | Service |
| A7 | Removal | Authorized owner | Enrollment | D P | Explicit removal clears only the selected integration; no test delivery | test_owner_removes_one_integration | Proposed |
| B1 | Shared | Scheduling owner | Workshop | D P T | Support guidance, no identity editor, permitted role change persists | test_shared_login_team_dialog | Partial |
| B2 | Local | Owner | Mixed | D P T | A permitted local instructor name edit works, recovery email unchanged | test_local_instructor_with_independent_team_membership | Service |
| B3 | Role changed | Owner | Enrollment | D P | Demoting another owner cannot transfer recovery access | test_role_change_preserves_login | Service |
| B4 | Inactive elsewhere | Owner | Mixed | D P T | A paused external affiliation still protects the login | test_local_instructor_with_paused_team_elsewhere | Service |
| B5 | Restricted | Location owner | Workshop | D P T | No global edit with partial authority; allowed local work remains | test_instructor_requires_full_management_authority | Service |
| B6 | Unused login | Owner | Enrollment | D P | Unused invite still requires support, no replacement or resend | test_unused_link_requires_verified_support_correction | Service |
| B7 | Stale dialog | Owner | Mixed | D P T | A new affiliation is honored on save; no unauthorized identity update | test_access_rechecked_after_opening_dialog | Service |
| B8 | Corrected | Verified support | Enrollment | D P | Prior access link stops working, other accounts unaffected | test_support_email_change_expires_previous_access | Service |
| B9 | Last owner | Owner | Enrollment | D P | Removing sole active owner fails, ownership survives | test_inactive_login_cannot_replace_last_owner | Service |
| C1 | Approval on | Family | Preschool | D P | Submission remains New; receipt makes no placement promise | test_placement | Service |
| C2 | Approval on | Editor | Preschool | D P | Staff intake remains New, no automatic seat | test_placement | Service |
| C3 | Approval on | Editor | Mixed | D P | Converted inquiry still needs approval | test_placement | Service |
| C4 | Approval off, seat available | Family | Auto-placement | D P | One enrollment, one seat, one placement audit | test_placement | Service |
| C5 | Full, waitlist on | Family | Auto-placement | D P | Waitlisted, not enrolled, correct receipt | test_placement | Service |
| C6 | Full, waitlist off | Family | Auto-placement | D P | New, no enrollment or waitlist promise | test_placement | Service |
| C7 | Manual placement | Family | Music | D P | DB program linked; New; no family waitlist notice | test_manual_placement_at_yaml_capacity_has_no_family_waitlist_notice | Service |
| C8 | Stale selection | Staff | Mixed | D P | Retired program/session never receives automatic placement | test_staff_cannot_auto_place_into_inactive_options | Service |
| C9 | Restore approval | Family | Preschool | D P | Next application remains New; earlier placements unchanged | test_approval_restore_journey | Proposed |
| D1 | On | School owner | Enrollment Request | D P | Lead list accessible before override | test_restricted_inquiries | Partial, #39 |
| D2 | Off | Ops | Enrollment Request | D P | Override saved through Ops; other overrides preserved | test_restricted_inquiries | Partial, #39 |
| D3 | Off | Family | Enrollment Request | D P | Embed receives one request; configured confirmation shown | test_restricted_inquiries | Partial, #39 |
| D4 | Off | School owner | Enrollment Request | D P | Dashboard shows count and plan link; detail denied | test_restricted_inquiries | Partial, #39 |
| D5 | Off | Editor | Enrollment Request | D P | Broadcast excludes inquiry data; submission audience works | test_restricted_inquiries (owner), test_broadcast_history_and_cached_preview | Partial, #39 |
| D6 | Stale audience | Editor | Mixed | D P | Preview prepared before disablement cannot send to leads | test_broadcast_history_and_cached_preview | Service, #39 |
| D7 | Off | Family | Music | D P | Trial reservation and simulated checkout still reach calendar; verify configured booking mail | test_staff_open_session_to_customer_payment_calendar_and_email | Partial: off on phone, #39 |
| D8 | Off | Family | Enrollment | D P | Ordinary application persists without lead conversion | test_apply_view_conversion_requires_pipeline_and_conversion | Service, #39 |
| D9 | Restore | Ops and owner | Enrollment Request | D P | Original overrides restored; single inquiry accessible, no replay | test_restricted_inquiries, test_published_embed_and_restoration | Partial + service, #39 |
| D10 | Changed before delivery | Family | Enrollment | D P | Only opted-in family receipt; staff alert only if enabled at both decisions | test_delivery_rechecks_access | Service, #39 |
| D11 | Off | Viewer | Enrollment | D P | No plan management, detail or staff email; existing intake connection preserved | test_restricted_staff_and_existing_webhook | Service, #39 |
| E1 | On | Operator | Workshop | D P T | Enabled status is visible but immutable; fee edit works | test_operator_sees_status_not_switch | Partial, 1e |
| E2 | Off | Operator | Workshop | D P T | No transfer, activation or deletion; unrelated fee edit remains possible | test_operator_sees_status_not_switch | Partial, 1e |
| E3 | New | Operator | New school | D P | Profile starts off; forged enable ignored | test_new_profiles_start_disabled_and_cannot_be_deleted; test_new_profile_starts_off | Browser + service, 1e |
| E4 | Stale editor | Operator | Workshop | D P T | Saving after a state change never restores the previous switch | test_stale_admin_save_never_rewrites_access; test_stale_profile_form | Browser + service, 1e |
| E5 | On | Public customer | Workshop | D P T | Submit one request, verify receipt and stored reference | test_scheduling_round_trip | Partial, 1e |
| E6 | Stale request | Public customer | Workshop | D P T | A previously opened form is rejected after disablement; no duplicate | test_scheduling_round_trip | Partial, 1e |
| E7 | Off | Scheduler and customer | Workshop | D P T | Staff workspace, intake and old receipt unavailable today; preserve records | test_scheduling_round_trip, test_other_profile_keeps_access | Partial, 1e |
| E8 | Restore | Scheduler and customer | Workshop | D P T | Same workspace, session and receipt reopen, original request unchanged | test_scheduling_round_trip, test_other_profile_keeps_access | Partial, 1e |
| E9 | Off | Dual-role owner | Music | D P | Enrollment remains usable; staff scheduling and trial intake unavailable | test_mixed_profile_scheduling_access | Partial, 1e |
| E10 | Off | Other tenant | Two studios | D P T | Disabling one workspace leaves the other usable and unchanged | test_other_profile_keeps_access | Partial, 1e |

**Boundaries.** 1a and 1b are always-on safeguards; never invent commercial switches to test them. For 1c vary existing approval and capacity configuration. Enrollment is included, not switched. For 1d exercise the real Ops form. For 1e the old editor must not be a writer: only synthetic fixtures change state. Move the transition driver to the guarded Ops form when 2d lands. The inaccessible receipt in E7 documents why a real switch must remain blocked with unresolved obligations. No hosted scheduling toggle is part of this matrix.

**Local 1e run.** E1–E10 ran in synthetic Chromium, including anonymous receipt recovery, cross-school isolation and a dual-role dashboard. No external delivery. The network guard intentionally blocks optional remote font CSS. Tablet and phone sizes are emulations, not physical devices. Operator captures are local only. E9 checks the enrollment dashboard, not an application submission. The shared browser fixture catches uncaught page errors; the quiet fixture also checks console errors and the outbox. No physical device or hosted result is implied.

**Run record.** Local `ec2cda7` on merged `87ce24a`: 642 targeted checks including 46 Chromium cases (2 credential, 4 Team, 2 inquiry, 24 scheduling profile and 14 mixed/trial cases). These are parameterized checks, not 642 matrix rows. [Hosted evidence](../release-tracker.md#december-18--inquiry-access-phase-1d-demo-verified) covers the desktop inquiry switch, embed-mode receipt, dashboard, audience picker and restoration, not all actors or devices. Remaining targets below are not acceptance sign-off.

## Browser work by acceptance ID

The table maps the remaining browser work and existing E-series tests. A target name alone is not evidence of a pass. Reuse fixtures and parameterize the existing tests instead of duplicating setup. The ledger above records the lower-level evidence even where no browser test exists. Use synthetic credentials, provider doubles and captured mail. For hidden data also inspect the response and any downloads, not just navigation. Recheck restore and tenant isolation for every access change.

| Cases | Browser target or reason to stay below the UI |
|---|---|
| A1–A3 | Extend test_replacement_controls_in_browser for unrelated save and invalid retries, checking stored settings and safe history |
| A4 | test_stale_replacement_form: two tabs with interleaved saves |
| A5 | test_staff_school_settings_boundaries: direct Ops and legacy URLs |
| A6 | test_safe_operator_history: render safe history after change and restore; diagnostic payload internals remain transport tests |
| A7 | test_owner_removes_one_integration |
| B1–B2, B4–B6 | Extend test_shared_login_team_dialog for local, restricted, unused and inactive links, both Team and Booking Access |
| B3, B7, B9 | test_team_authority_transitions: demotion, open form after affiliation change, last owner |
| B8 | test_support_correction_journey: see B14–B16 |
| C1–C7 | test_placement_receipts for public intake; test_staff_placement for staff entry and conversion, at program and session level |
| C8–C9 | test_approval_restore_journey: stale option, toggle approval, submit again |
| D1–D5, D9 | Extend test_restricted_inquiries; include editor and viewer where permitted, exact recipient and persistence assertions |
| D6 | test_stale_broadcast_draft: prepare, switch, submit |
| D7 | Extend test_staff_open_session_to_customer_payment_calendar_and_email across both access states on desktop and phone. This is a music lesson flow, not the workshop journey. Test workshop tablets separately in E5–E10. |
| D8 | test_apply_without_pipeline: no conversion or linkage |
| D10 | Keep actual change between enqueue and delivery at worker level: a browser cannot control queue ordering. D15 covers opt-out at capture. |
| D11 | test_count_only_viewer; keep existing inbound webhook delivery at HTTP level as there is no browser caller |
| E1–E2 | test_operator_sees_status_not_switch; touch save and persisted status check |
| E3 | test_new_profile_starts_off for creation; keep forged values and bulk deletion as direct server assertions |
| E4 | test_stale_profile_form: hold a form open as a fixture changes the status, then save a fee |
| E5–E8 | test_scheduling_round_trip for anonymous access and test_other_profile_keeps_access for staff |
| E9–E10 | test_mixed_profile_scheduling_access and test_other_profile_keeps_access |

## Additional acceptance cases

Target sizes: D P on enrollment and music, D P T on workshop and shared scheduling controls. Test staff permission combinations using their actual roles in each product, not a made-up common role.

| ID | Setup and action | Expected result | Proposed browser target or lower-level proof |
|---|---|---|---|
| A8 | Non-Ops read-only staff open operator and legacy school views | Ops refused; no credential input, raw override or secret echoed | test_staff_school_settings_boundaries |
| A9 | Authorized school user tests SMTP with blank replacement | Saved credential reaches only the in-memory test double once; never print it | test_saved_mail_test |
| A10 | Fail a synthetic credential save | No sensitive fields in body, frames or message | Transport tests only: browser cannot inspect captured diagnostic events |
| B10 | Enrollment Team editor and viewer open list, change and removal routes | No owner privileges; global user unchanged | test_team_roles |
| B11 | Booking Access scheduler and viewer repeat B10 | Only authorized workspace actions; no identity edit | test_team_roles |
| B12 | Owners in both products target self, co-owner, privileged and cross-school logins | No recovery field for established identities; support guidance; check permitted name edits separately | test_team_targets |
| B13 | Staff navigate to legacy user list, add, change and direct save | Global account management blocked, no new account | test_user_admin_boundaries |
| B14 | Support corrects email after reset and sign-in links issued | Both old links fail; membership unchanged | test_support_correction_journey |
| B15 | Corrected address requests fresh reset | One captured reset to corrected recipient, new link works | test_support_correction_journey |
| B16 | Keep a second authenticated browser context open | Email correction alone does not terminate it; separate Ops password reset ends it on next request | test_support_correction_journey |
| B17 | Simultaneous owner demotions | One active owner remains | test_concurrent_owner_demotions_preserve_one_owner: independent database connections, not browser timing |
| C10 | Public form with preschool and music configs at capacity | Check actual receipt wording for New vs Waitlisted; no false placement or waitlist promise | test_placement_receipts |
| C11 | School A submit, B receipt in same context, revisit A and refresh/back | No cross-school state or duplicate placement; one-time message not reissued by server | test_scoped_receipt |
| C12 | Repeat same submission and resume a saved draft | Draft alone takes no seat; completed intake places at most once per submission | test_draft_placement |
| C13 | Complete paid application, replay fake webhook | One completed application; respect approval, no duplicate seat, receipt or audit | test_paid_placement with sandbox doubles |
| C14 | Two families submit sequentially for last seat, waitlist on | First enrolled; second waitlisted with correct confirmation | test_last_seat_receipt |
| C15 | Simultaneous last seat or same-submission retry | One automatic placement audit per winner; no oversell | test_concurrent_last_seat: use PostgreSQL barrier, not browser timing |
| D12 | Submit named form with pipeline off | One scoped inquiry, correct variant and confirmation | test_variant_intake |
| D13 | Absent and empty default lead configuration, pipeline off | Direct/embedded fallback unavailable (404) | test_variant_intake |
| D14 | Legacy interest route on/off/restored, eligible configuration | 200/404/200; no implicit fallback activation | test_interest_access |
| D15 | Repeated address and double submit with email off | Verify configured deduplication, no duplicate for an idempotent retry; distinct children may share email, no delivery | test_repeat_intake |
| D16 | Editor and viewer request list, detail, CSV and create, both access states | Pipeline off denies all; on honors role; no data leak | test_pipeline_role_routes |
| D17 | Editor and viewer attempt each single and bulk action from a stale open screen | Refuse without changing data or sending. Cover status, inline edit, enrollment, contact, tour, message, resend and follow-up actions | test_stale_pipeline; parameterize HTTP route set from test_pipeline_endpoints |
| D18 | Operator enters school workspace with pipeline off; owner requests other school's ID when enabled | Refusal in school context even for superuser; foreign ID 404 | test_pipeline_scope |
| D19 | Submission with existing linked lead, open detail and download CSV off/on | Hide link and blank linked ID while off, restore original link after enablement | test_submission_link_visibility |
| D20 | Mixed school, linked visit and admissions case while off | Visit still accessible without lead link, lead-dependent case unavailable | test_visit_access |
| D21 | Open message detail with private inquiry references while off | No restricted link or contact disclosure through that reference | test_message_links |
| D22 | Owner connects new lead collection with pipeline off; repeat using previously saved connection | Block new connection. Check existing webhook intake separately from visit capture; existing published tour still captures one lead per signed booking; webhook remains scoped | test_connection_access plus test_restricted_staff_and_existing_webhook |
| D23 | Ops opens scoped inquiry index while school pipeline off | Authorized operator can review; school UI stays restricted | test_operator_intake |
| D24 | Capture with access off; run maintenance off and after restore | No delayed staff notifications or historical replay | test_no_inquiry_replay: invoke scheduled commands and inspect outbox; no browser caller |
| D25 | Rollback then commit synthetic inquiries | No worker before commit or on rollback; one worker on success | test_rolled_back_inquiry_never_starts_delivery and test_published_embed_and_restoration: transaction boundaries are not visible in Chromium |
