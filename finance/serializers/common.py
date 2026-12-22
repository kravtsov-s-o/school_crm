from rest_framework import serializers

from finance.models import Account


class AccountBriefSerializer(serializers.ModelSerializer):
    """Compact account reference (id + owner label)."""

    owner = serializers.SerializerMethodField()

    class Meta:
        model = Account
        fields = ("id", "owner")

    def get_owner(self, obj) -> str:
        return str(obj)
