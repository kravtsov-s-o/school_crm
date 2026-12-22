from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.permissions import IsAdminUser

from core.permissions import DjangoModelPermissionsWithView
from school_settings.models import Currency
from school_settings.serializers.admin.currency import CurrencyAdminSerializer


@extend_schema(tags=["Admin: Currency"])
class CurrencyAdminViewSet(viewsets.ModelViewSet):
    """Admin CRUD for currencies. System records can't be deleted (403) or
    re-flagged (400), enforced by ``SystemRecordMixin`` + the exception handler."""

    permission_classes = (IsAdminUser, DjangoModelPermissionsWithView)
    serializer_class = CurrencyAdminSerializer
    queryset = Currency.objects.all()
    filterset_fields = ("is_active",)
    search_fields = ("code", "name")
    ordering_fields = ("code", "name", "is_active")
