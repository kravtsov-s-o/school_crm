from django.contrib.auth.models import Group
from django.db import transaction
from phonenumber_field.serializerfields import PhoneNumberField
from rest_framework import serializers
from rest_framework.validators import UniqueValidator
from timezone_field.rest_framework import TimeZoneSerializerField

from core.serializers.groups import GroupBriefSerializer
from core.serializers.helpers import BriefRelatedField
from users.models import User
from users.serializers.common import validate_password_strength


class UserAdminListSerializer(serializers.ModelSerializer):
    """Admin List view of a ``User``: account fields and role flags."""

    class Meta:
        model = User
        fields = ("id", "avatar", "username", "first_name", "last_name", "email",
                  "is_teacher", "is_student", "is_active", "is_staff", "is_superuser")


class UserAdminSerializer(UserAdminListSerializer):
    """Admin read/update view of a ``User``: account fields, role flags, and
    group/permission assignment. Excludes the password (managed separately via
    creation and the set-password action)."""

    phone = PhoneNumberField(required=False, allow_null=True,
                             validators=[UniqueValidator(queryset=User.objects.all())])
    timezone = TimeZoneSerializerField()
    groups = BriefRelatedField(GroupBriefSerializer, many=True,
                               queryset=Group.objects.all())

    class Meta(UserAdminListSerializer.Meta):
        model = User
        fields = (*UserAdminListSerializer.Meta.fields,
                  "timezone", "phone", "avatar", "groups")
        read_only_fields = ("id", "avatar")


class UserAdminCreateSerializer(UserAdminSerializer):
    """Admin User creation: the read/update fields plus a write-only, validated
    ``password``."""

    password = serializers.CharField(write_only=True,
                                     validators=[validate_password_strength])

    class Meta(UserAdminSerializer.Meta):
        fields = (*UserAdminSerializer.Meta.fields, "password")

    @transaction.atomic
    def create(self, validated_data):
        """Create the User with a hashed password, then assign the M2M
        ``groups`` after the row exists."""
        password = validated_data.pop("password")

        groups = validated_data.pop("groups", [])
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        user.groups.set(groups)

        return user


class UserAdminSetPasswordSerializer(serializers.Serializer):
    """Payload for the admin set-password action: a single validated
    ``password``, no old password required."""

    password = serializers.CharField(write_only=True,
                                     validators=[validate_password_strength])
