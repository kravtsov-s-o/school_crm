from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets

from users.models import StudentProfile
from users.serializers.cabinet.teacher_students import TeacherStudentsCabinetSerializer


@extend_schema(tags=["Cabinet: Teacher Students"])
class TeacherStudentsViewSet(
    mixins.RetrieveModelMixin,
    mixins.ListModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """A teacher's own students — read-only list/detail plus PATCH of
    ``meeting_url`` (the teacher keeps the student's room link up to date).
    Scoped through the ``teacher`` M2M, so a teacher never sees someone else's."""

    serializer_class = TeacherStudentsCabinetSerializer
    search_fields = ("user__first_name", "user__last_name", "user__email")

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StudentProfile.objects.none()

        return (StudentProfile.objects
                .filter(teacher__user=self.request.user)
                .select_related("user")
                .distinct()
                .order_by(
                    "user__first_name",
                    "user__last_name"))

    http_method_names = ["get", "patch", "head", "options"]
