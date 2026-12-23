from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from core.permissions import CanChangeLesson, DjangoModelPermissionsWithView
from lessons.filters import LessonFilter
from lessons.models import Lesson
from lessons.serializers.admin.lesson import (
    LessonAdminListSerializer,
    LessonAdminSerializer,
    LessonStatusSerializer,
)
from lessons.services import LessonChangeStatus


@extend_schema(tags=["Admin: Lesson"])
class LessonAdminViewSet(viewsets.ModelViewSet):
    """Admin CRUD for lessons. Status is read-only here — transitions
    (which move money)
    go through the change-status action. Only planned lessons can be deleted."""

    permission_classes = (IsAdminUser, DjangoModelPermissionsWithView)

    def get_serializer_class(self):
        if self.action == "list":
            return LessonAdminListSerializer
        return LessonAdminSerializer

    queryset = (Lesson.objects
                .select_related("teacher__user", "language", "lesson_type",
                                "duration", "lesson_currency")
                .prefetch_related("students__user")
                .order_by("-start_at")
                .distinct())
    filterset_class = LessonFilter
    search_fields = ("teacher__user__first_name", "teacher__user__last_name",
                     "students__user__first_name", "students__user__last_name",
                     "topic")
    ordering_fields = ("start_at", "status", "duration__minutes",
                       "lesson_type__name", "teacher__user__last_name")

    def perform_destroy(self, instance):
        if instance.status != Lesson.Status.PLANNED:
            raise PermissionDenied(_("Only planned lessons can be deleted."))
        if instance.transactions.exists():
            raise PermissionDenied(
                _("Cannot delete: this lesson has financial transactions."
                  "Change its status to Annulled instead.")
            )
        instance.delete()

    @extend_schema(request=LessonStatusSerializer, responses=LessonAdminSerializer)
    @action(detail=True, methods=["post"], url_path="change-status",
            permission_classes=[IsAdminUser, CanChangeLesson])
    def change_status(self, request, pk=None):
        lesson = self.get_object()
        serializer = LessonStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        LessonChangeStatus(lesson, serializer.validated_data["status"]).apply()
        lesson.refresh_from_db()
        return Response(self.get_serializer(lesson).data)
