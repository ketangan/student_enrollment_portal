# December 17 release review: preparation only

No production deploy, schema or configuration change. Do not release a moving main.

| Service | Verified live revision | Deployment | Auto |
| --- | --- | --- | --- |
| Demo web | c63df5d | dep-dchpu9p42hec73f22gd0 | on |
| Demo maintenance | c63df5d | dep-dchpua142hec73f22h9g | on |
| Production web | 115960a | dep-dcf4l4a9lscs73foij80 | off |
| Production maintenance | 115960a | dep-dcf4j9vinr9s738b6cgg | off |

Initial demo baseline `c63df5d42f5b38041c49bb8070d187266a3e54e3`, [CI 5/5](https://github.com/ketangan/student_enrollment_portal/actions/runs/50001014895).
Both /healthz/ endpoints returned 200/ok. Demo web and maintenance: no error-level
Render logs returned for 08:39-17:15 UTC December 17. This does not prove every job ran.

## Rollback compatibility update

Promote only the exact merge of the rollback defaults PR after its own CI,
demo deployment, clean detached regression, refreshed SBMC fingerprints,
completed production export and explicit owner approval. The initial demo
baseline and walkthrough below predate the defaults fix. Record the final
SHA, checks and backup in the release record without changing the tested SHA.

## Scope and evidence

- 15 first-parent changes since production. Includes dead CSS, inventory enforcement,
  imported-order protections, roomless parties, corrections, Square readiness/diagnostics,
  audit attribution, volume and error reporting, staff UI #23-25 and #27-31, and test
  stability changes. Not just CSS. No change to SBMC YAML, email template data, or
  enrollment Stripe checkout. Shared admin assets, notification error reporting and
  audit behavior change. Square diagnostics default on in production unless overridden;
  leave payment activation settings unchanged. No imports, seeds or onboarding.
- Live demo Chrome: Pasadena workshop through review ($65 + $7.15 tax), edit retained
  participant choices. No payment initiated or booking confirmed on hosted demo.
  Checked dashboard/calendar, new session defaults, prep, setup, location form, inventory,
  communication, branding, Square sandbox, imported Wix status, native paid reservation,
  statement and receipt. Four receipt columns aligned at 1470, 390, 768 and 1024px.
  SBMC review: submissions, leads, two confirmation previews, branding, delivery and
  calendar. Review school intentionally has scheduling; production does not.
- 227 passed (one warning), isolated test DB, checkout `8739561` identical Git tree
  to candidate (`b551a2e97f13096bf0c7c46c231c11b7d4ac99d1`). SBMC workflow/review,
  Ops errors, workshop checkout through persisted confirmation, interruption/retry,
  stock, party lifecycle and payment handoff, imported record guards. Simulated providers.
  No physical iPad, Android or print proof; no real send, payment or production capture.

## Production baseline

Read-only Render job `job-dci1gf59fdbs73ce7kn0`, 17:14 UTC. Live SBMC: 61 submissions,
39 drafts, 33 leads, five programs, ten saved templates plus Add template. Branding on,
no application-fee secret configured. Active staff dashboard, submissions, leads,
settings, registration and trial confirmation previews, branding and delivery accessible.
Registration describes external Studio collection. No Schedule nav. Across production:
zero scheduling profiles, locations, reservations and payment orders; 1,381 audit rows.

SHA-256 of UTF-8 string_agg((to_jsonb(t)-'audit_routine_checks')::text, '' order by t.id)
for the SBMC school row and related tables. Re-read immediately before/after promotion;
investigate differences, accounting for legitimate customer edits. Do not overwrite data.

- School: `98b658bec694f45b020b43f0c47baa6aa5cdda66acef431479b00b8bc499dec0`
- SchoolEmailTemplate: `487fc59e78b8dd5a5e3f67a3b00302c5b624558553969664d7d7049246b7e438`
- SchoolProgram: `c43467b4b2e453afbdb74c503dd41d72c877d571999e49c74fcef1d89e4c92c1`

## Release and rollback gates

1. Require owner approval and recheck both pins, automatic deploy off, database scope,
   active jobs and SBMC baseline. PITR reported AVAILABLE from Dec 14 15:54:51 UTC;
   newest listed export Dec 13 07:31 UTC is not a release backup. Obtain a fresh
   completed production export and verify the restore window before deploying.
   [Earlier restore rehearsal](production-rollback-20261211.md) is not a current backup.
2. Web startup migrates. Core 0087 -> 0088 adds database defaults and backfills audit
   attribution; monitor locks and audit writes. 0089 adds the error index. Payments
   0017 -> 0018 adds guarded import identity and uniqueness; 0019 adds nullable notice
   cutover. Scheduling 0079 -> 0080 adds stock enforcement (true); 0081 depends on
   payments 0019 and relaxes the party room constraint. No scheduling activation.
3. Payments 0020 and scheduling 0082 set database defaults only: empty
   import_source and import_reference, and enforce_inventory=true. Both
   historical 115960a writer models must insert against the upgraded schema;
   the rollback test also inserts two distinct ordinary orders in one school.
   With both migrations applied, code rollback no longer requires disabling
   booking writes. SBMC scheduling stays off because it is not activated.
   No import or activation is part of this promotion. Never reverse the
   room constraint over roomless reservations.
4. After approval only: avoid a maintenance overlap, release exact web SHA, verify
   migrations/health and SBMC, then release same maintenance SHA. Check logs, audit,
   registration, MakeMusic redirect, school navigation, templates and recipient settings.
   Stop on errors, unexpected counts, fee/scheduling exposure or unexplained drift.
5. Rollback pin for both services: `115960a60406c46b3872924482c5ce93df92bba8`.
   Revert code only, retain the schema including both default migrations, verify
   both pins and repeat SBMC checks. No blind down-migration or in-place restore.
   For data damage, isolate writes, restore separately, reconcile new activity and
   obtain explicit approval before switching databases.
