from copy import deepcopy
from datetime import timedelta

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from core.payments.models import LedgerEntry, PaymentAttempt
from scheduling.message_models import BookingMessage
from scheduling.models import Reservation
from scheduling.wix_review_import import import_review
from scheduling import workshop_selections
from .test_inventory import stock, reserve, confirm, url

pytestmark = pytest.mark.django_db


def imported(stock, settings, kind='workshop'):
    settings.PORTAL_DEPLOYMENT_ENV = 'demo'
    stock.school.is_demo = True
    stock.school.save()
    start = stock.session.ends_at + timedelta(days=1)
    row = dict(row=2, key='a'*64, batch='test', offering_id=stock.offering.pk,
        room_id=stock.room.pk, kind=kind, exclusive=False, starts_at=start.isoformat(),
        ends_at=(start+timedelta(hours=2)).isoformat(), quantity=2, name='Import sample',
        email='customer-'+'a'*32+'@example.invalid', phone='', notes='Sample notes',
        service='Workshop', payment_status='Paid', source_timezone='America/Los_Angeles')
    import_review(dict(version=1,school_id=stock.school.pk,batch='test',records=[row],excluded=[]),
        school_slug=stock.school.slug,commit=True)
    return Reservation.objects.get(order__review_only=True)


def test_imported_choices_save_without_age_or_historical_recipe(stock, settings, mailoutbox):
    from scheduling.models import ChoiceGroup, ChoiceOption
    age = ChoiceGroup.objects.create(catalog=stock.catalog, name='Age')
    ChoiceOption.objects.create(group=age,label='10')
    item = imported(stock, settings)
    person = item.workshop_request.participants.first()
    response = stock.client.post(url(stock,'reservation_detail',public_id=item.public_id),
        {'action':'save_selections','participant_id':person.pk,'name':person.name,
         'selection_revision':workshop_selections.revision(person),
         f'choice_{stock.design.pk}':stock.cat.pk,f'choice_{stock.color.pk}':stock.blue.pk})
    assert response.status_code == 302
    person.refresh_from_db(); item.refresh_from_db()
    assert not person.selections_deferred and len(person.selections) == 2
    assert item.snapshot['workshop_selections_pending']
    assert item.stock_allocations.get().quantity == 1
    assert item.order.review_only and item.order.total_cents == 0
    assert not BookingMessage.objects.exists() and not PaymentAttempt.objects.exists()
    assert not LedgerEntry.objects.exists() and not mailoutbox


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
@pytest.mark.parametrize('kind',['workshop','party'])
def test_repair_only_untouched_protected_imports(stock,settings,kind):
    normal = reserve(stock); confirm(stock,normal)
    normal.refresh_from_db()
    normal_snapshot = deepcopy(normal.snapshot)
    item = imported(stock,settings,kind)
    for key in ('material_catalog_id','material_location_id','materials','workshop_selections_pending','guest_selections_pending'):
        item.snapshot.pop(key,None)
    item.save(update_fields=['snapshot'])
    if item.workshop_request_id:
        item.workshop_request.participants.update(selections_deferred=False)
    source = deepcopy(item.snapshot['source_import'])
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    try:
        executor.migrate([('scheduling','0078_session_trial_terms')])
        MigrationExecutor(connection).migrate(latest)
        item.refresh_from_db(); normal.refresh_from_db()
        assert item.snapshot['material_catalog_id'] == stock.catalog.pk
        assert item.snapshot['source_import'] == source
        assert item.snapshot['workshop_selections_pending' if kind == 'workshop' else 'guest_selections_pending']
        assert normal.snapshot == normal_snapshot and not normal.order.review_only
        assert item.order.review_only and not item.stock_allocations.exists()
        assert not BookingMessage.objects.filter(reservation=item).exists()
        assert not item.order.entries.exists()
    finally:
        MigrationExecutor(connection).migrate(latest)
