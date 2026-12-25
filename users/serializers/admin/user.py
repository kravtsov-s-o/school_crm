from django.contrib.auth.models import Group
from django.db import transaction
from django.utils.translation import gettext_lazy as _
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

    full_name = serializers.CharField(source="get_full_name", read_only=True)

    class Meta:
        model = User
        fields = ("id", "avatar", "username", "first_name", "last_name", "full_name",
                  "email", "is_teacher", "is_student", "is_active", "is_staff",
                  "is_superuser")


class UserAdminSerializer(UserAdminListSerializer):
    """Admin read/update view of a ``User``: account fields, role flags, and
    group/permission assignment. Excludes the password (managed separately via
    creation and the set-password action)."""

    phone = PhoneNumberField(required=False, allow_null=True,
                             validators=[UniqueValidator(queryset=User.objects.all())])
    timezone = TimeZoneSerializerField()
    groups = BriefRelatedField(GroupBriefSerializer, many=True,
                               queryset=Group.objects.all())
    teacher_profile_id = serializers.IntegerField(source="teacherprofile.id",
                                                  read_only=True, default=None)
    student_profile_id = serializers.IntegerField(source="studentprofile.id",
                                                  read_only=True, default=None)

    class Meta(UserAdminListSerializer.Meta):
        model = User
        fields = (*UserAdminListSerializer.Meta.fields,
                  "timezone", "phone", "avatar", "groups",
                  "teacher_profile_id", "student_profile_id")
        read_only_fields = ("id", "avatar")

    def validate_is_superuser(self, value):
        """Superuser is the key to the Django admin, and the admin is closed to
        everyone else — so granting it has to stay a superuser's own act.

        The viewset asks only for ``change_user``, which an office manager may
        legitimately hold to fix names and emails. Without this, that right is
        also the right to patch one's own row into full database access, in one
        request, around every check the API makes.

        Only a change counts: the form posts the flag on every save and the
        switch is hidden from non-superusers, so it comes back unchanged."""
        current = getattr(self.instance, "is_superuser", False)
        actor = getattr(self.context.get("request"), "user", None)

        if value != current and not getattr(actor, "is_superuser", False):
            raise serializers.ValidationError(
                _("Only a superuser can grant or revoke superuser status.")
            )
        return value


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


class NestedUserPrivilegeGuard:
    """Guard for the ``user`` block nested in the student/teacher admin form.

    Those forms deliberately carry the Admin tab — staff status, superuser
    status and groups are meant to be set while the person is created, not
    afterwards from the Users page. But their viewsets only check the
    ``*_studentprofile`` / ``*_teacherprofile`` rights, so without this the
    right to enrol a student would be the right to hand out administration.

    The rule is simply that a nested write needs the same right it would need
    on the Users endpoint: ``add_user`` while creating, ``change_user`` while
    editing, and superuser for superuser. Whoever holds that right could have
    done the same thing directly on ``/admin/users/``, so nothing is lost —
    the shortcut just stops being a way around the check.

    Only a field whose value actually changes counts: the form submits
    ``is_staff: false`` on every save, including saves that never opened the
    Admin tab."""

    privileged_fields = ("is_staff", "is_superuser", "groups")

    def _changed_privileged_fields(self, attrs):
        changed = []
        for field in self.privileged_fields:
            if field not in attrs:
                continue
            if field == "groups":
                current = set(self.instance.groups.all()) if self.instance else set()
                if set(attrs[field]) != current:
                    changed.append(field)
            elif attrs[field] != getattr(self.instance, field, False):
                changed.append(field)
        return changed

    def validate(self, attrs):
        attrs = super().validate(attrs)

        changed = self._changed_privileged_fields(attrs)
        if not changed:
            return attrs

        actor = getattr(self.context.get("request"), "user", None)

        if "is_superuser" in changed and not getattr(actor, "is_superuser", False):
            raise serializers.ValidationError(
                {"is_superuser": _("Only a superuser can grant superuser status.")}
            )

        required = "users.add_user" if self.instance is None else "users.change_user"
        if not (actor and actor.has_perm(required)):
            raise serializers.ValidationError(
                {field: _("You are not allowed to change this field.") for field in changed}
            )

        return attrs


class NestedUserAdminSerializer(NestedUserPrivilegeGuard, UserAdminSerializer):
    """The ``user`` block inside the student/teacher admin form, on update."""


class NestedUserAdminCreateSerializer(NestedUserPrivilegeGuard, UserAdminCreateSerializer):
    """The ``user`` block inside the student/teacher admin form, on create."""


class UserAdminSetPasswordSerializer(serializers.Serializer):
    """Payload for the admin set-password action: a single validated
    ``password``, no old password required."""

    password = serializers.CharField(write_only=True,
                                     validators=[validate_password_strength])
