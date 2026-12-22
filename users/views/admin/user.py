from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from authentication.services import revoke_user_tokens
from core.permissions import CanChangeUser, DjangoModelPermissionsWithView
from users.models import User
from users.serializers.admin.user import (
    UserAdminCreateSerializer,
    UserAdminListSerializer,
    UserAdminSerializer,
    UserAdminSetPasswordSerializer,
)


@extend_schema(tags=["Admin: Users"])
class UserAdminViewSet(viewsets.ModelViewSet):
    """Admin CRUD for ``User`` accounts. Gated by ``IsAdminUser`` +
    ``DjangoModelPermissions`` (per-model rights granted via groups). DELETE
    soft-deletes the user (``is_active=False``); ``create`` accepts a password,
    other actions do not — password changes go through :meth:`set_password`."""

    permission_classes = (IsAdminUser, DjangoModelPermissionsWithView)
    queryset = (User.objects.all()
                .prefetch_related("groups", "user_permissions")
                .order_by("-is_active", "first_name", "last_name"))
    filterset_fields = ("is_active", "is_staff", "is_superuser", "is_student", "is_teacher")
    search_fields = ("email", "username", "first_name", "last_name")
    ordering_fields = ("is_active", "first_name", "last_name", "email", "username")

    def get_serializer_class(self):
        if self.action == "list":
            return UserAdminListSerializer
        elif self.action == "create":
            return UserAdminCreateSerializer
        return UserAdminSerializer

    @extend_schema(request=UserAdminSetPasswordSerializer,
                   responses={200: None})
    @action(detail=True, methods=["post"], url_path="set-password",
            permission_classes=[IsAdminUser, CanChangeUser])
    def set_password(self, request, pk=None):
        """Set a new password for the target user (admin reset — no old password
        required). ``DjangoModelPermissions`` is replaced here by an explicit
        ``CanChangeUser``: a POST on an action would otherwise be checked against
        the ``add`` right, while this is really a ``change``. A superuser's
        password can only be changed by another superuser."""
        user = self.get_object()

        if user.is_superuser and not request.user.is_superuser:
            raise PermissionDenied(_("Only a superuser can change a superuser's password."))

        serializer = UserAdminSetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user.set_password(serializer.validated_data["password"])
        user.save(update_fields=["password"])
        revoke_user_tokens(user)

        return Response(
            {"detail": "Password has been reset."}, status=status.HTTP_200_OK
        )
