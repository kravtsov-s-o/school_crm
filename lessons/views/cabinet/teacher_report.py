from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsTeacherUser
from lessons.reports import TeacherPeriodReport
from lessons.serializers.cabinet.teacher_report import TeacherReportSerializer
from lessons.serializers.common import ReportParamsSerializer
from users.models import TeacherProfile


@extend_schema(
    tags=["Cabinet: Teacher Report"],
    parameters=[ReportParamsSerializer],
    responses=TeacherReportSerializer,
)
class TeacherReportCabinetView(APIView):
    """A teacher's own summary for a period: how many lessons of each type and
    duration they gave each student, and what those lessons earned.

    An APIView and not a viewset — there is no list and no detail here, just one
    aggregate. The teacher comes from the request and never from a parameter, so
    there is no way to ask for somebody else's report."""

    permission_classes = [IsAuthenticated, IsTeacherUser]

    def get(self, request):
        params = ReportParamsSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)

        profile = (TeacherProfile.objects
                   .select_related("account")
                   .filter(user=request.user)
                   .first())
        if profile is None:
            raise NotFound("You have no teacher profile.")

        report = TeacherPeriodReport(profile, **params.validated_data).build()

        return Response(TeacherReportSerializer(report).data)
