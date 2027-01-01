from modeltranslation.decorators import register

from core._helpers import BaseTranslationOptions
from users.models import TeacherProfile


@register(TeacherProfile)
class TeacherProfileTranslationOptions(BaseTranslationOptions):
    fields = ('about_me',)
