from decimal import Decimal

from django.db.models.aggregates import Sum
from django.db.models.functions import Coalesce
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.permissions import IsAdminUser

from core.permissions import DjangoModelPermissionsWithView
from finance.models import Account
from finance.serializers.admin.account import AccountAdminSerializer


@extend_schema(tags=["Admin: Account"])
class AccountAdminViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only accounts overview — owner + derived balance (annotated). Accounts
    are created with their profile/company, never edited directly here."""

    permission_classes = (IsAdminUser, DjangoModelPermissionsWithView)
    serializer_class = AccountAdminSerializer
    search_fields = (
        "student_profile__user__first_name",
        "student_profile__user__last_name",
        "teacher_profile__user__first_name",
        "teacher_profile__user__last_name",
        "company__name",
    )
    queryset = (Account.objects
                .select_related("student_profile__user", "teacher_profile__user", "company")
                .annotate(total_balance=Coalesce(Sum("transactions__amount"), Decimal(0)))
                .order_by("-created_at"))
