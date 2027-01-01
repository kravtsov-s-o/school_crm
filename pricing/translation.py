from modeltranslation.decorators import register

from core._helpers import BaseTranslationOptions
from pricing.models import PersonalPlan, SchoolPrice, TeacherRate


@register(SchoolPrice)
class SchoolPriceTranslationOptions(BaseTranslationOptions):
    fields = ('name',)


@register(TeacherRate)
class TeacherRateTranslationOptions(BaseTranslationOptions):
    fields = ('name',)


@register(PersonalPlan)
class PersonalPlanTranslationOptions(BaseTranslationOptions):
    fields = ('name',)
