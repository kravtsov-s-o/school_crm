from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from pricing.serializers.cabinet.price_board import (
    StudentPriceBoardSerializer,
    TeacherRateBoardSerializer,
)
from pricing.services import StudentPriceBoard, TeacherRateBoard
from users.models import StudentProfile, TeacherProfile


@extend_schema(tags=["Cabinet: Prices"], responses=StudentPriceBoardSerializer)
class StudentPriceBoardCabinetView(APIView):
    """Every price the signed-in student can be charged, by language and lesson type.

    No parameters at all. The currency and the languages come from the profile,
    the tariffs are picked by the same priority the lesson charge uses, and so
    there is simply nothing to ask somebody else's prices with.

    A missing profile is a 404, matching ``StudentCabinetView``: a teacher who
    opens this gets the same answer as on every other student endpoint. There is
    no ``IsStudentUser`` permission in ``core.permissions`` and this is not the
    place to introduce one -- that would make this endpoint answer 403 where its
    neighbours answer 404.
    """

    def get(self, request):
        profile = (StudentProfile.objects
                   .select_related("currency", "company")
                   .filter(user=request.user)
                   .first())

        if profile is None:
            raise NotFound("You have no student profile.")

        board = StudentPriceBoard(profile).build()

        return Response(StudentPriceBoardSerializer(board).data)


@extend_schema(tags=["Cabinet: Prices"], responses=TeacherRateBoardSerializer)
class TeacherRateBoardCabinetView(APIView):
    """What the school pays the signed-in teacher, by language and lesson type.

    No parameters, for the same reason the student's board has none: the
    currency, the languages, the lesson types and the grade all come from the
    profile, so there is nothing to ask somebody else's rates with.

    A missing profile is a 404, matching ``TeacherCabinetView`` down to the
    message, so a student who opens this gets the same answer as on every other
    teacher endpoint.
    """

    def get(self, request):
        profile = (TeacherProfile.objects
                   .select_related("currency", "grade")
                   .filter(user=request.user)
                   .first())

        if profile is None:
            raise NotFound("You have no teacher profile.")

        board = TeacherRateBoard(profile).build()

        return Response(TeacherRateBoardSerializer(board).data)
