from rest_framework import serializers

from finance.models import Account


class AccountBriefSerializer(serializers.ModelSerializer):
    """Compact account reference — id, the owner's label, and who that owner is.

    The label alone reads fine and links nowhere: it is a sentence, not a
    reference. The kind and the id next to it are what let the admin open the
    profile the money belongs to. Both are null on an account whose owner is
    gone — nothing to point at, and the label says so too.
    """

    owner = serializers.SerializerMethodField()
    owner_kind = serializers.SerializerMethodField()
    owner_id = serializers.SerializerMethodField()

    class Meta:
        model = Account
        fields = ("id", "owner", "owner_kind", "owner_id")

    def get_owner(self, obj) -> str:
        return str(obj)

    def get_owner_kind(self, obj) -> str | None:
        kind, _label, _instance = obj.owner_ref
        return kind

    def get_owner_id(self, obj) -> int | None:
        _kind, _label, instance = obj.owner_ref
        return instance.pk if instance is not None else None
