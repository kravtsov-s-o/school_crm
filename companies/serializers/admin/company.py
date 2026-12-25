from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from companies.models import Company
from core.serializers.helpers import BriefRelatedField
from pricing.models import PersonalPlan
from pricing.serializers.common import PersonalPlanBriefSerializer
from pricing.validators import validate_attached_plans
from school_settings.models import Currency
from school_settings.serializers.common import CurrencyBriefSerializer


class CompanyAdminSerializer(serializers.ModelSerializer):
    """Admin CRUD for a company — currency, coverage percent, and optional
    personal plans (validated to match the company currency)."""

    currency = BriefRelatedField(CurrencyBriefSerializer, queryset=Currency.objects.all())
    personal_plans = BriefRelatedField(PersonalPlanBriefSerializer, required=False, many=True,
                                       queryset=PersonalPlan.objects.all())
    balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = Company
        fields = ("id", "name", "balance", "currency", "account",
                  "personal_plans", "coverage_percent", "is_active")

    def validate(self, attrs):
        currency = attrs.get("currency", getattr(self.instance, "currency", None))

        if "personal_plans" in attrs:
            plans = attrs["personal_plans"]
        elif self.instance is not None:
            plans = self.instance.personal_plans.all()
        else:
            plans = []

        errors = validate_attached_plans(plans, currency, owner="company")

        if errors:
            raise serializers.ValidationError({"personal_plans": errors})

        if (currency is not None and self.instance is not None
                and self.instance.students.exclude(currency=currency).exists()):
            raise serializers.ValidationError(
                {"currency": _("Cannot change the currency: this company has students "
                               "kept in another currency.")}
            )

        return attrs
