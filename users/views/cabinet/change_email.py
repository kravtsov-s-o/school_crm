from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from users.serializers.cabinet.change_email import (
    ChangeEmailConfirmSerializer,
    ChangeEmailSerializer,
)

User = get_user_model()

EMAIL_CHANGE_SALT = "change-email"
EMAIL_CHANGE_MAX_AGE = 60 * 60 * 24   # 24 hours


@extend_schema(tags=["Cabinet"], request=ChangeEmailSerializer, responses={200: None})
class ChangeEmailView(APIView):
    """Request an email change — sends a confirmation link to the new address."""

    permission_classes = (IsAuthenticated,)
    throttle_scope = "account_security"

    def post(self, request):
        serializer = ChangeEmailSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)

        user = request.user
        new_email = serializer.validated_data["email"]

        token = signing.dumps(
            {"uid": user.pk, "email": new_email},
            salt=EMAIL_CHANGE_SALT,
        )
        link = f"{settings.FRONTEND_URL}/confirm-email/{token}"
        send_mail(
            _("Confirm your new email"),
            f"Confirm link: {link}",
            None,
            [new_email],
        )

        return Response(
            {"detail": _("Confirmation link sent to the new email.")},
            status=status.HTTP_200_OK,
        )


@extend_schema(tags=["Cabinet"], request=ChangeEmailConfirmSerializer, responses={200: None})
class ChangeEmailConfirmView(APIView):
    """Confirm an email change via the signed token sent to the new address."""
    permission_classes = (AllowAny,)
    throttle_scope = "account_security"

    def post(self, request):
        token = request.data.get("token", "")
        try:
            data = signing.loads(
                token, salt=EMAIL_CHANGE_SALT, max_age=EMAIL_CHANGE_MAX_AGE
            )
        except signing.BadSignature:
            raise serializers.ValidationError(
                {"token": _("Invalid or expired link.")}
            ) from None

        try:
            user = User.objects.get(pk=data["uid"], is_active=True)
        except User.DoesNotExist:
            raise serializers.ValidationError(
                {"token": _("Invalid or expired link.")}
            ) from None

        new_email = data["email"]
        if User.objects.filter(email__iexact=new_email).exclude(pk=user.pk).exists():
            raise serializers.ValidationError(
                {"email": _("This email is already in use.")}
            )

        try:
            with transaction.atomic():
                user.email = new_email
                user.save(update_fields=["email"])
        except IntegrityError:
            raise serializers.ValidationError(
                {"email": _("This email is already in use.")}
            ) from None

        return Response(
            {"detail": _("Email successfully changed.")},
            status=status.HTTP_200_OK,
        )
