"""Upgrade the pinned production schema without activating or rewriting SBMC."""
import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


@pytest.mark.django_db(transaction=True)
@pytest.mark.migration
def test_pinned_production_upgrade_preserves_enrollment_and_templates():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    old = [('core', '0068_schoolemailtemplate_booking_link'),
        ('scheduling', '0058_lesson_booking_enrollment_submission'),
        ('payments', '0016_terminal_payment_descriptions')]
    try:
        executor.migrate(old)
        apps = executor.loader.project_state(old).apps
        school = apps.get_model('core', 'School').objects.create(slug='south-bay-music',
            feature_flags={'broadcast_enabled': True, 'founder_pricing_enabled': True},
            smtp_host='smtp.example.invalid', smtp_password='unchanged-test-secret',
            config_overrides={'label': 'keep'}, plan='custom')
        for index in range(10):
            apps.get_model('core', 'SchoolEmailTemplate').objects.create(school=school,
                name=f'Saved {index}', subject='Hello {{first_name}}',
                body='<p>Original wording <a href="https://example.invalid">Link</a></p>',
                is_active=index % 2 == 0)
        apps.get_model('core', 'Submission').objects.create(school=school,
            data={'student_first_name': 'Sample', 'original_quote': '125.00'}, status='Enrolled')
        apps.get_model('core', 'DraftSubmission').objects.create(school=school, data={'draft': 'keep'})
        apps.get_model('core', 'Lead').objects.create(school=school, name='Sample', email='sample@example.invalid')
        program = apps.get_model('core', 'SchoolProgram').objects.create(school=school,
            name='Existing lessons', code='lessons', form_keys=['default'], capacity=12)
        apps.get_model('core', 'SchoolSession').objects.create(program=program, name='Fall', code='fall')
        apps.get_model('core', 'SchoolCustomToken').objects.create(school=school,key='teacher',label='Teacher')
        names = ['School', 'SchoolEmailTemplate', 'Submission', 'DraftSubmission', 'Lead',
            'SchoolProgram', 'SchoolSession', 'SchoolCustomToken']
        before = {name: list(apps.get_model('core', name).objects.order_by('pk').values()) for name in names}
        MigrationExecutor(connection).migrate(latest)
        current = MigrationExecutor(connection).loader.project_state(latest).apps
        for name, rows in before.items():
            for row in rows:
                saved = current.get_model('core', name).objects.values(*row).get(pk=row['id'])
                assert saved == row, name
        School = current.get_model('core', 'School')
        saved = School.objects.get(pk=school.pk)
        assert not saved.use_email_branding and not saved.unified_program_catalog
        assert not current.get_model('scheduling', 'SchedulingProfile').objects.filter(school_id=school.pk).exists()
        assert not current.get_model('scheduling', 'BookingMessage').objects.exists()
    finally:
        MigrationExecutor(connection).migrate(latest)
