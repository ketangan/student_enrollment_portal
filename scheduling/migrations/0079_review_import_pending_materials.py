from django.db import migrations


def repair_empty_review_imports(apps, schema_editor):
    Reservation = apps.get_model('scheduling', 'Reservation')
    Participant = apps.get_model('scheduling', 'RequestParticipant')
    db = schema_editor.connection.alias
    items = Reservation.objects.using(db).filter(order__review_only=True,
        profile__school__is_demo=True, snapshot__source_import__provider='wix').select_related(
            'workshop_request__session__offering', 'party_request__offering')
    for item in items.iterator():
        snapshot = dict(item.snapshot)
        if snapshot.get('material_catalog_id') or snapshot.get('materials') or item.stock_allocations.using(db).exists():
            continue
        if item.workshop_request_id:
            people = Participant.objects.using(db).filter(request_id=item.workshop_request_id)
            if people.exclude(selections=[]).exists():
                continue
            offering = item.workshop_request.session.offering
            pending = 'workshop_selections_pending'
        elif item.party_request_id and not item.party_request.materials:
            offering = item.party_request.offering
            pending = 'guest_selections_pending'
        else:
            continue
        if not offering.inventory_catalog_id:
            continue
        snapshot.update(material_catalog_id=offering.inventory_catalog_id,
            material_location_id=offering.location_id, materials=[], **{pending: True})
        Reservation.objects.using(db).filter(pk=item.pk).update(snapshot=snapshot)
        if item.workshop_request_id:
            people.update(selections_deferred=True)


class Migration(migrations.Migration):
    dependencies = [('scheduling', '0078_session_trial_terms'), ('payments', '0017_paymentorder_review_only')]
    operations = [migrations.RunPython(repair_empty_review_imports, migrations.RunPython.noop)]
