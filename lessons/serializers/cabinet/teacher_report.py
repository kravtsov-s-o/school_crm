from rest_framework import serializers

from lessons.serializers.common import (
    ReportGroupSerializer,
    ReportMoneySerializer,
    ReportPeriodSerializer,
)


class TeacherReportSerializer(serializers.Serializer):
    """A teacher's period report: what the lessons earned and the tables of them."""

    period = ReportPeriodSerializer(read_only=True)
    earned = ReportMoneySerializer(many=True, read_only=True)
    groups = ReportGroupSerializer(many=True, read_only=True)
