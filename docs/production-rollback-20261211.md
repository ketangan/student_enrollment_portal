# December 11, 2026 recovery rehearsal

Historical evidence only. Do not reuse these revisions, backup dates or approvals.
Check the [release tracker](release-tracker.md) and [current release procedure](demo-production-separation.md#production-revision-check) before planning recovery.

## Scope

No production deployment or database migration is authorized. Recovery verification
uses a separate temporary Render database, never demo or the production database.
The owner approved the isolated rehearsal and its temporary hosting charge.

## Verified anchors

- Production database: `dpg-d7c4kie7r5hc73f1b9p0-a`, PostgreSQL 18, paid Basic plan.
- Render PITR status `AVAILABLE`, earliest available time at inspection:
  `2026-12-07T15:54:52Z` (December 7, 7:54 AM Pacific).
- Fresh logical export completed: `dpg-d7c4kie7r5hc73f1b9p0-a/2026-12-12T06:21Z`
  (December 11, 10:21 PM Pacific). Render returned a download URL; the URL contains
  access credentials and is deliberately not retained in this report.
- Web `srv-d5k2f63e5dus73aan9d0`, deployment `dep-dbp4kj3rjlhs73er5p0g`.
- Maintenance `crn-dbd7ahu7bikc73fc2h80`, deployment `dep-dbp4tc7g5rvs738c1ng0`.
- Both live on `6ebf7fe08bb3e0ba9c459c3a34380d7e5bcc547c`; auto-deploy off;
  both use the production database, not demo.
- Read-only production job `job-dceegds9v7es73aq9bg0` confirmed migration tips
  core0068, scheduling0058, payments0016 and zero SubmissionFile records.
- Web has no persistent disk. Existing submission attachments do not need recovery
  (zero records), but future upload storage needs a separate durability review.

## Rehearsal

Recovery requested for `2026-12-12T06:08:26.782524Z` (December 11, 10:08 PM Pacific).
Isolated instance: `dpg-dceegnugekts73bk3at0-a`,
`pontora-rollback-rehearsal-20261211`. No web/maintenance service is connected to it.
Application credentials stored in restored records are not activated by a database
alone. Verification uses read-only database connections and reports hashes/counts,
not customer data. Render reported available at `2026-12-12T06:27:51.986571Z`,
about 4m24s after creation. This is database recovery time, not a guaranteed total
outage/recovery time. Laptop SQL connectivity failed; read-only validation stayed
inside Render rather than relaxing network rules.

Read-only comparison job `job-dceeje6q1p3s73ea4bo0` succeeded. Both databases had
61 SBMC submissions, 39 drafts, 32 leads, ten templates and zero scheduling
profiles. School and complete template-row fingerprints matched exactly, as did
the complete applied-migration history. The old preference table exists in both.
This validates restored schema and selected data, not an end-to-end application
cutover or an upgrade of the restored production copy.

Comparison fingerprints (raw PostgreSQL row-to-JSON serialization; not the earlier
Django template checksum format):

- School: `1f6ae7a99a95a5691e8c9f1cd77408e477ff503fd619530d0826dab1fade3cc8`.
- Templates: `96ab361601828c3bc39c927541cf203adefc1c064a0211666556721d8b6fdab8`.
- Migrations: `d3745563f71c87c54218b391be9cdaec9835a978643f767654b1ea41f47d3397`.

Temporary recovery instance deleted after verification (HTTP 204; subsequent GET
404). Production database, backup export and service configuration retained.

## Before an approved promotion

1. Record the exact approved candidate SHA and confirm regression/CI for it.
2. Refresh the production export/PITR window and baseline immediately before the
   release. Record backup ID/time, migration inventory, templates/settings hashes,
   enrollment/draft/lead counts and pending payment attempts securely.
3. Preserve production environment/settings and existing email preferences. Keep
   SBMC scheduling disabled and application-fee collection disabled.
4. Establish a short maintenance window, pause scheduled writers and drain old web
   processes. Web startup runs migrations: avoid old code against the new schema.
5. Account for webhook retries. Never report unprocessed events as handled and
   never ask a customer to pay again merely because the application rolled back.

## If the release fails

- Before migrations: retain the old pinned revision on both services.
- After migrations, before writes resume: recover to the verified pre-release
  point in a separate database, validate it, then deliberately reconnect both old
  pinned services. Preserve the failed database for diagnosis.
- After writes resume: freeze further writes and preserve evidence; prefer a
  tested forward fix. Restore requires explicit approval and reconciliation of
  all post-backup submissions, payments, edits and outgoing emails.
- Never restore demo over production. Never blindly reverse migrations or fake
  migration records. Reverting code alone is unsafe after core0087 removes
  AdminPreference; recreating that table alone does not prove overall compatibility.
- Database restore cannot undo Stripe charges or delivered emails.

## Before reopening

Verify staff login, submissions/detail/edit, lead navigation, original template
wording and recipients, enrollment without a payment step, and MakeMusic redirect.
Confirm no SBMC scheduling navigation/access. Compare baseline hashes/counts,
accounting for legitimate activity; reconcile payment and message evidence before
resuming maintenance. Keep both services on the same approved revision.

Render recovery creates a new database; it does not switch services automatically.
Logical exports expire after seven days, and PITR excludes the most recent ten
minutes. Refresh these assumptions and the recovery window at release time.
Sources: [Render recovery guide](https://render.com/docs/postgresql-backups),
[recovery API](https://api-docs.render.com/reference/recover-postgres).
