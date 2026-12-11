"""Back controls retain a visible arrow across the application's template shells."""
import re
from pathlib import Path

import pytest
from django.conf import settings
from django.template import Context, Template


CONTROLS = re.compile(r'<(a|button)\b[^>]*>([\s\S]*?)</\1>')
ARROW = re.compile(r'arrow-left|&larr;|\u2190|<svg')
FORWARD_LABELS = ('Continue to enrollment', 'Request a new reset link')


# Parent-facing pages that follow the school's own theme keep their text arrow until that theme is reviewed.
THEMED_PUBLIC = {'scheduling/camp_register.html', 'scheduling/appointments/payment.html'}


def test_pontora_back_links_share_one_arrow_icon():
    """Every .pt-back link draws the same Lucide arrow; a text arrow looks different (small, underlined)."""
    glyphs = []
    for path in (Path(settings.BASE_DIR) / 'templates').rglob('*.html'):
        name = str(path.relative_to(Path(settings.BASE_DIR) / 'templates'))
        for match in CONTROLS.finditer(path.read_text()):
            if not re.search(r'class="[^"]*\bpt-back\b', match[0]) or name in THEMED_PUBLIC:
                continue
            if not re.search(r'pt_icon "arrow-left"|data-lucide="arrow-left"', match[2]) or re.search(r'&larr;|\u2190', match[2]):
                glyphs.append(f'{name}: {re.sub(r"<[^>]+>", "", match[2]).strip()}')
    assert not glyphs, '\n'.join(glyphs)


def test_booking_document_back_link_is_the_pontora_back_link():
    source = (Path(settings.BASE_DIR) / 'templates/scheduling/booking_document.html').read_text()
    link = next(match[0] for match in CONTROLS.finditer(source) if 'Back to reservation' in match[0])
    assert 'class="pt-back"' in link and 'pt_icon "arrow-left" "sm"' in link


def test_back_controls_have_arrows():
    missing = []
    for path in (Path(settings.BASE_DIR) / 'templates').rglob('*.html'):
        for match in CONTROLS.finditer(path.read_text()):
            body = match[2]
            label = re.sub(r'<[^>]+>', '', body).strip()
            is_back = label.startswith(('Back', 'Go back', 'Return to')) or (
                re.search(r'class="[^"]*(back-link|pt-back)', match[0])
                and label not in FORWARD_LABELS)
            if is_back and not ARROW.search(body):
                missing.append(f'{path.relative_to(settings.BASE_DIR)}: {label}')
    assert not missing, '\n'.join(missing)


@pytest.mark.parametrize('simplified', [False, True])
@pytest.mark.parametrize('name', [
    'camp_detail', 'camp_form', 'request_detail', 'preparation',
    'lesson_change', 'lesson_cancel',
])
def test_back_arrows_are_not_conditional_on_school_layout(name, simplified):
    source = (Path(settings.BASE_DIR) / f'templates/scheduling/{name}.html').read_text()
    links = [match[0] for match in CONTROLS.finditer(source)
             if re.search(r'class="(back-link|pt-back)"', match[0])]
    assert links
    for link in links:
        rendered = Template(link).render(Context({
            'simplified_school': simplified,
            'business': {'slug': 'example-studio'},
            'session': {'offering_id': 1},
            'booking': {'public_id': '11111111-1111-1111-1111-111111111111'},
            'occurrence': {'series': {'public_id': '11111111-1111-1111-1111-111111111111'}},
        }))
        assert rendered.count('data-lucide="arrow-left"') == 1
        assert 'aria-hidden="true"' in rendered


@pytest.mark.parametrize('label', ['instructor', 'teacher', 'coach'])
def test_instructor_removal_back_link_keeps_destination_and_terminology(label):
    source = (Path(settings.BASE_DIR) / 'templates/scheduling/school/teacher_removal.html').read_text()
    link = next(match[0] for match in CONTROLS.finditer(source)
                if re.search(r'class="(back-link|pt-back)"', match[0]))
    rendered = Template('{% load pontora %}' + link).render(Context({
        'teachers_url': '/bookings/example/lessons/setup/',
        'removal_teacher': {'pk': 13}, 'staff_terms': {'singular_lower': label},
    }))
    assert 'href="/bookings/example/lessons/setup/?teacher=13"' in rendered
    assert f'Back to {label}' in rendered
    assert rendered.count('class="pt-icon pt-icon--sm" aria-hidden="true"') == 1
    assert '&larr;' not in rendered
