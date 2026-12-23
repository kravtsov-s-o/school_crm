import pytest
from django.contrib.auth.models import Group
from django.urls import reverse

from authentication.services import REFRESH_COOKIE
from users.models import User

LIST_URL = reverse("user-list")

NEW_PASSWORD = "New-Pass-7kd"


def _detail(pk):
    return reverse("user-detail", args=[pk])


def _set_password(pk):
    return f"{_detail(pk)}set-password/"


def _payload(**overrides):
    return {
        "username": "fresh",
        "email": "fresh@mail.loc",
        "password": NEW_PASSWORD,
        "timezone": "Europe/Kyiv",
        "groups": [],
        **overrides,
    }


# --- who gets in at all -------------------------------------------------------

@pytest.mark.django_db
def test_admin_users_rejects_anonymous(api_client):
    assert api_client.get(LIST_URL).status_code == 401


@pytest.mark.django_db
def test_admin_users_rejects_a_non_staff_user(auth_client, user):
    assert auth_client(user).get(LIST_URL).status_code == 403


@pytest.mark.django_db
def test_admin_users_rejects_a_student_with_no_rights(auth_client, student_user):
    assert auth_client(student_user).get(LIST_URL).status_code == 403


@pytest.mark.django_db
def test_reading_requires_the_view_right(auth_client, make_staff):
    """Plain ``DjangoModelPermissions`` leaves GET unchecked, which would let
    any staff member read every admin endpoint. ``DjangoModelPermissionsWithView``
    exists for exactly this case, so it needs a test."""
    staff = make_staff()
    assert auth_client(staff).get(LIST_URL).status_code == 403


@pytest.mark.django_db
def test_reading_works_with_the_view_right(auth_client, make_staff):
    staff = make_staff("users.view_user")
    assert auth_client(staff).get(LIST_URL).status_code == 200


@pytest.mark.django_db
def test_options_stays_open_without_the_view_right(auth_client, make_staff):
    """Documented carve-out: the SPA reads choice lists from OPTIONS before a
    form is filled in, so OPTIONS is deliberately not behind ``view_*``."""
    staff = make_staff()
    assert auth_client(staff).options(LIST_URL).status_code == 200


# --- write rights --------------------------------------------------------------

@pytest.mark.django_db
def test_creating_requires_the_add_right(auth_client, make_staff):
    staff = make_staff("users.view_user")
    response = auth_client(staff).post(LIST_URL, _payload(), format="json")
    assert response.status_code == 403
    assert not User.objects.filter(email="fresh@mail.loc").exists()


@pytest.mark.django_db
def test_creating_stores_a_hashed_password(auth_client, make_staff):
    staff = make_staff("users.view_user", "users.add_user")
    response = auth_client(staff).post(LIST_URL, _payload(), format="json")
    assert response.status_code == 201

    created = User.objects.get(email="fresh@mail.loc")
    assert created.password != NEW_PASSWORD
    assert created.check_password(NEW_PASSWORD)


@pytest.mark.django_db
def test_creating_assigns_the_groups(auth_client, make_staff):
    staff = make_staff("users.view_user", "users.add_user")
    group = Group.objects.create(name="Managers")

    response = auth_client(staff).post(
        LIST_URL, _payload(groups=[group.pk]), format="json",
    )
    assert response.status_code == 201
    assert list(User.objects.get(email="fresh@mail.loc").groups.all()) == [group]


@pytest.mark.django_db
def test_creating_rejects_a_weak_password(auth_client, make_staff):
    staff = make_staff("users.view_user", "users.add_user")
    response = auth_client(staff).post(
        LIST_URL, _payload(password="12345678"), format="json",
    )
    assert response.status_code == 400
    assert "password" in response.data


@pytest.mark.django_db
def test_updating_requires_the_change_right(auth_client, make_staff, user):
    staff = make_staff("users.view_user")
    response = auth_client(staff).patch(_detail(user.pk), {"first_name": "Ada"})
    assert response.status_code == 403

    user.refresh_from_db()
    assert user.first_name == ""


@pytest.mark.django_db
def test_updating_works_with_the_change_right(auth_client, make_staff, user):
    staff = make_staff("users.view_user", "users.change_user")
    response = auth_client(staff).patch(_detail(user.pk), {"first_name": "Ada"})
    assert response.status_code == 200

    user.refresh_from_db()
    assert user.first_name == "Ada"


@pytest.mark.django_db
def test_deleting_requires_the_delete_right(auth_client, make_staff, user):
    staff = make_staff("users.view_user")
    assert auth_client(staff).delete(_detail(user.pk)).status_code == 403


@pytest.mark.django_db
def test_deleting_only_deactivates(auth_client, make_staff, user):
    """``User.delete`` is a soft delete: the row has to survive, because
    lessons and transactions point at it."""
    staff = make_staff("users.view_user", "users.delete_user")
    assert auth_client(staff).delete(_detail(user.pk)).status_code == 204

    user.refresh_from_db()
    assert user.is_active is False


# --- admin set-password ---------------------------------------------------------

@pytest.mark.django_db
def test_set_password_is_not_covered_by_the_add_right(auth_client, make_staff, user):
    """The whole reason ``CanChangeUser`` exists: this is a POST, and
    ``DjangoModelPermissions`` maps POST to ``add``. Without the explicit right,
    a staff member allowed only to create users could reset anyone's password."""
    staff = make_staff("users.view_user", "users.add_user")
    response = auth_client(staff).post(_set_password(user.pk), {"password": NEW_PASSWORD})
    assert response.status_code == 403

    user.refresh_from_db()
    assert not user.check_password(NEW_PASSWORD)


@pytest.mark.django_db
def test_set_password_works_with_the_change_right(auth_client, make_staff, user):
    staff = make_staff("users.change_user")
    response = auth_client(staff).post(_set_password(user.pk), {"password": NEW_PASSWORD})
    assert response.status_code == 200

    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)


@pytest.mark.django_db
def test_set_password_revokes_the_targets_sessions(api_client, auth_client, make_staff):
    """An admin reset is also the answer to "my account was stolen", so the
    thief's refresh token has to stop working."""
    victim = User.objects.create_user(
        username="victim", email="victim@mail.loc", password="Old-Pass-9fj",
    )
    api_client.post(reverse("jwt-login"), {"email": victim.email, "password": "Old-Pass-9fj"})
    stolen = api_client.cookies[REFRESH_COOKIE].value

    staff = make_staff("users.change_user")
    auth_client(staff).post(_set_password(victim.pk), {"password": NEW_PASSWORD})

    api_client.cookies[REFRESH_COOKIE] = stolen
    assert api_client.post(reverse("jwt-refresh")).status_code == 401


@pytest.mark.django_db
def test_set_password_rejects_a_weak_password(auth_client, make_staff, user):
    staff = make_staff("users.change_user")
    response = auth_client(staff).post(_set_password(user.pk), {"password": "12345678"})
    assert response.status_code == 400
    assert "password" in response.data


@pytest.mark.django_db
def test_set_password_on_a_superuser_needs_a_superuser(auth_client, make_staff, make_user):
    target = make_user(is_staff=True, is_superuser=True)
    staff = make_staff("users.change_user")

    response = auth_client(staff).post(_set_password(target.pk), {"password": NEW_PASSWORD})
    assert response.status_code == 403

    target.refresh_from_db()
    assert not target.check_password(NEW_PASSWORD)


@pytest.mark.django_db
def test_a_superuser_can_reset_another_superuser(auth_client, make_staff, make_user):
    target = make_user(is_staff=True, is_superuser=True)
    root = make_staff(superuser=True)

    response = auth_client(root).post(_set_password(target.pk), {"password": NEW_PASSWORD})
    assert response.status_code == 200

    target.refresh_from_db()
    assert target.check_password(NEW_PASSWORD)


@pytest.mark.django_db
def test_set_password_rejects_a_non_staff_user(auth_client, user, make_user):
    target = make_user()
    assert auth_client(user).post(
        _set_password(target.pk), {"password": NEW_PASSWORD},
    ).status_code == 403


# --- superuser is a superuser's own gift -------------------------------------


@pytest.mark.django_db
def test_change_user_cannot_promote_itself(auth_client, make_staff):
    """The worst shape of the hole this closes: one PATCH on one's own row.
    ``change_user`` is a right an office manager may hold to fix names and
    emails, and the Django admin is open to superusers alone — so without the
    guard that right is a single request away from the raw database."""
    staff = make_staff("users.view_user", "users.change_user")

    response = auth_client(staff).patch(
        _detail(staff.pk), {"is_superuser": True}, format="json",
    )
    assert response.status_code == 400
    assert "is_superuser" in response.data

    staff.refresh_from_db()
    assert staff.is_superuser is False


@pytest.mark.django_db
def test_change_user_cannot_promote_somebody_else(auth_client, make_staff, user):
    staff = make_staff("users.view_user", "users.change_user")

    response = auth_client(staff).patch(
        _detail(user.pk), {"is_superuser": True}, format="json",
    )
    assert response.status_code == 400

    user.refresh_from_db()
    assert user.is_superuser is False


@pytest.mark.django_db
def test_add_user_cannot_mint_a_superuser(auth_client, make_staff):
    """Creating one is the same escalation with an extra step: the account
    would be theirs to sign in as."""
    staff = make_staff("users.view_user", "users.add_user")

    response = auth_client(staff).post(
        LIST_URL, _payload(is_superuser=True), format="json",
    )
    assert response.status_code == 400
    assert "is_superuser" in response.data
    assert not User.objects.filter(email="fresh@mail.loc").exists()


@pytest.mark.django_db
def test_change_user_cannot_demote_a_superuser(auth_client, make_staff, make_user):
    """Revoking is guarded too, and not for symmetry: the Django admin is the
    only way back in once there is no superuser left, so being able to strip
    the flag is being able to lock the school out of it."""
    root = make_user(is_staff=True, is_superuser=True)
    staff = make_staff("users.view_user", "users.change_user")

    response = auth_client(staff).patch(
        _detail(root.pk), {"is_superuser": False}, format="json",
    )
    assert response.status_code == 400

    root.refresh_from_db()
    assert root.is_superuser is True


@pytest.mark.django_db
def test_an_ordinary_save_still_goes_through(auth_client, make_staff, user):
    """The form posts ``is_superuser`` on every save — the switch is hidden
    from non-superusers, not removed from the payload. An unchanged value has
    to pass, or the guard would block every edit of every user."""
    staff = make_staff("users.view_user", "users.change_user")

    response = auth_client(staff).patch(
        _detail(user.pk), {"first_name": "Renamed", "is_superuser": False}, format="json",
    )
    assert response.status_code == 200

    user.refresh_from_db()
    assert user.first_name == "Renamed"


@pytest.mark.django_db
def test_a_superuser_can_grant_superuser(auth_client, make_staff, user):
    root = make_staff(superuser=True)

    response = auth_client(root).patch(
        _detail(user.pk), {"is_superuser": True}, format="json",
    )
    assert response.status_code == 200

    user.refresh_from_db()
    assert user.is_superuser is True


@pytest.mark.django_db
def test_a_superuser_can_create_a_superuser(auth_client, make_staff):
    root = make_staff(superuser=True)

    response = auth_client(root).post(
        LIST_URL, _payload(is_superuser=True), format="json",
    )
    assert response.status_code == 201
    assert User.objects.get(email="fresh@mail.loc").is_superuser is True


@pytest.mark.django_db
def test_a_superuser_can_step_down(auth_client, make_staff):
    """Not a hole: a superuser giving up their own flag is their decision, and
    refusing it would be a guard the holder cannot get out of."""
    root = make_staff(superuser=True)

    response = auth_client(root).patch(
        _detail(root.pk), {"is_superuser": False}, format="json",
    )
    assert response.status_code == 200

    root.refresh_from_db()
    assert root.is_superuser is False
