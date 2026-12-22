from django.contrib.auth.models import Group, Permission
from rest_framework import serializers

from core.serializers.helpers import BriefRelatedField


class PermissionSerializer(serializers.ModelSerializer):
    """
    Permission serializer.
    """
    app_label = serializers.CharField(source="content_type.app_label", read_only=True)

    class Meta:
        model = Permission
        fields = ['id', 'name', 'codename', 'app_label']


class GroupSerializer(serializers.ModelSerializer):
    """
    Group serializer.
    """
    permissions = BriefRelatedField(PermissionSerializer,
        many=True, queryset=Permission.objects.all()
    )

    class Meta:
        model = Group
        fields = ['id', 'name', 'permissions']


class GroupBriefSerializer(serializers.ModelSerializer):
    """
    Group Brief serializer.
    """

    class Meta:
        model = Group
        fields = ['id', 'name']
