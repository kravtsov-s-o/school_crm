from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.permissions import IsAdminUser

from core.permissions import DjangoModelPermissionsWithView
from school_settings.models import ExchangeRate
from school_settings.serializers.admin.exchange_rate import ExchangeRateAdminSerializer


@extend_schema(tags=["Admin: Exchange Rate"])
class ExchangeRateAdminViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only exchange rates (list/retrieve). Populated by the ``fetch_rates``
    NBU job, not edited by hand."""

    permission_classes = (IsAdminUser, DjangoModelPermissionsWithView)
    serializer_class = ExchangeRateAdminSerializer
    queryset = ExchangeRate.objects.all()
    filterset_fields = ("currency", "date")
    ordering_fields = ("date", "currency__code")
