from django.urls import path
from rest_framework.routers import DefaultRouter

from finance.views.cabinet.transaction import (
    StudentTransactionCabinetViewSet,
    TeacherTransactionCabinetViewSet,
)
from lessons.views.cabinet.student_lesson import StudentLessonCabinetViewSet
from lessons.views.cabinet.teacher_lesson import TeacherLessonCabinetViewSet
from lessons.views.cabinet.teacher_report import TeacherReportCabinetView
from pricing.views.cabinet.price_board import (
    StudentPriceBoardCabinetView,
    TeacherRateBoardCabinetView,
)
from school_settings.views.cabinet.duration import DurationCabinetViewSet
from users.views.cabinet.account import AccountCabinetView
from users.views.cabinet.avatar import AvatarCabinetView
from users.views.cabinet.change_email import ChangeEmailConfirmView, ChangeEmailView
from users.views.cabinet.change_password import ChangePasswordView
from users.views.cabinet.student import StudentCabinetView
from users.views.cabinet.teacher import TeacherCabinetView
from users.views.cabinet.teacher_card import TeacherCardCabinetViewSet
from users.views.cabinet.teacher_students import TeacherStudentsViewSet

router = DefaultRouter()
router.register("student-transactions", StudentTransactionCabinetViewSet,
                basename="student-transaction")
router.register("teacher-transactions", TeacherTransactionCabinetViewSet,
                basename="teacher-transaction")
router.register("student-lessons", StudentLessonCabinetViewSet,
                basename="student-lesson")
router.register("teacher-lessons", TeacherLessonCabinetViewSet,
                basename="teacher-lesson")
router.register("teacher-cards", TeacherCardCabinetViewSet,
                basename="teacher-card")
router.register("teacher-students", TeacherStudentsViewSet,
                basename="teacher-students")
router.register("teacher-durations", DurationCabinetViewSet,
                basename="teacher-durations")

urlpatterns = [
    path("account/", AccountCabinetView.as_view(), name="account"),
    path("account/avatar/", AvatarCabinetView.as_view(), name="account-avatar"),
    path("student/", StudentCabinetView.as_view()),
    path("teacher/", TeacherCabinetView.as_view()),
    path("change-password/", ChangePasswordView.as_view(), name="change_password"),
    path("change-email/", ChangeEmailView.as_view(), name="change-email",),
    path("change-email/confirm/", ChangeEmailConfirmView.as_view(), name="change-email-confirm",),

    path("teacher-report/", TeacherReportCabinetView.as_view(), name="teacher-report"),

    path("prices/", StudentPriceBoardCabinetView.as_view(), name="student-prices"),
    path("rates/", TeacherRateBoardCabinetView.as_view(), name="teacher-rates"),
    *router.urls,
]
