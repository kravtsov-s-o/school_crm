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


class PriceBoardTypeSerializer(serializers.Serializer):
    """One lesson type's grid, plus the tier the grid came from. ``source`` is
    what the cabinet marks a negotiated price by -- school/personal/company."""

    lesson_type = LessonTypeBriefSerializer()
    source = serializers.ChoiceField(choices=[(s.value, s.label) for s in STUDENT_SOURCES])
    rows = PriceBoardRowSerializer(many=True)
    duration_affects_price = serializers.BooleanField(source="lesson_type.duration_affects_price")


class PriceBoardLanguageSerializer(serializers.Serializer):
    """Every lesson type priced for one of the student's languages."""

    language = LanguageBriefSerializer()
    lesson_types = PriceBoardTypeSerializer(many=True)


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
