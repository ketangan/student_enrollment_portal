# Booking Audit and Square Diagnostics

## Audit Review

Booking workflows reuse `AdminAuditLog`, the same durable store as enrollment.
They do not require a separate Plushie-specific implementation. Existing service
audits record the actor, object, action and tenant/profile; environment attribution
is shared through `core.services.audit_environment`.

| Staff area | Existing durable evidence |
| --- | --- |
| Session setup, recurring schedules, moves and cancellations | `setup`, `workshop_schedule`, `session_changes` |
| Reservation creation, edits, cancellation and completion | `reservations`, `booking_edits`, `reservation_cancellation`, `completion` |
| Reservation notes, selections and guest lists | `reservation_notes`, `workshop_selections`, `guest_lists` |
| Studio Prep and inventory | `preparation`, `views_preparation`, `inventory`, `views_inventory`; stock adjustments also retain their actor |
| Payments, refunds and Terminal collection | Shared payment ledger/attempt/refund evidence plus reservation audit events |
| Locations, rooms, workshops and catalogs | `setup._audit` and inventory setup callers |
| Guest communication and email templates | `notification_preferences`, `email_settings`, shared email settings service; message/attempt delivery history |
| Team access | `team_access` uses the shared scheduling audit writer |
| Square account, mapping and device administration | `integrations.square_connection`, `integrations.square_terminals` |
| Billing | Shared enrollment/booking billing views and payment services |

This is a review of the main workflows, not a claim that every database write or
every browser click is independently logged. Audits generally record completed
business actions, not failed form submissions. The reservation detail's Audit log
merges reservation, payment, stock and email history. The operator Audit Log has
broader setup/team/integration records and environment filtering.

Super Admin > Schools > school > Audit logging controls future writes only.
Essential keeps business changes, access events, payments, errors, recoveries
and manual checks. Standard also logs healthy scheduled Square renewals.
Detailed adds admin page views via the existing `activity_tracking_enabled`
preference and `_log_page_view` helper. Existing schools retain Standard or
Detailed according to their prior page-view setting. Level changes are audited.
No level changes Square processing, diagnostics, payment evidence or prior records.

Staff events retain the username and ID at write time. For older linked events,
migration 0088 captures the last known username, not necessarily the name at
the time. Known non-user sources are labeled separately; ambiguous historical
events remain Unknown. IP remains available in expanded request details.

 Successful authorized GET HTML
responses from the booking workspace produce one page-view event; polling JSON,
redirects, error responses and POST responses do not. Query strings/form data are
not captured. Enrollment/SBMC page-view callers remain unchanged. Financial and
business-action history remains independent of optional page-view tracking.

## Super Admin error review

Audit log > Errors is a local operational index, not a copy of Sentry or the
manually maintained incident register. It listens to ERROR and CRITICAL records
from core, scheduling and django.request, independently of the school's audit
level. Review the latest reference using the Sentry tag `pontora_reference`.
The reference also links to the audit event for Square connection failures,
school email errors, payment alert failures and failed/uncertain booking mail.
Temporary booking retries, ordinary validation errors and 404s do not by
themselves create groups. Resolution is audited; recurrence reopens the group.

The index stores the latest safe context and a cumulative count, not exception
messages, request data, stack traces or a separate row for every repeat.
Sentry delivery depends on its own configuration and filters. An unavailable
database, rolled-back transaction, unlogged exception or failure outside these
loggers may leave no local entry. Continue checking Sentry and server logs.

## Temporary Square Diagnostics

For initial Square rollout, dedicated production services default to metadata
logging on; demo and shared environments still default off. Explicit
`PAYMENTS_SQUARE_DIAGNOSTICS_ENABLED=true` or `false` overrides this on each
service. After successful pairing, charge, refund and recovery verification,
set it to `false` on both web and maintenance and redeploy the approved build.
Removing the override during rollout re-enables it on production. This is an operator-controlled deployment setting,
not a customer preference, and applies only to Square calls on that service.
Do not enable Django DEBUG, HTTP wire logging or broad SDK debug logging.

The existing console log stream receives `Square diagnostics` JSON records:

- Request method and normalized endpoint, test/live environment and elapsed time.
- Random diagnostic trace ID and local scheduling profile ID when available.
- HTTP status, allowlisted provider error codes, safe Terminal checkout state,
  and success/failure classification. Unknown error codes become `OTHER`.
- OAuth exchange/refresh/revoke calls use the same safe logging helper.

No authorization headers, tokens, client secrets, OAuth codes, pairing codes,
request/response bodies, card data, amounts, names, email addresses, notes, provider
object identifiers or query parameters are logged. Network exception messages and
provider error detail text are also excluded. Logs use the platform's existing
retention/access controls; this change does not create a customer-facing log or
change retention. Only operators should have access to platform logs.

When reproducing a failure, note the time, environment, affected workspace and
action (connect account, pair/check Terminal, collect or cancel). Match those to
the normalized endpoint and profile ID in diagnostics and the existing durable
payment/connection records. HTTP success alone does not prove settlement: existing
account/amount/device validation and payment records remain authoritative.

Set the flag back to `false` and restart/redeploy when troubleshooting is finished.
Logging does not enable live payments, retry charges, change idempotency or bypass
any authorization, environment or settlement protection. A logging handler failure
does not change the provider result. Physical live-Terminal operation still needs
an authorized device test; mocked/local tests do not certify hardware connectivity.
