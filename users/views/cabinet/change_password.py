from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from authentication.services import revoke_user_tokens, set_refresh_cookie
from users.serializers.cabinet.change_password import (
    ChangePasswordResponseSerializer,
    ChangePasswordSerializer,
)


@extend_schema(tags=["Cabinet"], request=ChangePasswordSerializer,
               responses={200: ChangePasswordResponseSerializer})
class ChangePasswordView(APIView):
    """Change the signed-in user's password (requires the current password).
    Every other session is revoked; this device gets a fresh token pair back so
    it stays signed in."""

    throttle_scope = "account_security"

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data,
                                              context={'request': request})
        serializer.is_valid(raise_exception=True)

        user = request.user
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])

        # Order matters: kill the old sessions first, mint this device's pair after
        revoke_user_tokens(user)
        refresh = RefreshToken.for_user(user)

        response = Response(
            {"detail": "Password changed successfully", "access": str(refresh.access_token)},
            status=status.HTTP_200_OK,
        )
        set_refresh_cookie(response, str(refresh))
        return response
