import re

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from authentication.services import REFRESH_COOKIE

User = get_user_model()

OLD_PASSWORD = "Old-Pass-9fj"
NEW_PASSWORD = "New-Pass-7kd"

REQUEST_URL = "/api/auth/password-reset/"
CONFIRM_URL = "/api/auth/password-reset/confirm/"


@pytest.fixture
def reset_user(db):
    return User.objects.create_user(
        username="reset",
        email="reset@mail.loc",
        password=OLD_PASSWORD,
    )


def _link_parts(user):
    """The uid + token pair the email carries, built the same way the service
    builds it."""
    return {
        "uid": urlsafe_base64_encode(force_bytes(user.pk)),
        "token": default_token_generator.make_token(user),
    }


@pytest.mark.django_db
def test_request_sends_one_email(api_client, reset_user):
    response = api_client.post(REQUEST_URL, {"email": reset_user.email})
    assert response.status_code == 200
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [reset_user.email]


@pytest.mark.django_db
def test_emailed_link_actually_resets_the_password(api_client, reset_user):
    """End-to-end over the real link: parses the mail the service sent instead
    of rebuilding uid and token, so a broken link format fails here."""
    api_client.post(REQUEST_URL, {"email": reset_user.email})
    match = re.search(r"/reset_password/([^/\s]+)/(\S+)", mail.outbox[0].body)
    assert match, mail.outbox[0].body
    uid, token = match.groups()

    response = api_client.post(
        CONFIRM_URL,
        {"uid": uid, "token": token, "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 200

    reset_user.refresh_from_db()
    assert reset_user.check_password(NEW_PASSWORD)


@pytest.mark.django_db
def test_request_for_unknown_email_looks_the_same(api_client):
    """Anti-enumeration: an unregistered address must get the exact same answer
    as a registered one, and no mail must go out."""
    response = api_client.post(REQUEST_URL, {"email": "nobody@mail.loc"})
    assert response.status_code == 200
    assert mail.outbox == []


@pytest.mark.django_db
def test_request_for_inactive_user_sends_nothing(api_client, reset_user):
    reset_user.is_active = False
    reset_user.save(update_fields=["is_active"])
    response = api_client.post(REQUEST_URL, {"email": reset_user.email})
    assert response.status_code == 200
    assert mail.outbox == []


@pytest.mark.django_db
def test_request_rejects_a_malformed_email(api_client):
    response = api_client.post(REQUEST_URL, {"email": "not-an-email"})
    assert response.status_code == 400
    assert mail.outbox == []


@pytest.mark.django_db
def test_request_is_throttled(api_client, reset_user):
    """``password_reset`` scope is 5/hour — without it the endpoint is a free
    mail cannon pointed at any address."""
    for _ in range(5):
        api_client.post(REQUEST_URL, {"email": reset_user.email})
    response = api_client.post(REQUEST_URL, {"email": reset_user.email})
    assert response.status_code == 429


@pytest.mark.django_db
def test_confirm_rejects_a_wrong_token(api_client, reset_user):
    parts = _link_parts(reset_user)
    response = api_client.post(
        CONFIRM_URL,
        {"uid": parts["uid"], "token": "nonsense", "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 400
    assert "token" in response.data
    reset_user.refresh_from_db()
    assert reset_user.check_password(OLD_PASSWORD)


@pytest.mark.django_db
def test_confirm_rejects_a_broken_uid(api_client, reset_user):
    parts = _link_parts(reset_user)
    response = api_client.post(
        CONFIRM_URL,
        {"uid": "!!!", "token": parts["token"], "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 400
    assert "uid" in response.data


@pytest.mark.django_db
def test_confirm_rejects_an_unknown_user(api_client, reset_user):
    parts = _link_parts(reset_user)
    response = api_client.post(
        CONFIRM_URL,
        {
            "uid": urlsafe_base64_encode(force_bytes(reset_user.pk + 1000)),
            "token": parts["token"],
            "new_password": NEW_PASSWORD,
        },
    )
    assert response.status_code == 400
    assert "uid" in response.data


@pytest.mark.django_db
def test_confirm_rejects_an_inactive_user(api_client, reset_user):
    parts = _link_parts(reset_user)
    reset_user.is_active = False
    reset_user.save(update_fields=["is_active"])

    response = api_client.post(CONFIRM_URL, {**parts, "new_password": NEW_PASSWORD})
    assert response.status_code == 400


@pytest.mark.django_db
@pytest.mark.parametrize("weak", ["short", "12345678", "password"])
def test_confirm_rejects_a_weak_password(api_client, reset_user, weak):
    response = api_client.post(CONFIRM_URL, {**_link_parts(reset_user), "new_password": weak})
    assert response.status_code == 400
    assert "new_password" in response.data
    reset_user.refresh_from_db()
    assert reset_user.check_password(OLD_PASSWORD)


@pytest.mark.django_db
def test_confirm_token_is_single_use(api_client, reset_user):
    """Changing the password changes the hash the token is derived from, so the
    same link cannot be replayed."""
    parts = _link_parts(reset_user)
    first = api_client.post(CONFIRM_URL, {**parts, "new_password": NEW_PASSWORD})
    assert first.status_code == 200

    second = api_client.post(CONFIRM_URL, {**parts, "new_password": "Third-Pass-2xq"})
    assert second.status_code == 400


@pytest.mark.django_db
def test_confirm_revokes_existing_sessions(api_client, reset_user):
    """A reset is the one thing a locked-out owner can do, so every refresh
    token issued before it has to die with it."""
    api_client.post(reverse("jwt-login"), {"email": reset_user.email, "password": OLD_PASSWORD})
    refresh = api_client.cookies[REFRESH_COOKIE].value

    api_client.post(CONFIRM_URL, {**_link_parts(reset_user), "new_password": NEW_PASSWORD})

    api_client.cookies[REFRESH_COOKIE] = refresh
    assert api_client.post(reverse("jwt-refresh")).status_code == 401


@pytest.mark.django_db
def test_confirm_invalidates_issued_access_tokens(api_client, reset_user):
    """``CHECK_REVOKE_TOKEN`` ties the access token to the password hash. Without
    it a stolen token would keep working for its full lifetime after a reset."""
    access = api_client.post(
        reverse("jwt-login"),
        {"email": reset_user.email, "password": OLD_PASSWORD},
    ).data["access"]

    api_client.post(CONFIRM_URL, {**_link_parts(reset_user), "new_password": NEW_PASSWORD})

    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    assert api_client.get(reverse("account")).status_code == 401
