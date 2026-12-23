from decimal import Decimal
from itertools import count

import pytest
from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from lessons.models import Lesson
from pricing.models import (
    PersonalPlan,
    PersonalPlanRow,
    SchoolPrice,
    SchoolPriceRow,
    TeacherRate,
    TeacherRateRow,
)
from users.models import User


def pytest_configure():
    """Tests create users by the dozen and PBKDF2 costs tens of
    milliseconds each. Hash strength is irrelevant to permission and
    scoping checks, so the run uses the cheapest hasher available."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def currency_uah(db):
    from school_settings.models import Currency
    return Currency.objects.get(code="UAH")


@pytest.fixture
def currency_usd(db):
    from school_settings.models import Currency
    return Currency.objects.get(code="USD")


@pytest.fixture
def language_en(db):
    from school_settings.models import Language
    return Language.objects.get(name="English")


@pytest.fixture
def lesson_type_personal(db):
    from school_settings.models import LessonType
    return LessonType.objects.get(name="Personal")


@pytest.fixture
def lesson_type_group(db):
    from school_settings.models import LessonType
    return LessonType.objects.get(name="Small Group")


@pytest.fixture
def duration_60(db):
    from school_settings.models import Duration
    return Duration.objects.get(minutes=60)


@pytest.fixture
def duration_45(db):
    from school_settings.models import Duration
    return Duration.objects.get(minutes=45)


@pytest.fixture
def account(db):
    from finance.models import Account
    return Account.objects.create()


@pytest.fixture
def grade(db):
    from school_settings.models import TeacherGrade
    return TeacherGrade.objects.create(name="Middle")


@pytest.fixture
def user(db):
    return User.objects.create(
        username="user",
        email="user@mail.loc",
    )


@pytest.fixture
def student_user(db):
    return User.objects.create(
        username="student",
        email="student@mail.loc",
        is_student=True,
    )


@pytest.fixture
def student(student_user, currency_uah):
    user = User.objects.create(username="s1", email="s1@x.com", is_student=True)
    profile = user.studentprofile
    profile.currency = currency_uah
    profile.save()
    return profile


@pytest.fixture
def teacher_user(db):
    return User.objects.create(
        username="teacher",
        email="teacher@mail.loc",
        is_teacher=True,
    )


@pytest.fixture
def teacher(teacher_user, currency_uah, grade):
    profile = teacher_user.teacherprofile
    profile.currency = currency_uah
    profile.grade = grade
    profile.save()
    return profile


@pytest.fixture
def plan_usd(currency_usd, language_en, lesson_type_personal, duration_60):
    from pricing.models import PersonalPlan, PersonalPlanRow
    plan = PersonalPlan.objects.create(
        name="Personal USD", currency=currency_usd,
        language=language_en, lesson_type=lesson_type_personal,
    )
    PersonalPlanRow.objects.create(plan=plan, duration=duration_60, amount=Decimal(40))
    return plan


@pytest.fixture
def school_price(currency_uah, language_en, lesson_type_personal, duration_60):
    plan = SchoolPrice.objects.create(
        name="School UAH",
        currency=currency_uah,
        language=language_en,
        lesson_type=lesson_type_personal,
    )
    SchoolPriceRow.objects.create(
        plan=plan,
        duration=duration_60,
        amount=Decimal(500),
    )
    return plan


@pytest.fixture
def teacher_rate(currency_uah, language_en, lesson_type_personal, duration_60, grade):
    plan = TeacherRate.objects.create(
        name="Rate Middle",
        currency=currency_uah,
        language=language_en,
        lesson_type=lesson_type_personal,
        grade=grade,
    )
    TeacherRateRow.objects.create(plan=plan, duration=duration_60, amount=Decimal(300))
    return plan


@pytest.fixture
def personal_plan(currency_uah, language_en, lesson_type_personal, duration_60):
    plan = PersonalPlan.objects.create(
        name="Personal UAH",
        currency=currency_uah,
        language=language_en,
        lesson_type=lesson_type_personal,
    )
    PersonalPlanRow.objects.create(plan=plan, duration=duration_60, amount=Decimal(400))
    return plan


@pytest.fixture
def lesson(
        teacher,
        student,
        school_price,
        teacher_rate,
        language_en,
        lesson_type_personal,
        duration_60
):
    lesson = Lesson.objects.create(
        teacher=teacher,
        language=language_en,
        lesson_type=lesson_type_personal,
        duration=duration_60,
        start_at=timezone.now(),
        status=Lesson.Status.PLANNED,
    )
    lesson.students.add(student)
    return lesson


# --- API ---------------------------------------------------------------------

@pytest.fixture
def api_client():
    """Unauthenticated DRF client — the starting point of every API test."""
    return APIClient()


@pytest.fixture
def auth_client(api_client):
    """Factory returning a client that acts as the given user.

    Built on ``force_authenticate``, so the JWT layer is skipped on purpose:
    these tests are about permissions and querysets, not about token parsing.
    The token flow itself has its own tests in ``authentication/tests``."""

    def _login(user):
        api_client.force_authenticate(user=user)
        return api_client

    return _login


@pytest.fixture
def make_user(db):
    """Factory for extra users.

    The named fixtures give one user per role, which is enough for domain
    tests; a scoping test needs a second of the same role to be locked out."""
    counter = count(1)

    def _make(**fields):
        fields.setdefault("username", f"extra{next(counter)}")
        fields.setdefault("email", f"{fields['username']}@mail.loc")
        return User.objects.create_user(**fields)

    return _make


@pytest.fixture
def make_staff(make_user):
    """Factory for a staff user holding exactly the named model permissions,
    e.g. ``make_staff("users.view_user", "users.add_user")``.

    Admin endpoints sit behind ``DjangoModelPermissionsWithView``, so most of
    what an admin test asserts is which rights are enough and which are not.
    Granting the rights directly instead of through a group keeps the test
    about the endpoint; groups are the admin UI's way of handing them out."""

    def _make(*perms, superuser=False):
        user = make_user(is_staff=True, is_superuser=superuser)
        if perms:
            codenames = [perm.split(".", 1) for perm in perms]
            granted = [
                Permission.objects.get(content_type__app_label=app, codename=codename)
                for app, codename in codenames
            ]
            user.user_permissions.set(granted)
        return user

    return _make


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    """Throttle counters live in the default cache, which is in-process and
    shared by the whole test session. Without this the eleventh login test of
    a run would get a 429 instead of the answer it asserts on."""
    cache.clear()
    yield
    cache.clear()
