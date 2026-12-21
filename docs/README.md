# Pontora documentation

Start with the current guide for the task. A dated release or verification note
records what happened on that build; it does not authorize a deployment, grant
access or describe today's tenant settings.

| Task | Start here |
| --- | --- |
| Check what shipped and what remains open | [Release tracker](release-tracker.md) and [uplift follow-ups](roadmaps/configuration-consolidation.md#follow-ups-after-closure) |
| Decide who controls a feature or setting | [Configuration architecture](architecture/feature-configuration.md) |
| Prepare a demo | [Demo playbook](DEMO_PLAYBOOK.md) and [environment separation](demo-production-separation.md) |
| Prepare a production release | [Release procedure](demo-production-separation.md#production-revision-check) and [workshop cutover](workshop-production-enablement.md) when applicable |
| Change shared staff UI | [Design system](design-system.md) and [shared settings](shared-settings-ui.md) |
| Plan checks | [Feature impact map](FEATURE_MAP.md), [regression testing](regression-testing.md) and [visual inventory](../tests/visual/inventory.json) |
| Investigate a booking or payment | [Booking diagnostics](booking-audit-diagnostics.md) and [payment recovery](payment-alerts-and-recovery.md) |

## Historical records

The [original audit evidence](roadmaps/configuration-phase-0-evidence.md) supports
the approved architecture. The [scheduling tracker](scheduling-implementation-tracker.md)
and [milestone reports](history/) support the local project viewer. Use Git history
for retired proposals and superseded release checklists.
