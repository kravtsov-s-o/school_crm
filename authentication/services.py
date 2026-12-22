from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

User = get_user_model()


REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_PATH = "/api/auth/"


def send_set_password_email(user: User, subject: str) -> None:
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    link = f"{settings.FRONTEND_URL}/reset_password/{uid}/{token}"
    send_mail(subject, f"Reset link: {link}", None, [user.email])


def set_refresh_cookie(response, refresh) -> None:
    """Put the refresh token into its httpOnly cookie, scoped to the auth URLs."""
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        httponly=True,
        secure=not settings.DEBUG,
        samesite="Lax",
        path=REFRESH_COOKIE_PATH,
    )


def revoke_user_tokens(user: User) -> None:
    """Blacklist every outstanding refresh token of the user.

    ``CHECK_REVOKE_TOKEN`` only guards the access token, so without this an old
    device keeps refreshing successfully and then fails on every API call. With
    the refresh blacklisted it gets a clean 401 from the refresh endpoint, which
    is the path the SPA already handles by logging out."""
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)
