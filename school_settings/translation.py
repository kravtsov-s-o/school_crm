from modeltranslation.decorators import register

from core._helpers import BaseTranslationOptions
from school_settings.models import Currency, Language, LessonType, TeacherGrade


@register(Language)
class LanguageTranslationOptions(BaseTranslationOptions):
    fields = ('name',)


@register(Currency)
class CurrencyTranslationOptions(BaseTranslationOptions):
    fields = ('name',)


@register(LessonType)
class LessonTypeTranslationOptions(BaseTranslationOptions):
    fields = ('name',)


@register(TeacherGrade)
class TeacherGradeTranslationOptions(BaseTranslationOptions):
    fields = ('name',)
