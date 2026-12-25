from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from core.serializers.helpers import BriefRelatedField
from finance.models import Account, Transaction, TransactionCode
from finance.serializers.common import AccountBriefSerializer
from lessons.serializers.common import LessonBriefSerializer
from school_settings.models import Currency
from school_settings.serializers.common import CurrencyBriefSerializer

MANUAL_TYPES = (TransactionCode.MANUAL_TOPUP, TransactionCode.MANUAL_PAYOUT,
                TransactionCode.CORRECTION_IN, TransactionCode.CORRECTION_OUT)


class TransactionAdminSerializer(serializers.ModelSerializer):
    """Admin transaction — create (manual types only) + read. Amount sent positive,
    signed by direction on save; lesson is read-only (auto transactions carry it)."""

    account = BriefRelatedField(AccountBriefSerializer, queryset=Account.objects.all())
    currency = BriefRelatedField(CurrencyBriefSerializer, queryset=Currency.objects.all())
    type = serializers.ChoiceField(choices=[(c.value, c.label) for c in MANUAL_TYPES])
    lesson = LessonBriefSerializer(read_only=True)

    def validate(self, attrs):
        """The account's currency is fixed by its owner, so a manual entry in
        another currency would silently corrupt the balance."""
        account = attrs["account"]
        currency = attrs["currency"]

        if account.currency is not None and account.currency.pk != currency.pk:
            raise serializers.ValidationError(
                {"currency": _("This account is kept in %(code)s.")
                             % {"code": account.currency.code}}
            )
        return attrs

    class Meta:
        model = Transaction
        fields = ("id", "date", "account", "type", "amount", "currency", "lesson", "comment")
        read_only_fields = ("id",)
