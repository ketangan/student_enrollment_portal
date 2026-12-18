# Phase 0 evidence | 17 December 2026

Sanitized review copy of two independent source reviews. These are dated observations, not current permissions or release authority. See the [approved architecture](../architecture/feature-configuration.md) and [execution record](configuration-consolidation.md). Historical recommendations yield to those decisions.

**Scope of publication.** The unmodified source reviews are retained separately by the owner. This edition preserves inventory IDs, decision groups, review topics and coverage, not private deployment notes, paths to unresolved issues, tenant snapshots or individual settings. Neither review was a production inspection. No claim about actual users, live access or past disclosure follows from a code path.

## Configuration map

The [first inventory](../configuration-audit-20261217/inventory.csv) preserves all 366 entries in original order, projecting only ID, module, feature, scope and original proposed owner. Its ownership column is historical, not a second authorization model. The 42 groups below cross-reference the same IDs. L = Lead Management; E = Enrollment; B = Scheduling & Booking; I = Inventory. Ops and shared decisions are not additional modules.

| Evidence | Parent / decision |
|---|---|
| A01-A02, A13, X01 | Ops / account state |
| A03-A04, A12 | Ops / commercial defaults |
| A05-A07, A20-A22, X27 | Ops / provisioning and trials |
| A08-A11, X15-X16 | Ops / subscription and terms |
| A14-A15, A23-A24, B02-B03 | Shared / identity and roles |
| A16-A17, F10, E06 | Shared / public identity |
| A18-A19, F03, X09-X11, X19-X20, X23-X24 | Ops / tracking, audit, incidents and support |
| F01-F02, F04, F12, E08-E10, E30-E31 | Shared / statuses, exports and reporting |
| F07, L01-L03 | L / lead access |
| L04-L11, L18-L24 | L / inquiry variants, routing and fee copy |
| F13, L12-L17 | L / pipeline, visits and conversion |
| E01-E05, E07, E39, E42, F06, F08, F11 | E / intake and forms |
| E11-E12, E22-E24 | E / decisions, documents, follow-up |
| E13-E21, E32-E37, X21 | E + B / catalog and placement |
| F09, F14, E26-E29 | E / drafts and family service |
| F18, E25 | E / student tags |
| B01, B16-B23 | B / workspace and grants |
| B10-B15, B24-B31 | B / calendar and navigation |
| B32-B39, S11-S13, S18-S19 | B / workflow modes |
| B04-B09, S02-S10, S25-S27 | B / places, services and instructors |
| S01, S14-S15, S20 | B / lessons and recurrence |
| S16-S17, S21-S24, S28-S32 | B / roster, households and credits |
| T01-T08 | B / trial channel and price |
| T09-T19 | B / legacy and family offers |
| W01-W16, X02 | B / workshops and requests |
| R01-R11, R38 | B / reservations and completion |
| R12-R20, R26-R37 | B / parties, guests and packages |
| R21-R25 | B / camps |
| V01-V09 | B / visits and hosts |
| V10-V17 | E + B / staged admission |
| I01-I08, I10-I11 | I / materials and stock |
| I09 | I / stock enforcement |
| P01-P05, E40-E41 | E / application fee |
| P06-P14, X26 | B / payment routing, terminal and tax |
| P15-P22 | B / balances, refunds, settlement |
| F05, M01-M02, N16-N18 | Shared / outbound activation |
| F17, M03-M06, N13, N15, N21 | Shared / brand, templates and guides |
| M07-M13 | E + L / notifications and recipients |
| F16, M14-M16 | Shared / direct and broadcast |
| N01-N12, N14, N19-N20 | B / notifications and reminders |
| F15, E38, X25 | Shared / AI |
| X03-X08, X12-X14, X17-X18, X22 | Ops / demos, imports, integration readiness, review and retirement |

## Second review

The [second audit](../feature-controls-audit-20261217.md) examined 21 areas of operation. C numbers below refer to that review. Its original presentation grouped controls differently; it did not define the final commercial boundaries.

## Priority findings

Index of the original 14 review groups. Ranges within a letter use the same prefix. These are topics for checks, not incident counts.

| Reference and supporting IDs | Review topic |
|---|---|
| 1 · X19-20 | Attributable changes |
| 2 · A14-15, A23-24 | Account and team roles |
| 3 · E12, E33, E36 | Placement policy |
| 4 · C2, F07, L01-03, M15 | Capture and service |
| 5 · C1, C7, B01, S01, R01 | Schedule lifecycle |
| 6 · T01-09, T12-13 | Channel eligibility |
| 7 · L19, T04, E40-41 | Price continuity |
| 8 · P01-22, R38, X05-06 | Collection and reconciliation |
| 9 · C6, F05, M01-16, N01-20 | Message preferences |
| 10 · F15, E38, X25 | Approved processing |
| 11 · B21, S13-17 | Participant workflows |
| 12 · C4-5, A03-04, A12, X03-04 | Plan mapping |
| 13 · C8, E13-14, M07-12, N21 | Consistent defaults |
| 14 · C3, C9, F01-03, F12 | Retirement evidence |

## Operational continuity

Prior to any migration confirm environment and account classification, plan, trial dates and actual scheduling experience selection. Do not infer live behavior from a demo or a plan name. Use separately authorized counts or non-sensitive owner attestations; never publish individual values. Verify availability, existing commitments, pricing, outbound choices and a safe rollback before changing access. Reserve the production baseline for Phase 2 entry.

## Ops parity

| Actor | Responsibility to verify before retirement |
|---|---|
| Superuser | Provisioning, access decisions, support, exceptional recovery and audit visibility. Prove supported paths first. |
| School administrator and staff | Permitted everyday actions within tenant, role and location scope, including existing bookmarks and history. |
| Engineering | Release isolation, recovery and removal of temporary paths only after proof of disuse. |
