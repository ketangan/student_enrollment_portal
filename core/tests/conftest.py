from pathlib import Path

import pytest

from .factories import (
    SchoolFactory,
    UserFactory,
    SchoolAdminMembershipFactory,
    SubmissionFactory,
)


# School configs owned by the test suite (see fixtures/configs/schools/).
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
MULTI_STEP_SLUG = "multi-step-school"


@pytest.fixture
def multi_step_slug(settings):
    """Serve school configs from the test fixtures and return the multi-step school's slug."""
    settings.BASE_DIR = FIXTURES_DIR
    return MULTI_STEP_SLUG


@pytest.fixture
def school(db):
    """Create and return a School via factory."""
    return SchoolFactory.create()


@pytest.fixture
def user(db):
    """Create and return a user via factory."""
    return UserFactory.create()


@pytest.fixture
def school_admin_membership(db, user, school):
    """Create and return a SchoolAdminMembership via factory."""
    return SchoolAdminMembershipFactory.create(user=user, school=school)


@pytest.fixture
def submission(db, school):
    """Create and return a Submission via factory."""
    return SubmissionFactory.create(school=school)
