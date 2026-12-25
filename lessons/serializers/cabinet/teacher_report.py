import calendar

from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from school_settings.serializers.common import LessonTypeBriefSerializer
from users.serializers.common import StudentBriefSerializer


def current_month_start():
    return timezone.localdate().replace(day=1)


def current_month_end():
    today = timezone.localdate()
    return today.replace(day=calendar.monthrange(today.year, today.month)[1])


class TeacherReportParamsSerializer(serializers.Serializer):
    """The report's query parameters: the period, defaulting to the whole current
    month. Both defaults are plain callables, so DRF fills them in itself and the
    view always receives a period."""

    date_from = serializers.DateField(default=current_month_start)
    date_to = serializers.DateField(default=current_month_end)

    def validate(self, attrs):
        if attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError(
                {"date_to": _("The end of the period cannot precede its start.")}
            )
        return attrs


class TeacherReportPeriodSerializer(serializers.Serializer):
    date_from = serializers.DateField(read_only=True)
    date_to = serializers.DateField(read_only=True)


class TeacherReportEarnedSerializer(serializers.Serializer):
    """One currency's total. A list, because the currency belongs to the
    transaction and not to the profile — see ``TeacherPeriodReport.get_earned``."""

    currency = serializers.CharField(read_only=True)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)


class TeacherReportRowSerializer(serializers.Serializer):
    """A student's line: how many lessons of each duration. ``counts`` is keyed by
    minutes, and a missing key reads as zero."""

    student = StudentBriefSerializer(read_only=True)
    counts = serializers.DictField(child=serializers.IntegerField(), read_only=True)


class TeacherReportGroupSerializer(serializers.Serializer):
    """One lesson type, one table. ``durations`` are its columns, already ordered;
    ``lessons`` is the footer — the lessons themselves, which for a group type is
    fewer than the column adds up to, because one lesson seats several students."""

    lesson_type = LessonTypeBriefSerializer(read_only=True)
    durations = serializers.ListField(child=serializers.IntegerField(), read_only=True)
    rows = TeacherReportRowSerializer(many=True, read_only=True)
    lessons = serializers.DictField(child=serializers.IntegerField(), read_only=True)
    lessons_total = serializers.IntegerField(read_only=True)


class TeacherReportSerializer(serializers.Serializer):
    period = TeacherReportPeriodSerializer(read_only=True)
    earned = TeacherReportEarnedSerializer(many=True, read_only=True)
    groups = TeacherReportGroupSerializer(many=True, read_only=True)
