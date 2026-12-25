import calendar

from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from lessons.models import Lesson
from lessons.services import STATUS_TRANSITIONS
from school_settings.serializers.common import LessonTypeBriefSerializer
from users.serializers.common import StudentBriefSerializer


class LessonBriefSerializer(serializers.ModelSerializer):
    """Compact read-only reference to a lesson — id + topic, for embedding
    as a reference in other resources (transactions)."""

    class Meta:
        model = Lesson
        fields = ("id", "topic")
        read_only_fields = fields


class BaseLessonSerializer(serializers.ModelSerializer):
    """Base lesson serializer with the shared ``validate()`` — single group
    currency + participant count vs lesson type. Reused by the admin and
    teacher-cabinet serializers (the read-only student one doesn't need it)."""

    def validate(self, attrs):
        students = attrs.get("students")
        if students is None and self.instance is not None:
            students = list(self.instance.students.all())
        students = students or []
        lesson_type = attrs.get("lesson_type", getattr(self.instance, "lesson_type", None))

        if students:
            if len({student.currency_id for student in students}) > 1:
                raise serializers.ValidationError(
                    {"students": _("All students must have one currency.")}
                )

        if lesson_type is not None:
            count = len(students)
            if (lesson_type.min_participants is None
                    and lesson_type.max_participants is None and count != 1):
                raise serializers.ValidationError({"students": _("Must be exactly 1 student.")})
            if lesson_type.min_participants and count < lesson_type.min_participants:
                raise serializers.ValidationError(
                    {"students": _("Min students: {n}.").format(n=lesson_type.min_participants)})
            if lesson_type.max_participants and count > lesson_type.max_participants:
                raise serializers.ValidationError(
                    {"students": _("Max students: {n}.").format(n=lesson_type.max_participants)})
        return attrs


class AllowedTransitionsMixin(serializers.Serializer):
    """Adds read-only ``allowed_transitions`` — the statuses this lesson may move
    to right now. The rules live in ``lessons.services.STATUS_TRANSITIONS``; this
    field exists so the UI builds its status menu from the backend instead of
    keeping a second copy of the table."""

    allowed_transitions = serializers.SerializerMethodField()

    @extend_schema_field(
        serializers.ListField(child=serializers.ChoiceField(choices=Lesson.Status.choices))
    )
    def get_allowed_transitions(self, obj) -> list[str]:
        allowed = STATUS_TRANSITIONS.get(obj.status, ())
        return [status for status in Lesson.Status.values if status in allowed]


def current_month_start():
    return timezone.localdate().replace(day=1)


def current_month_end():
    today = timezone.localdate()
    return today.replace(day=calendar.monthrange(today.year, today.month)[1])


class ReportParamsSerializer(serializers.Serializer):
    """A period report's query parameters, defaulting to the whole current month.
    Both defaults are plain callables, so DRF fills them in itself and the view
    always receives a period."""

    date_from = serializers.DateField(default=current_month_start)
    date_to = serializers.DateField(default=current_month_end)

    def validate(self, attrs):
        if attrs["date_from"] > attrs["date_to"]:
            raise serializers.ValidationError(
                {"date_to": _("The end of the period cannot precede its start.")}
            )
        return attrs


class ReportPeriodSerializer(serializers.Serializer):
    date_from = serializers.DateField(read_only=True)
    date_to = serializers.DateField(read_only=True)


class ReportMoneySerializer(serializers.Serializer):
    """One currency's total. A list, because the currency belongs to the
    transaction and not to the owner — see ``PeriodReport.get_money``."""

    currency = serializers.CharField(read_only=True)
    amount = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)


class ReportRowSerializer(serializers.Serializer):
    """One line-up's line: how many lessons of each duration this set of people
    sat through. A set and not a person — a group lesson is one lesson for all of
    them. ``counts`` is keyed by minutes, and a missing key reads as zero."""

    students = StudentBriefSerializer(many=True, read_only=True)
    counts = serializers.DictField(child=serializers.IntegerField(), read_only=True)


class ReportGroupSerializer(serializers.Serializer):
    """One lesson type, one table. ``durations`` are its columns, already ordered;
    ``lessons`` is the footer — the lessons themselves, which for a group type is
    fewer than the column adds up to, because one lesson seats several students."""

    lesson_type = LessonTypeBriefSerializer(read_only=True)
    durations = serializers.ListField(child=serializers.IntegerField(), read_only=True)
    rows = ReportRowSerializer(many=True, read_only=True)
    lessons = serializers.DictField(child=serializers.IntegerField(), read_only=True)
    lessons_total = serializers.IntegerField(read_only=True)
