from core.serializers.helpers import BriefRelatedField, SanitizedHTMLField
from lessons.models import Lesson
from lessons.serializers.common import AllowedTransitionsMixin, BaseLessonSerializer
from school_settings.models import Duration, Language, LessonType
from school_settings.serializers.common import (
    DurationBriefSerializer,
    LanguageBriefSerializer,
    LessonTypeBriefSerializer,
)
from users.models import StudentProfile
from users.serializers.common import StudentBriefSerializer, TeacherBriefSerializer


class TeacherLessonCabinetListSerializer(AllowedTransitionsMixin, BaseLessonSerializer):
    """A teacher's own lesson list"""

    teacher = TeacherBriefSerializer(read_only=True)
    language = BriefRelatedField(LanguageBriefSerializer, queryset=Language.objects.all())
    lesson_type = BriefRelatedField(LessonTypeBriefSerializer, queryset=LessonType.objects.all())
    duration = BriefRelatedField(DurationBriefSerializer, queryset=Duration.objects.all())
    students = BriefRelatedField(StudentBriefSerializer, many=True,
                                 queryset=StudentProfile.objects.all())

    class Meta:
        model = Lesson
        fields = ("id", "teacher", "language", "lesson_type", "status",
                  "allowed_transitions", "start_at", "duration", "students", "topic")


class TeacherLessonCabinetSerializer(TeacherLessonCabinetListSerializer):
    """A teacher's own lesson (create/edit). ``teacher`` is read-only (injected by
    the view); ``students`` are limited to the teacher's own; once the lesson is no
    longer PLANNED only ``topic``/``notes``/``homework`` stay editable."""

    notes = SanitizedHTMLField(required=False, allow_blank=True)
    homework = SanitizedHTMLField(required=False, allow_blank=True)

    class Meta(TeacherLessonCabinetListSerializer.Meta):
        fields = (*TeacherLessonCabinetListSerializer.Meta.fields,
                  "meeting_url", "notes", "homework")
        read_only_fields = ("id", "status")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")

        if request is not None and request.user.is_authenticated:
            self.fields['students'].child_relation.queryset \
                = request.user.teacherprofile.students.all()

        if self.instance and getattr(self.instance, "status", None) != Lesson.Status.PLANNED:
            editable = {"topic", "notes", "homework"}
            for name, field in self.fields.items():
                if name not in editable:
                    field.read_only = True
