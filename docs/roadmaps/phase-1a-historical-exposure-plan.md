# Historical credential check | separate security task

**Assessment only.** Identify potential exposure and document outstanding risk. Hosted queries require separate owner approval. Keep findings private.

**Escalate immediately to the owner** if exposure is confirmed, there is evidence of misuse, or a material risk needs urgent attention. Do not wait for the full assessment. Report the affected integration, safe references, evidence, uncertainty and decision needed, never credential values. Stop the affected investigation and await direction. Escalation is not permission to remediate.

## 1. Count first

Request approval for each hosted database separately. Use an existing read-only connection, confirm the schema and run one bounded, read-only transaction. Include the full retained period and **all** schools, including inactive and demo-classified businesses. Label each result with its source deployment. Do not equate a school's current demo flag with the environment where an event occurred.

- First return totals by environment and field: candidate audit entries, distinct numeric school references and schools currently configured. Report production, demo, unknown and each other stored classification separately. No joins that drop deleted schools or unclassified history.
- Only with explicit approval for the grouped result, add counts by environment, credential type and numeric school reference. Use the deployment plus ID privately in Ops. Do not export a customer directory. Leave missing or invalid references unlinked; never guess. Do not include values, hashes, names, raw payloads or contact details.
- A candidate is a record to assess, not proof a usable secret was logged, read or misused. Current configuration is not proof of historical exposure. Multiple fields may match one event. Old configuration blobs are a separate review category, not another credential. Blank, masked and incomplete entries can produce false positives. Unrecognized shapes, missing history and deleted entries can be missed.

## 2. Check the other paths

**Zero matches do not rule out exposure.** A rendered Django Admin or Ops form, a failed submission or an error event could expose data without creating an audit diff. Check which releases and roles were in use, and whether the affected routes had errors during that period. Use aggregate Sentry metadata only after approval, not event bodies or stack locals. A local test cannot establish historical ingestion or access. If aggregates are unavailable, record the gap.

For plausible matches, note relevant access, retention and backup coverage from approved metadata only. Do not download backups, open raw events or alter retained copies.

## 3. Record outstanding risk

Keep a short private record of the deployment, classification, credential type (application-fee Stripe secret, SMTP password or lead intake token), approved counts, evidence gaps, potentially affected workflows and owner decision. Track ambiguous configuration changes separately. Distinguish potential exposure, confirmed exposure and evidence of misuse. Do not test credentials or initiate payments, refunds, messages or webhook calls.

## Separate security task: credential remediation

**Open, deferred until further notice.** Do not rotate, revoke, regenerate or otherwise modify any existing credential. Do not modify historical audit records. Any future intervention requires a separate owner decision. Neither assessment nor remediation blocks Phase 1b or subsequent configuration consolidation unless a material security risk requires immediate attention.

## Approval boundary

The operator's separate, private approval copy contains the exact query and synthetic output. No hosted results, identifiers or customer records belong in this repository. The [roadmap](configuration-consolidation.md) tracks this task separately from the software release.
