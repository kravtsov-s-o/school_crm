from django.contrib.auth.models import Group, Permission
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.permissions import IsAdminUser

from core.permissions import DjangoModelPermissionsWithView
from core.serializers.groups import GroupSerializer, PermissionSerializer

EXCLUDED_APPS = ('token_blacklist',)


@extend_schema(tags=["Admin: Permissions"])
class PermissionViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only catalogue of Django model permissions — the source for the
    group editor in the admin UI. Staff-only; ``token_blacklist`` permissions are
    hidden as they are never assigned by hand."""

    queryset = Permission.objects.select_related('content_type').exclude(
        content_type__app_label__in=EXCLUDED_APPS
    )
    serializer_class = PermissionSerializer
    permission_classes = [IsAdminUser]
    pagination_class = None


@extend_schema(tags=["Admin: Groups"])
class GroupViewSet(viewsets.ModelViewSet):
    """Admin CRUD for permission groups. Gated by ``IsAdminUser`` +
    ``DjangoModelPermissions``: editing a group is editing somebody's rights, so
    it needs the ``auth.*_group`` rights of its own and must not be open to every
    staff member."""

    queryset = Group.objects.prefetch_related('permissions').order_by("name")
    serializer_class = GroupSerializer
    permission_classes = [IsAdminUser, DjangoModelPermissionsWithView]
