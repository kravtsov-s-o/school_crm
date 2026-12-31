from rest_framework import serializers

from pricing.models import PriceSource
from school_settings.serializers.common import (
    CurrencyBriefSerializer,
    DurationBriefSerializer,
    LanguageBriefSerializer,
    LessonTypeBriefSerializer,
)

STUDENT_SOURCES = (PriceSource.COMPANY, PriceSource.PERSONAL, PriceSource.SCHOOL)


class PriceBoardRowSerializer(serializers.Serializer):
    """One duration and what a lesson of it costs."""

    duration = DurationBriefSerializer()
    amount = serializers.DecimalField(max_digits=10, decimal_places=2)


class BoardTypeSerializer(serializers.Serializer):
    """One lesson type's grid. ``duration_affects_price`` rides inside the brief,
    where every other consumer of a lesson type already reads it -- the board does
    not copy it out, so there is one place for the flag and nothing to diverge."""

    lesson_type = LessonTypeBriefSerializer()
    rows = PriceBoardRowSerializer(many=True)


class PriceBoardTypeSerializer(BoardTypeSerializer):
    """A student's grid also says which tier it came from: ``source`` is what the
    cabinet marks a negotiated price by. A teacher's board has no such field --
    there is only one tier of rates, so there is nothing to tell apart."""

    source = serializers.ChoiceField(choices=[(s.value, s.label) for s in STUDENT_SOURCES])


class PriceBoardLanguageSerializer(serializers.Serializer):
    """Every lesson type priced for one of the student's languages."""

    language = LanguageBriefSerializer()
    lesson_types = PriceBoardTypeSerializer(many=True)


class RateBoardLanguageSerializer(serializers.Serializer):
    """Every lesson type rated for one of the teacher's languages."""

    language = LanguageBriefSerializer()
    lesson_types = BoardTypeSerializer(many=True)


class StudentPriceBoardSerializer(serializers.Serializer):
    """Everything a student can be charged, shaped as ``StudentPriceBoard`` builds it.

    A plain ``Serializer`` and not a ``ModelSerializer``: there is no single model
    under this. The rows come from three different row models, and the grouping
    exists nowhere but in the board.

    ``currency`` is nullable because a profile can be left without one after a
    cabinet is switched on; then ``languages`` comes back empty too.
    """

    currency = CurrencyBriefSerializer(allow_null=True)
    languages = PriceBoardLanguageSerializer(many=True)


class TeacherRateBoardSerializer(serializers.Serializer):
    """What the school pays a teacher, shaped as ``TeacherRateBoard`` builds it.
    The student's shape without ``source``, so the same cabinet component can
    render both."""

    currency = CurrencyBriefSerializer(allow_null=True)
    languages = RateBoardLanguageSerializer(many=True)
