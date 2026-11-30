# Shared Email Settings

## Capability and Preference

Set the boolean `enable_email_branding` in the school's existing database-backed
`feature_flags` configuration to grant access to the shared email workspace and
branding controls. It defaults off, independent of subscription plan. Do not use
school names or slugs in application behavior. Enabling access does not enable
branded sending: staff separately choose **Use branding**.

School is authoritative for `use_email_branding`, `email_brand_name`,
`email_brand_color` and `email_signoff`. Operators must preserve other feature
flags when updating this capability. Local Enrollment Request Demo is enabled
for review; SBMC is not enabled.

## Shared and Domain-Specific Behavior

Both workspaces reuse delivery settings, validation, SMTP connection testing,
branding, rich-text presentation, preview and test-send handling. Enrollment
retains custom fields, notification recipients and template permissions. Booking
retains its event triggers and reservation-bound payment/guest/design links.

Branding currently covers booking emails and admin-composed enrollment template
emails. It does not change automated YAML enrollment notifications. Capability-off
enrollment keeps its existing editor and composed-email rendering unchanged.
Delivery is one school-level configuration shared by both domains.

Preview/test messages use sample data and inactive customer-action links, not
live payment or guest-edit credentials. A successful local test indicates capture,
not real inbox delivery. Verify real delivery separately in the hosted environment.

## Migration and Rollout

`core.0074_shared_email_branding` adds School fields;
`scheduling.0063_shared_email_branding` copies existing profile values and enables
workspace access for existing branded/template-using booking schools. The active
branding choice is preserved. Old profile columns remain only for compatibility
with older processes; new application code reads and writes School.

1. Run the exact release tests and take the normal database backup.
2. Pause branding settings edits during migration and process replacement, since
   older processes still write the old columns.
3. Deploy migrations and matching application processes together.
4. Verify existing booking branding values, SBMC legacy output, permission checks,
   previews and hosted test delivery. Enable new schools deliberately.
5. For rollback, use the reversible data migration to copy current School values
   back before restoring the old application. Do not simply run old code against
   stale profile branding values.

## Verification

Focused coverage lives in `core/tests/test_email_workspace.py`, existing
`scheduling/tests/test_*email*.py`, shared-token/notification tests and
`scripts/tests/email_delivery.test.cjs`. The release tracker records the exact
tested revision/fingerprint and browser coverage. Shared UI does not imply that
all enrollment and booking triggers are identical or enabled automatically.
