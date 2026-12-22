from django.contrib.auth import get_user_model
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

User = get_user_model()


class ChangeEmailSerializer(serializers.Serializer):
    """New email + password."""

    email = serializers.EmailField()
    password = serializers.CharField(
        write_only=True
    )

    def validate_email(self, value):
        value = value.strip().lower()

        user = self.context["request"].user

        if value == user.email.lower():
            raise serializers.ValidationError(
                _("This is already your current email.")
            )

        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                _("This email is already in use.")
            )

        return value

    def validate_password(self, value):
        user = self.context['request'].user

        if not user.check_password(value):
            raise serializers.ValidationError(
                _("Invalid password.")
            )

        return value


class ChangeEmailConfirmSerializer(serializers.Serializer):
    token = serializers.CharField()
