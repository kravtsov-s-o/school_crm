import io
import os

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

ACCOUNT_URL = reverse("account")
AVATAR_URL = reverse("account-avatar")


def _png(size=(10, 10), name="avatar.png", fmt="PNG", content_type="image/png"):
    buffer = io.BytesIO()
    Image.new("RGB", size, "red").save(buffer, format=fmt)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=content_type)


def _noise_png(side=900):
    """An uncompressible PNG, for the size limit."""
    image = Image.frombytes("RGB", (side, side), os.urandom(side * side * 3))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return SimpleUploadedFile("avatar.png", buffer.getvalue(), content_type="image/png")


@pytest.fixture
def media_root(settings, tmp_path):
    """Uploads must not land in the project's own media/ directory."""
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


@pytest.mark.django_db
def test_account_returns_the_signed_in_user(auth_client, user):
    response = auth_client(user).get(ACCOUNT_URL)
    assert response.status_code == 200
    assert response.data["id"] == user.pk
    assert response.data["email"] == user.email


@pytest.mark.django_db
def test_account_lists_the_users_permissions(auth_client, make_staff):
    """The SPA hides whole routes based on this list, so it has to be the real
    set of rights and not an empty default."""
    staff = make_staff("users.view_user")
    response = auth_client(staff).get(ACCOUNT_URL)
    assert "users.view_user" in response.data["permissions"]


@pytest.mark.django_db
def test_account_updates_personal_fields(auth_client, user):
    response = auth_client(user).patch(
        ACCOUNT_URL,
        {"first_name": "Ada", "timezone": "Europe/Kyiv"},
    )
    assert response.status_code == 200

    user.refresh_from_db()
    assert user.first_name == "Ada"
    assert str(user.timezone) == "Europe/Kyiv"


@pytest.mark.django_db
def test_account_cannot_change_its_own_email(auth_client, user):
    """Email changes go through the confirmation flow; here the field is
    read-only, so the value must be ignored rather than applied."""
    before = user.email
    response = auth_client(user).patch(ACCOUNT_URL, {"email": "hijack@mail.loc"})
    assert response.status_code == 200

    user.refresh_from_db()
    assert user.email == before


@pytest.mark.django_db
@pytest.mark.parametrize("flag", ["is_staff", "is_superuser", "is_teacher", "is_student"])
def test_account_cannot_grant_itself_a_role(auth_client, user, flag):
    """Privilege escalation in one PATCH. The flags are read-only on purpose —
    this test is the reason to keep them there."""
    response = auth_client(user).patch(ACCOUNT_URL, {flag: True})
    assert response.status_code == 200

    user.refresh_from_db()
    assert getattr(user, flag) is False


@pytest.mark.django_db
def test_account_rejects_a_phone_taken_by_someone_else(auth_client, user, make_user):
    phone = "+380501234567"
    make_user(phone=phone)

    response = auth_client(user).patch(ACCOUNT_URL, {"phone": phone})
    assert response.status_code == 400
    assert "phone" in response.data


@pytest.mark.django_db
def test_avatar_upload_is_stored(auth_client, user, media_root):
    response = auth_client(user).put(AVATAR_URL, {"avatar": _png()}, format="multipart")
    assert response.status_code == 200

    user.refresh_from_db()
    assert user.avatar.name


@pytest.mark.django_db
def test_avatar_rejects_a_non_image(auth_client, user, media_root):
    junk = SimpleUploadedFile("avatar.png", b"not an image at all", content_type="image/png")
    response = auth_client(user).put(AVATAR_URL, {"avatar": junk}, format="multipart")
    assert response.status_code == 400

    user.refresh_from_db()
    assert not user.avatar.name


@pytest.mark.django_db
def test_avatar_rejects_a_disallowed_extension(auth_client, user, media_root):
    gif = _png(name="avatar.gif", fmt="GIF", content_type="image/gif")
    response = auth_client(user).put(AVATAR_URL, {"avatar": gif}, format="multipart")
    assert response.status_code == 400


@pytest.mark.django_db
def test_avatar_rejects_a_file_over_two_megabytes(auth_client, user, media_root):
    """Random noise does not compress, so this is a genuinely valid PNG that is
    simply too big: it reaches the size validator instead of failing earlier on
    the extension or the image sniffing."""
    big = _noise_png()
    assert big.size > 2 * 1024 * 1024

    response = auth_client(user).put(AVATAR_URL, {"avatar": big}, format="multipart")
    assert response.status_code == 400
    assert "MB" in str(response.data["avatar"])


@pytest.mark.django_db
def test_avatar_delete_clears_the_field(auth_client, user, media_root):
    client = auth_client(user)
    client.put(AVATAR_URL, {"avatar": _png()}, format="multipart")

    assert client.delete(AVATAR_URL).status_code == 204
    user.refresh_from_db()
    assert not user.avatar.name


@pytest.mark.django_db
def test_avatar_delete_without_an_avatar_is_not_an_error(auth_client, user, media_root):
    """The SPA shows the same remove button whether or not a picture is set."""
    assert auth_client(user).delete(AVATAR_URL).status_code == 204
