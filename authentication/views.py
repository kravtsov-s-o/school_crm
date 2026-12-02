from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.views import (
    TokenBlacklistView,
    TokenObtainPairView,
    TokenRefreshView,
)

from authentication.serializers import (
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
)
from authentication.services import send_set_password_email

REFRESH_COOKIE = "refresh_token"
REFRESH_COOKIE_PATH = "/api/auth/"

User = get_user_model()


@extend_schema(request=PasswordResetRequestSerializer, responses={200: None}, tags=["Auth"])
class PasswordResetRequestView(APIView):
    """Start a password reset — email a reset link to the address. Always returns
    200 and never reveals whether the email is registered (anti-enumeration)."""

    permission_classes = (AllowAny,)

    def post(self, request, *args, **kwargs):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = (User.objects
                .filter(email=serializer.validated_data["email"], is_active=True)
                .first())
        if user is not None:
            send_set_password_email(user, "Password reset")
        return Response(status=status.HTTP_200_OK)


@extend_schema(request=PasswordResetConfirmSerializer, responses={200: None}, tags=["Auth"])
class PasswordResetConfirmView(APIView):
    """Complete a password reset — validate uid + token and set the new password."""

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        try:
            uid = force_str(urlsafe_base64_decode(d["uid"]))
            user = User.objects.get(pk=uid, is_active=True)
        except (User.DoesNotExist, ValueError, TypeError, OverflowError):
            raise serializers.ValidationError({"uid": "Invalid reset link."}) from None

        if not default_token_generator.check_token(user, d["token"]):
            raise serializers.ValidationError({"token": "Invalid or expired reset link."})

        user.set_password(d["new_password"])
        user.save(update_fields=["password"])
        return Response(status=status.HTTP_200_OK)


def set_refresh_cookie(response, refresh):
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        httponly=True,
        secure=not settings.DEBUG,
        samesite="Lax",
        path=REFRESH_COOKIE_PATH,
    )


class CookieTokenObtainPairView(TokenObtainPairView):
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200:
            set_refresh_cookie(response, response.data.pop("refresh"))
            response.data = response.data  # пересобираем тело без refresh
        return response


def _unauthorized(detail):
    """401 and deletion of the stale cookie,
    to prevent the client from getting stuck in a loop with it."""
    response = Response({"detail": detail}, status=401)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
    return response


class CookieTokenRefreshView(TokenRefreshView):
    def post(self, request, *args, **kwargs):
        refresh = request.COOKIES.get(REFRESH_COOKIE)
        if not refresh:
            return _unauthorized("No refresh cookie")
        serializer = self.get_serializer(data={"refresh": refresh})
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as e:
            return _unauthorized(str(e))
        data = serializer.validated_data
        response = Response({"access": data["access"]})
        if "refresh" in data:
            set_refresh_cookie(response, data["refresh"])
        return response


class CookieTokenBlacklistView(TokenBlacklistView):
    def post(self, request, *args, **kwargs):
        refresh = request.COOKIES.get(REFRESH_COOKIE)
        if refresh:
            serializer = self.get_serializer(data={"refresh": refresh})
            try:
                serializer.is_valid(raise_exception=True)
            except TokenError:
                pass
        response = Response(status=204)
        response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
        return response
