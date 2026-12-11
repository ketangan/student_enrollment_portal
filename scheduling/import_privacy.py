"""One-way, school-scoped contact aliases for operator-run demo imports."""
from django.core.validators import validate_email
from django.utils.crypto import salted_hmac


def review_email(school_id, email):
    """Never retain the original local part or a deliverable domain in the alias."""
    normalized = email.strip().lower()
    validate_email(normalized)
    token = salted_hmac('scheduling.review-import.email.v1',
        f'{school_id}:{normalized}', algorithm='sha256').hexdigest()
    return f'customer-{token[:32]}@example.invalid'
