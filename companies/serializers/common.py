from rest_framework import serializers

from companies.models import Company


class CompanyBriefSerializer(serializers.ModelSerializer):
    """Compact company reference (id + name)."""

    class Meta:
        model = Company
        fields = ("id", "name")
        read_only_fields = fields


class CompanyCoverageSerializer(serializers.ModelSerializer):
    """A company as a student sees it: who it is and how much of the lesson it
    pays. The percent is not in ``CompanyBriefSerializer`` on purpose -- that one
    is used by the admin serializers, where a company is only a reference."""

    class Meta:
        model = Company
        fields = ("id", "name", "coverage_percent")
        read_only_fields = fields
