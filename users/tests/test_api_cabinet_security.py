import re

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse

from authentication.services import REFRESH_COOKIE

User = get_user_model()

OLD_PASSWORD = "Old-Pass-9fj"
NEW_PASSWORD = "New-Pass-7kd"

CHANGE_PASSWORD_URL = reverse("change_password")
CHANGE_EMAIL_URL = reverse("change-email")
CHANGE_EMAIL_CONFIRM_URL = reverse("change-email-confirm")
LOGIN_URL = reverse("jwt-login")
REFRESH_URL = reverse("jwt-refresh")


@pytest.fixture
def owner(db):
    """A user with a usable password — both flows ask for the current one."""
    return User.objects.create_user(
        username="owner",
        email="owner@mail.loc",
        password=OLD_PASSWORD,
    )


# --- change password ---------------------------------------------------------

@pytest.mark.django_db
def test_change_password_rejects_a_wrong_current_password(auth_client, owner):
    response = auth_client(owner).post(
        CHANGE_PASSWORD_URL,
        {"old_password": "not-it", "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 400
    assert "old_password" in response.data

    owner.refresh_from_db()
    assert owner.check_password(OLD_PASSWORD)


@pytest.mark.django_db
def test_change_password_rejects_a_weak_new_password(auth_client, owner):
    response = auth_client(owner).post(
        CHANGE_PASSWORD_URL,
        {"old_password": OLD_PASSWORD, "new_password": "12345678"},
    )
    assert response.status_code == 400
    assert "new_password" in response.data

    owner.refresh_from_db()
    assert owner.check_password(OLD_PASSWORD)


@pytest.mark.django_db
def test_change_password_applies_the_new_password(auth_client, owner):
    response = auth_client(owner).post(
        CHANGE_PASSWORD_URL,
        {"old_password": OLD_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 200

    owner.refresh_from_db()
    assert owner.check_password(NEW_PASSWORD)


@pytest.mark.django_db
def test_change_password_keeps_this_device_signed_in(api_client, owner):
    """Revoking every session is right, but the device that did it must not be
    logged out: it gets a fresh pair back, and the access token has to work."""
    access = api_client.post(
        LOGIN_URL, {"email": owner.email, "password": OLD_PASSWORD},
    ).data["access"]
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    stale_refresh = api_client.cookies[REFRESH_COOKIE].value

    response = api_client.post(
        CHANGE_PASSWORD_URL,
        {"old_password": OLD_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 200
    assert response.data["access"]
    assert api_client.cookies[REFRESH_COOKIE].value != stale_refresh

    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
    assert api_client.get(reverse("account")).status_code == 200


@pytest.mark.django_db
def test_change_password_revokes_the_other_sessions(api_client, owner):
    access = api_client.post(
        LOGIN_URL, {"email": owner.email, "password": OLD_PASSWORD},
    ).data["access"]
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    stale_refresh = api_client.cookies[REFRESH_COOKIE].value

    api_client.post(
        CHANGE_PASSWORD_URL,
        {"old_password": OLD_PASSWORD, "new_password": NEW_PASSWORD},
    )

    api_client.cookies[REFRESH_COOKIE] = stale_refresh
    assert api_client.post(REFRESH_URL).status_code == 401


@pytest.mark.django_db
def test_change_password_requires_authentication(api_client, owner):
    response = api_client.post(
        CHANGE_PASSWORD_URL,
        {"old_password": OLD_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 401


@pytest.mark.django_db
def test_change_password_is_throttled(auth_client, owner):
    """``account_security`` scope is 10/hour. The endpoint verifies the current
    password, so without a limit it is an oracle for guessing it."""
    client = auth_client(owner)
    payload = {"old_password": "not-it", "new_password": NEW_PASSWORD}
    for _ in range(10):
        client.post(CHANGE_PASSWORD_URL, payload)
    assert client.post(CHANGE_PASSWORD_URL, payload).status_code == 429


# --- change email ------------------------------------------------------------

def _confirm_token():
    match = re.search(r"/confirm-email/(\S+)", mail.outbox[0].body)
    assert match, mail.outbox[0].body
    return match.group(1)


@pytest.mark.django_db
def test_change_email_rejects_a_wrong_password(auth_client, owner):
    response = auth_client(owner).post(
        CHANGE_EMAIL_URL,
        {"email": "new@mail.loc", "password": "not-it"},
    )
    assert response.status_code == 400
    assert "password" in response.data
    assert mail.outbox == []


@pytest.mark.django_db
def test_change_email_rejects_an_address_in_use(auth_client, owner, make_user):
    taken = make_user()
    response = auth_client(owner).post(
        CHANGE_EMAIL_URL,
        {"email": taken.email, "password": OLD_PASSWORD},
    )
    assert response.status_code == 400
    assert "email" in response.data
    assert mail.outbox == []


@pytest.mark.django_db
def test_change_email_rejects_the_current_address(auth_client, owner):
    response = auth_client(owner).post(
        CHANGE_EMAIL_URL,
        {"email": owner.email, "password": OLD_PASSWORD},
    )
    assert response.status_code == 400
    assert "email" in response.data


@pytest.mark.django_db
def test_change_email_mails_the_new_address_and_waits(auth_client, owner):
    """Nothing changes until the new address is confirmed — otherwise a typo
    locks the owner out of their own account."""
    response = auth_client(owner).post(
        CHANGE_EMAIL_URL,
        {"email": "new@mail.loc", "password": OLD_PASSWORD},
    )
    assert response.status_code == 200
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ["new@mail.loc"]

    owner.refresh_from_db()
    assert owner.email == "owner@mail.loc"


@pytest.mark.django_db
def test_change_email_confirm_applies_the_new_address(auth_client, api_client, owner):
    auth_client(owner).post(
        CHANGE_EMAIL_URL,
        {"email": "new@mail.loc", "password": OLD_PASSWORD},
    )

    # The link is opened from the mailbox, so the confirm call carries no token
    response = api_client.post(CHANGE_EMAIL_CONFIRM_URL, {"token": _confirm_token()})
    assert response.status_code == 200

    owner.refresh_from_db()
    assert owner.email == "new@mail.loc"


@pytest.mark.django_db
def test_change_email_confirm_rejects_a_bad_token(api_client, owner):
    response = api_client.post(CHANGE_EMAIL_CONFIRM_URL, {"token": "nonsense"})
    assert response.status_code == 400
    assert "token" in response.data


@pytest.mark.django_db
def test_change_email_confirm_rejects_an_address_taken_meanwhile(
    auth_client, api_client, owner, make_user,
):
    """The address was free when the link was issued and taken by the time it
    was opened. The check has to run at confirm time, not only at request time."""
    auth_client(owner).post(
        CHANGE_EMAIL_URL,
        {"email": "new@mail.loc", "password": OLD_PASSWORD},
    )
    token = _confirm_token()
    make_user(username="faster", email="new@mail.loc")

    response = api_client.post(CHANGE_EMAIL_CONFIRM_URL, {"token": token})
    assert response.status_code == 400
    assert "email" in response.data

    owner.refresh_from_db()
    assert owner.email == "owner@mail.loc"


@pytest.mark.django_db
def test_change_email_confirm_rejects_a_deactivated_user(auth_client, api_client, owner):
    auth_client(owner).post(
        CHANGE_EMAIL_URL,
        {"email": "new@mail.loc", "password": OLD_PASSWORD},
    )
    token = _confirm_token()
    owner.is_active = False
    owner.save(update_fields=["is_active"])

    response = api_client.post(CHANGE_EMAIL_CONFIRM_URL, {"token": token})
    assert response.status_code == 400


@pytest.mark.django_db
def test_change_email_requires_authentication(api_client):
    response = api_client.post(
        CHANGE_EMAIL_URL,
        {"email": "new@mail.loc", "password": OLD_PASSWORD},
    )
    assert response.status_code == 401
