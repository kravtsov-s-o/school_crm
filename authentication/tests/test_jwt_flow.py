import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from authentication.services import REFRESH_COOKIE, REFRESH_COOKIE_PATH

User = get_user_model()

PASSWORD = "Str0ng-Pass-9fj"


@pytest.fixture
def login_user(db):
    """A user with a usable password.

    The shared fixtures build users through ``objects.create()``, which stores
    an unusable password — fine for domain tests, useless for logging in."""
    return User.objects.create_user(
        username="login",
        email="login@mail.loc",
        password=PASSWORD,
    )


def _login(client, email=None, password=PASSWORD):
    return client.post(
        reverse("jwt-login"),
        {"email": email, "password": password},
    )


@pytest.mark.django_db
def test_login_returns_access_token(api_client, login_user):
    response = _login(api_client, login_user.email)
    assert response.status_code == 200
    assert response.data["access"]


@pytest.mark.django_db
def test_login_keeps_refresh_out_of_the_body(api_client, login_user):
    """The refresh token must never reach JavaScript: it goes into an httpOnly
    cookie scoped to the auth URLs, and the response body carries only access."""
    response = _login(api_client, login_user.email)
    assert "refresh" not in response.data

    cookie = response.cookies[REFRESH_COOKIE]
    assert cookie.value
    assert cookie["httponly"] is True
    assert cookie["path"] == REFRESH_COOKIE_PATH
    assert cookie["samesite"] == "Lax"


@pytest.mark.django_db
def test_login_rejects_wrong_password(api_client, login_user):
    response = _login(api_client, login_user.email, password="wrong-one")
    assert response.status_code == 401
    assert REFRESH_COOKIE not in response.cookies


@pytest.mark.django_db
def test_login_rejects_inactive_user(api_client, login_user):
    login_user.is_active = False
    login_user.save(update_fields=["is_active"])
    response = _login(api_client, login_user.email)
    assert response.status_code == 401


@pytest.mark.django_db
def test_login_is_throttled(api_client, login_user):
    """``login`` scope is 10/min. Guards password guessing, so it is worth a
    test: a wrong throttle scope name silently disables the limit."""
    for _ in range(10):
        _login(api_client, login_user.email, password="wrong-one")
    assert _login(api_client, login_user.email).status_code == 429


@pytest.mark.django_db
def test_access_token_authenticates_a_request(api_client, login_user):
    access = _login(api_client, login_user.email).data["access"]
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    response = api_client.get(reverse("account"))
    assert response.status_code == 200
    assert response.data["email"] == login_user.email


@pytest.mark.django_db
def test_protected_endpoint_rejects_anonymous(api_client):
    assert api_client.get(reverse("account")).status_code == 401


@pytest.mark.django_db
def test_refresh_without_cookie_is_unauthorized(api_client):
    response = api_client.post(reverse("jwt-refresh"))
    assert response.status_code == 401
    # An empty cookie in the response means "delete it" — otherwise the
    # client would loop forever on a refresh token that can never work
    assert response.cookies[REFRESH_COOKIE].value == ""


@pytest.mark.django_db
def test_refresh_issues_a_new_access_token(api_client, login_user):
    _login(api_client, login_user.email)
    response = api_client.post(reverse("jwt-refresh"))
    assert response.status_code == 200
    assert response.data["access"]
    assert "refresh" not in response.data


@pytest.mark.django_db
def test_refresh_rotates_the_cookie(api_client, login_user):
    first = _login(api_client, login_user.email).cookies[REFRESH_COOKIE].value
    second = api_client.post(reverse("jwt-refresh")).cookies[REFRESH_COOKIE].value
    assert second != first


@pytest.mark.django_db
def test_rotated_refresh_token_stops_working(api_client, login_user):
    """``BLACKLIST_AFTER_ROTATION`` is what makes a stolen refresh token
    worthless once the real client has used it."""
    stale = _login(api_client, login_user.email).cookies[REFRESH_COOKIE].value
    api_client.post(reverse("jwt-refresh"))

    api_client.cookies[REFRESH_COOKIE] = stale
    assert api_client.post(reverse("jwt-refresh")).status_code == 401


@pytest.mark.django_db
def test_logout_clears_the_cookie(api_client, login_user):
    _login(api_client, login_user.email)
    response = api_client.post(reverse("jwt-logout"))
    assert response.status_code == 204
    assert response.cookies[REFRESH_COOKIE].value == ""


@pytest.mark.django_db
def test_logout_blacklists_the_refresh_token(api_client, login_user):
    refresh = _login(api_client, login_user.email).cookies[REFRESH_COOKIE].value
    api_client.post(reverse("jwt-logout"))

    api_client.cookies[REFRESH_COOKIE] = refresh
    assert api_client.post(reverse("jwt-refresh")).status_code == 401


@pytest.mark.django_db
def test_logout_without_cookie_still_succeeds(api_client):
    """The SPA calls logout on every "log me out", including after the cookie
    has already expired. That must not turn into an error on screen."""
    assert api_client.post(reverse("jwt-logout")).status_code == 204
