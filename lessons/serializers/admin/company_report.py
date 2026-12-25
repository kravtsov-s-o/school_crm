from rest_framework import serializers

from lessons.serializers.common import (
    ReportGroupSerializer,
    ReportMoneySerializer,
    ReportPeriodSerializer,
)
from school_settings.serializers.common import LessonTypeBriefSerializer


class CompanyReportTotalSerializer(serializers.Serializer):
    """One lesson type's line: how many seats the company paid for and what they
    cost. ``amounts`` is a list for the same reason the period's total is one —
    the currency belongs to the transaction, not to the company."""

    lesson_type = LessonTypeBriefSerializer(read_only=True)
    minutes = serializers.IntegerField(read_only=True)
    seats = serializers.IntegerField(read_only=True)
    amounts = ReportMoneySerializer(many=True, read_only=True)


class CompanyReportSerializer(serializers.Serializer):
    """A company's period report: what it was charged, the tables of students by
    lesson type, and the per-type breakdown of seats and money."""

    period = ReportPeriodSerializer(read_only=True)
    charged = ReportMoneySerializer(many=True, read_only=True)
    groups = ReportGroupSerializer(many=True, read_only=True)
    totals = CompanyReportTotalSerializer(many=True, read_only=True)
