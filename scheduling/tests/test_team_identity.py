"""An owner can manage a membership without controlling every account behind it."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.db import connections
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from core.models import AdminAuditLog, DemoAccessToken, SchoolAdminMembership
from core.tests.factories import SchoolFactory, UserFactory
from scheduling.models import LessonTeacher, SchedulingMembership, SchedulingProfile
from scheduling.team_access import membership_form

pytestmark = pytest.mark.django_db


@pytest.fixture(params=["enrollment", "scheduling"])
def local_team(client, request, booking_profile):
    school = booking_profile.school
    actor = UserFactory(is_staff=True)
    target = UserFactory(first_name="Original", email="original@example.test",
                         is_staff=request.param == "enrollment")
    target.set_password("synthetic-only")
    target.save()
    client.force_login(actor)
    if request.param == "enrollment":
        SchoolAdminMembership.objects.create(user=actor, school=school, role="owner")
        member = SchoolAdminMembership.objects.create(school=school, user=target, role="editor")
        def post(action, **values):
            route = "school_team_" + ("update_" if action in ("name", "email") else "") + action
            return client.post(reverse(route, args=[school.slug, member.pk]), values)
    else:
        SchedulingMembership.objects.create(user=actor, profile=booking_profile, role="owner")
        member = SchedulingMembership.objects.create(profile=booking_profile, user=target, role="scheduler")
        def post(action, **values):
            return client.post(reverse("scheduling:access", args=[school.slug]), {
                "member": member.pk, "team_action": action,
                "edit_revision": membership_form(member).fields["edit_revision"].initial, **values})
    return actor, member, post


def assert_protected(member, post):
    count = AdminAuditLog.objects.count()
    assert post("email", email="replacement@example.test").status_code == 404
    assert post("name", first_name="Changed").status_code == 404
    member.user.refresh_from_db()
    assert (member.user.first_name, member.user.email) == ("Original", "original@example.test")
    assert AdminAuditLog.objects.count() == count


@pytest.mark.parametrize("other_product", ["enrollment", "scheduling"])
@pytest.mark.parametrize("active", [True, False])
def test_other_school_preserves_recovery_and_local_roles(client, local_team, other_product, active):
    _, member, post = local_team
    other = SchoolFactory()
    if other_product == "enrollment":
        remote = SchoolAdminMembership.objects.create(user=member.user, school=other,
                                                      role="owner", is_active=active)
    else:
        profile = SchedulingProfile.objects.create(school=other, enabled=active)
        remote = SchedulingMembership.objects.create(user=member.user, profile=profile,
                                                     role="owner", is_active=active)
    assert_protected(member, post)
    assert post("role", role="viewer").status_code == 302
    member.refresh_from_db()
    remote.refresh_from_db()
    assert member.role == "viewer" and remote.role == "owner" and remote.is_active == active
    client.logout()
    for address in ("replacement@example.test", "original@example.test"):
        assert client.post(reverse("password_reset"), {"email": address}).status_code == 302
    assert [message.to for message in mail.outbox] == [["original@example.test"]]


def test_authority_needed_in_both_products(local_team, booking_profile):
    actor, member, post = local_team
    assert post("name", first_name="Original").status_code == 302
    if isinstance(member, SchoolAdminMembership):
        SchedulingMembership.objects.create(user=member.user, profile=booking_profile)
        second = SchedulingMembership.objects.create(user=actor, profile=booking_profile,
                                                     role="owner", all_locations=False)
        assert_protected(member, post)
        second.all_locations = True
        second.save()
    else:
        member.user.is_staff = True
        member.user.save()
        SchoolAdminMembership.objects.create(user=member.user, school=booking_profile.school, role="editor")
        second = SchoolAdminMembership.objects.create(user=actor, school=booking_profile.school, role="viewer")
        assert_protected(member, post)
        second.role = "owner"
        second.save()
    assert post("name", first_name="Updated").status_code == 302
    assert post("email", email="updated@example.test").status_code == 404
    member.user.refresh_from_db()
    assert (member.user.first_name, member.user.email) == ("Updated", "original@example.test")


@pytest.fixture
def instructor_team(local_team, booking_profile):
    actor, member, post = local_team
    booking_profile.lessons_enabled = True
    booking_profile.save(update_fields=["lessons_enabled"])
    manager, _ = SchedulingMembership.objects.get_or_create(
        user=actor, profile=booking_profile, defaults={"role": "owner"})
    instructor = LessonTeacher.objects.create(profile=booking_profile, login_user=member.user,
                                               name="Teacher", email="contact@example.test")
    return manager, member, post, instructor


def test_local_instructor_with_independent_team_membership(client, instructor_team):
    manager, member, post, instructor = instructor_team
    slug = manager.profile.school.slug
    url = (reverse("school_settings", args=[slug]) + "?tab=team" if isinstance(member, SchoolAdminMembership)
           else reverse("scheduling:access", args=[slug]))
    assert f'Email for {member.user.username}' not in client.get(url).content.decode()
    assert post("name", first_name="Corrected").status_code == 302
    assert post("email", email="corrected@example.test").status_code == 404
    member.user.refresh_from_db()
    assert (member.user.first_name, member.user.email) == ("Corrected", "original@example.test")
    instructor.refresh_from_db()
    assert (instructor.name, instructor.email) == ("Teacher", "contact@example.test")
    client.logout()
    assert client.post(reverse("password_reset"), {"email": member.user.email}).status_code == 302
    assert [message.to for message in mail.outbox] == [["original@example.test"]]


@pytest.mark.parametrize("active", [True, False])
def test_instructor_elsewhere_blocks_either_team_editor(instructor_team, active):
    _, member, post, _ = instructor_team
    other = SchedulingProfile.objects.create(school=SchoolFactory(), enabled=active)
    LessonTeacher.objects.create(profile=other, login_user=member.user, name="Other", is_active=active)
    assert_protected(member, post)


@pytest.mark.parametrize("product", ["enrollment", "scheduling"])
def test_local_instructor_with_paused_team_elsewhere(instructor_team, product):
    _, member, post, _ = instructor_team
    other = SchoolFactory()
    if product == "enrollment":
        SchoolAdminMembership.objects.create(school=other, user=member.user, is_active=False)
    else:
        profile = SchedulingProfile.objects.create(school=other)
        SchedulingMembership.objects.create(profile=profile, user=member.user, is_active=False)
    assert_protected(member, post)


def test_instructor_requires_full_management_authority(instructor_team):
    manager, member, post, instructor = instructor_team
    manager.all_locations = False
    manager.save()
    assert_protected(member, post)
    manager.all_locations = True
    manager.role = "scheduler"
    manager.save()
    assert_protected(member, post)
    manager.role = "owner"
    manager.save()
    manager.profile.lessons_enabled = False
    manager.profile.save(update_fields=["lessons_enabled"])
    assert_protected(member, post)
    manager.profile.lessons_enabled = True
    manager.profile.save(update_fields=["lessons_enabled"])
    instructor.is_active = False
    instructor.save()
    assert_protected(member, post)


@pytest.mark.parametrize("protection", ["superuser", "permission", "group", "inactive"])
def test_protected_identity(instructor_team, protection):
    _, member, post, _ = instructor_team
    target = member.user
    if protection == "permission":
        target.user_permissions.add(Permission.objects.get(codename="change_user"))
    elif protection == "group":
        target.groups.add(Group.objects.create(name="Support"))
    elif protection == "superuser":
        target.is_superuser = True
    else:
        target.is_active = False
    target.save()
    assert_protected(member, post)


@pytest.mark.parametrize("owner_in", ["same_team", "other_team"])
def test_co_owner_recovery_requires_support(client, local_team, booking_profile, owner_in):
    actor, member, post = local_team
    school = booking_profile.school
    enrollment = isinstance(member, SchoolAdminMembership)
    url = (reverse("school_settings", args=[school.slug]) + "?tab=team" if enrollment
           else reverse("scheduling:access", args=[school.slug]))
    control = f'Email for {member.user.username}'
    assert control not in client.get(url).content.decode()
    if owner_in == "same_team":
        member.role = "owner"
        member.save(update_fields=["role"])
    elif enrollment:
        for user in (actor, member.user):
            SchedulingMembership.objects.create(profile=booking_profile, user=user, role="owner")
    else:
        for user in (actor, member.user):
            user.is_staff = True
            user.save(update_fields=["is_staff"])
            SchoolAdminMembership.objects.create(school=school, user=user, role="owner")

    before = AdminAuditLog.objects.count()
    assert post("email", email="replacement@example.test").status_code == 404
    assert AdminAuditLog.objects.count() == before
    html = client.get(url).content.decode()
    assert control not in html and "Contact Pontora support" in html
    assert post("name", first_name="Updated").status_code == 302
    member.user.refresh_from_db()
    assert (member.user.first_name, member.user.email) == ("Updated", "original@example.test")


@pytest.mark.parametrize("support", [False, True], ids=["self", "support"])
def test_only_support_can_correct_owner_email(client, local_team, support):
    _, member, post = local_team
    member.role = "owner"
    member.save(update_fields=["role"])
    client.force_login(UserFactory(is_staff=True, is_superuser=True) if support else member.user)
    assert post("email", email="updated@example.test").status_code == (302 if support else 404)
    member.user.refresh_from_db()
    assert member.user.email == ("updated@example.test" if support else "original@example.test")


def test_role_change_preserves_login(local_team):
    _, member, post = local_team
    member.user.last_login = timezone.now()
    member.user.save(update_fields=["last_login"])
    member.role = "owner"
    member.save(update_fields=["role"])
    assert post("role", role="viewer").status_code == 302
    member.refresh_from_db()
    assert member.role == "viewer"
    assert post("email", email="replacement@example.test").status_code == 404
    assert post("name", first_name="Updated").status_code == 302
    member.user.refresh_from_db()
    assert (member.user.first_name, member.user.email) == ("Updated", "original@example.test")


@pytest.mark.parametrize("passwordless", [False, True])
def test_unused_link_requires_verified_support_correction(client, local_team, booking_profile, passwordless):
    actor, member, post = local_team
    if passwordless:
        member.user.set_unusable_password()
        member.user.save(update_fields=["password"])
    assert member.user.last_login is None
    options = dict(school=booking_profile.school, purpose=DemoAccessToken.PURPOSE_ONBOARDING,
                   destination="enrollment" if isinstance(member, SchoolAdminMembership) else "scheduling",
                   expires_at=timezone.now() + timezone.timedelta(days=1))
    link = DemoAccessToken.objects.create(recipient=member.user, **options)
    other = DemoAccessToken.objects.create(recipient=actor, **options)
    assert post("email", email="corrected@example.test").status_code == 404
    member.user.refresh_from_db()
    assert member.user.email == "original@example.test"
    client.force_login(UserFactory(is_staff=True, is_superuser=True))
    assert post("email", email="corrected@example.test").status_code == 302
    member.user.refresh_from_db()
    assert member.user.email == "corrected@example.test"
    link.refresh_from_db()
    other.refresh_from_db()
    assert link.is_expired and not other.is_expired
    client.logout()
    assert client.get(reverse("demo_access", args=[link.token])).status_code == 200
    assert "_auth_user_id" not in client.session
    assert client.get(reverse("demo_access", args=[other.token])).status_code == 302
    assert client.session["_auth_user_id"] == str(actor.pk)


def test_access_rechecked_after_opening_dialog(client, local_team, booking_profile):
    _, member, post = local_team
    school = booking_profile.school
    if isinstance(member, SchoolAdminMembership):
        url = reverse("school_settings", args=[school.slug]) + "?tab=team"
    else:
        url = reverse("scheduling:access", args=[school.slug])
    control = f'id="team-name-{member.pk}"'
    assert control in client.get(url).content.decode()
    other = SchoolFactory()
    SchoolAdminMembership.objects.create(school=other, user=member.user, role="viewer")
    assert_protected(member, post)
    html = client.get(url).content.decode()
    assert control not in html and "Contact support" in html
    assert other.slug not in html


def test_ops_reactivation_does_not_transfer_identity(client, local_team):
    actor, member, post = local_team
    other = SchoolFactory()
    paused = SchoolAdminMembership.objects.create(school=other, user=member.user, is_active=False)
    assert_protected(member, post)
    client.force_login(UserFactory(is_staff=True, is_superuser=True))
    url = reverse("ops_school_member_add", args=[other.slug])
    assert client.post(url, {"email": member.user.email}).status_code == 302
    paused.refresh_from_db()
    assert paused.is_active
    client.force_login(actor)
    assert_protected(member, post)


def test_admin_model_permissions_cannot_bypass_team_guard(client):
    school = SchoolFactory()
    owner, target = UserFactory(is_staff=True), UserFactory(is_staff=True)
    for user in (owner, target):
        SchoolAdminMembership.objects.create(school=school, user=user, role="owner")
    owner.user_permissions.add(*Permission.objects.filter(codename__in=["change_user", "add_user"]))
    client.force_login(owner)
    change = reverse("admin:auth_user_change", args=[target.pk])
    password = reverse("admin:auth_user_password_change", args=[target.pk])
    assert client.post(change, {"email": "replacement@example.test"}).status_code == 403
    ops = reverse("ops_user_detail", args=[target.pk])
    response = client.post(ops, {"username": target.username, "email": "replacement@example.test"})
    assert response.status_code == 302 and response.url.startswith("/login/")
    assert client.get(password).status_code == 403
    assert client.get(reverse("admin:auth_user_add")).status_code == 403
    target.refresh_from_db()
    assert target.email != "replacement@example.test"
    client.force_login(UserFactory(is_staff=True, is_superuser=True))
    assert client.get(change).status_code == 200
    assert client.get(password).status_code == 200


@pytest.mark.parametrize("action", ["role", "remove"])
def test_inactive_login_cannot_replace_last_owner(client, action):
    school = SchoolFactory()
    owner = UserFactory(is_staff=True)
    member = SchoolAdminMembership.objects.create(school=school, user=owner, role="owner")
    SchoolAdminMembership.objects.create(school=school, user=UserFactory(is_staff=True, is_active=False),
                                          role="owner")
    client.force_login(owner)
    url = reverse("school_team_" + action, args=[school.slug, member.pk])
    assert client.post(url, {"role": "viewer"}).status_code == 302
    member.refresh_from_db()
    assert member.is_active and member.role == "owner"


@pytest.mark.django_db(transaction=True)
def test_concurrent_owner_demotions_preserve_one_owner():
    school = SchoolFactory()
    requests = []
    for _ in range(2):
        owner = UserFactory(is_staff=True)
        member = SchoolAdminMembership.objects.create(school=school, user=owner, role="owner")
        client = Client()
        client.force_login(owner)
        requests.append((client, reverse("school_team_role", args=[school.slug, member.pk])))

    ready = Barrier(2, timeout=10)

    def step_down(pair):
        client, url = pair
        try:
            ready.wait()
            return client.post(url, {"role": "viewer"}).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(step_down, requests)) == [302, 302]
    assert school.admin_memberships.filter(is_active=True, role="owner").count() == 1
