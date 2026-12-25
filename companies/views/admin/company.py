from decimal import Decimal

from django.db.models import Sum
from django.db.models.functions import Coalesce
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from companies.models import Company
from companies.serializers.admin.company import CompanyAdminSerializer
from core.permissions import DjangoModelPermissionsWithView
from lessons.reports import CompanyPeriodReport
from lessons.serializers.admin.company_report import CompanyReportSerializer
from lessons.serializers.common import ReportParamsSerializer


@extend_schema(tags=["Admin: Company"])
class CompanyAdminViewSet(viewsets.ModelViewSet):
    """Admin CRUD for companies."""

    permission_classes = (IsAdminUser, DjangoModelPermissionsWithView)
    serializer_class = CompanyAdminSerializer
    queryset = (Company.objects
                .select_related("currency", "account")
                .prefetch_related("personal_plans")
                .annotate(balance=Coalesce(Sum("account__transactions__amount"), Decimal(0)))
                .order_by("name")
                .distinct())
    filterset_fields = ("currency", "is_active", "personal_plans")
    search_fields = ("name",)
    ordering_fields = ("name", "balance", "coverage_percent")

    @extend_schema(parameters=[ReportParamsSerializer], responses=CompanyReportSerializer)
    @action(detail=True, methods=["get"], url_path="report")
    def report(self, request, pk=None):
        """What this company paid for in a period, and for whom.

        An action and not a view of its own: the company comes from the address,
        so the same ``view_company`` already guards it and there is no parameter
        to point the report at somebody else. A company with no account has paid
        for nothing and gets an empty report rather than an error — not having an
        account is a normal state, not a broken one.
        """
        params = ReportParamsSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)

        report = CompanyPeriodReport(self.get_object(), **params.validated_data).build()

        return Response(CompanyReportSerializer(report).data)
