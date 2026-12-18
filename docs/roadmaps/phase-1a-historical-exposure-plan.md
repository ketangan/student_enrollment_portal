# Historical credential check | separate security task

**Proposal only. No hosted query, rotation or historical change is approved.** This is not a release prerequisite or a claim that an incident occurred. Keep results private. The owner and one technical operator can run the check and coordinate with each affected business.

## 1. Count first

Request approval for each hosted database separately. Use an existing read-only connection, confirm the schema and run one bounded, read-only transaction. Include the full retained period and **all** schools, including inactive and demo-classified businesses. Label each result with its source deployment. Do not equate a school's current demo flag with the environment where an event occurred.

- First return totals by environment and field: candidate audit entries, distinct numeric school references and schools currently configured. Report production, demo, unknown and each other stored classification separately. No joins that drop deleted schools or unclassified history.
- Only with explicit approval for the grouped result, add counts by environment, credential type and numeric school reference. Use the deployment plus ID privately in Ops. Do not export a customer directory. Leave missing or invalid references unlinked; never guess. Do not include values, hashes, names, raw payloads or contact details.
- A candidate is a record to assess, not proof a usable secret was logged, read or misused. Current configuration is not proof of historical exposure. Multiple fields may match one event. Old configuration blobs are a separate review category, not another credential. Blank, masked and incomplete entries can produce false positives. Unrecognized shapes, missing history and deleted entries can be missed.

## 2. Check the other paths

**Zero matches do not rule out exposure.** A rendered Django Admin or Ops form, a failed submission or an error event could expose data without creating an audit diff. Check which releases and roles were in use, and whether the affected routes had errors during that period. Use aggregate Sentry metadata only after approval, not event bodies or stack locals. A local test cannot establish historical ingestion or access. If aggregates are unavailable, record the gap.

If there are plausible matches or other evidence, check who had access, backup retention and relevant copies or alerts. Restrict those copies and require sanitization before reuse of a restore. Do not download backups or open raw events. Escalate if evidence of misuse emerges; otherwise keep a short private record of counts, coverage limits and the owner's decision.

## 3. One business at a time

For each candidate record the deployment, school reference, type, responsible owner, outstanding work, decision, verification and revocation status. Get separate approval before taking action. First stop any continuing unsafe handling. Rehearse with synthetic data and sandbox integrations. Never paste credentials into tickets or logs.

| Type | Owner and proposed checks |
|---|---|
| Application-fee Stripe secret | Merchant owner and Pontora. Confirm account and mode. **Reconcile unfinished application attempts first**, including quotes without an intent, uncertain results, existing intents, callbacks and refunds. Preserve prices and idempotency; never reset a quote to retry. Stage a same-account replacement. Verify a sandbox application payment, callback, receipt and refund exactly once and continuity for prior intents. Require merchant confirmation of authorized live payment and refund capability without creating a live charge or refund as part of this check. |
| SMTP password / app password | Mail owner. Check relay consumers, queued mail and retries. Stage the replacement, verify authentication and delivery to a test sink; do not replay customer messages. |
| Lead intake token | Integration owner. Inventory senders without copying URLs, buffer requests, coordinate the single-token cutover and verify synthetic intake, deduplication and rejection of the retired token. |
| Unclassified extension | Identify the responsible integration from its definition. Do not infer that a publishable key, customer reference or username is a secret. |

Where overlap is supported, verify the replacement before revoking the old credential. Confirm revocation and recheck continuity. On failure pause the affected activity and correct forward with a fresh replacement, not a suspected compromised value.

## 4. Repair only affected history

After required rotations and confirmed revocations, obtain separate approval for a narrow cleanup. Test on synthetic copies first. Replace only verified sensitive value fields with change markers, preserving the event ID, actor, time, school, action, safe diffs and legitimate boolean history. Hold ambiguous data for review. Do not delete entire events or rewrite immutable evidence. Verify counts and safe-field equality before committing each small batch, abort on mismatch and confirm a repeat makes no changes. Keep display protection active. Address retained copies and Sentry separately only where warranted.

## Approval boundary

The operator's separate, private approval copy contains the exact query and synthetic output. No hosted results, identifiers or customer records belong in this repository. The [roadmap](configuration-consolidation.md) tracks this task separately from the software release.
