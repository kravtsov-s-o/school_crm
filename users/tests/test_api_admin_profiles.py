import pytest
from django.urls import reverse

from companies.models import Company
from users.models import StudentProfile, TeacherProfile, User

STUDENTS_URL = reverse("student-list")
TEACHERS_URL = reverse("teacher-list")

PASSWORD = "New-Pass-7kd"

# The rights gap the three xfail tests below pin down
ESCALATION_GAP = (
    "Known gap: the nested user serializer exposes is_staff / is_superuser / groups, "
    "while the viewset only checks the *_profile right. Remove the marker once closed."
)


def _nested_user(**overrides):
    return {
        "username": "fresh",
        "email": "fresh@mail.loc",
        "password": PASSWORD,
        "timezone": "Europe/Kyiv",
        "groups": [],
        **overrides,
    }


# --- admin students ------------------------------------------------------------

@pytest.fixture
def student_payload(currency_uah, language_en):
    return {
        "user": _nested_user(),
        "currency": currency_uah.pk,
        "languages": [language_en.pk],
        "teacher": [],
    }


@pytest.mark.django_db
def test_admin_students_reject_a_non_staff_user(auth_client, student_user):
    assert auth_client(student_user).get(STUDENTS_URL).status_code == 403


@pytest.mark.django_db
def test_admin_students_need_the_view_right(auth_client, make_staff):
    assert auth_client(make_staff()).get(STUDENTS_URL).status_code == 403


@pytest.mark.django_db
def test_admin_students_list_with_the_view_right(auth_client, make_staff, student):
    staff = make_staff("users.view_studentprofile")
    response = auth_client(staff).get(STUDENTS_URL)
    assert response.status_code == 200
    assert student.pk in [row["id"] for row in response.data["results"]]
    # balance is annotated by the viewset, it is not a model field
    assert "balance" in response.data["results"][0]


@pytest.mark.django_db
def test_creating_a_student_needs_the_add_right(auth_client, make_staff, student_payload):
    staff = make_staff("users.view_studentprofile")
    response = auth_client(staff).post(STUDENTS_URL, student_payload, format="json")
    assert response.status_code == 403
    assert not User.objects.filter(email="fresh@mail.loc").exists()


@pytest.mark.django_db
def test_creating_a_student_builds_the_account_too(auth_client, make_staff, student_payload):
    """One admin form covers the whole person: the User row, the student flag
    and the profile the signal creates from it."""
    staff = make_staff("users.view_studentprofile", "users.add_studentprofile")
    response = auth_client(staff).post(STUDENTS_URL, student_payload, format="json")
    assert response.status_code == 201

    created = User.objects.get(email="fresh@mail.loc")
    assert created.is_student is True
    assert created.check_password(PASSWORD)
    assert StudentProfile.objects.filter(user=created).exists()


@pytest.mark.django_db
@pytest.mark.xfail(strict=True, reason=ESCALATION_GAP)
def test_creating_a_student_cannot_mint_a_superuser(auth_client, make_staff, student_payload):
    """``add_studentprofile`` must not be a path to ``add_user`` with every flag
    attached — otherwise the right to enrol students is the right to make
    administrators."""
    staff = make_staff("users.view_studentprofile", "users.add_studentprofile")
    student_payload["user"] = _nested_user(is_staff=True, is_superuser=True)

    auth_client(staff).post(STUDENTS_URL, student_payload, format="json")

    created = User.objects.filter(email="fresh@mail.loc").first()
    assert created is None or not created.is_superuser


@pytest.mark.django_db
@pytest.mark.xfail(strict=True, reason=ESCALATION_GAP)
def test_updating_a_student_cannot_mint_a_superuser(auth_client, make_staff, student):
    """The same hole on the update path: the right to edit a student must not
    be the right to promote them."""
    staff = make_staff("users.view_studentprofile", "users.change_studentprofile")
    url = reverse("student-detail", args=[student.pk])

    auth_client(staff).patch(url, {"user": {"is_superuser": True}}, format="json")

    student.user.refresh_from_db()
    assert student.user.is_superuser is False


@pytest.mark.django_db
def test_creating_a_student_rejects_a_company_in_another_currency(
    auth_client, make_staff, student_payload, currency_usd,
):
    company = Company.objects.create(name="ACME", currency=currency_usd)
    student_payload["company"] = company.pk

    staff = make_staff("users.view_studentprofile", "users.add_studentprofile")
    response = auth_client(staff).post(STUDENTS_URL, student_payload, format="json")
    assert response.status_code == 400
    assert "currency" in response.data


@pytest.mark.django_db
def test_creating_a_student_rejects_a_plan_in_another_currency(
    auth_client, make_staff, student_payload, plan_usd,
):
    """The single-currency rule is the one that would quietly produce wrong
    money, so it is worth paying for at the API level as well."""
    student_payload["personal_plans"] = [plan_usd.pk]

    staff = make_staff("users.view_studentprofile", "users.add_studentprofile")
    response = auth_client(staff).post(STUDENTS_URL, student_payload, format="json")
    assert response.status_code == 400
    assert "personal_plans" in response.data


@pytest.mark.django_db
def test_updating_a_student_needs_the_change_right(auth_client, make_staff, student):
    staff = make_staff("users.view_studentprofile")
    url = reverse("student-detail", args=[student.pk])
    assert auth_client(staff).patch(url, {"is_active": False}).status_code == 403


@pytest.mark.django_db
def test_students_cannot_be_deleted_at_all(auth_client, make_staff, student):
    """No destroy mixin on the viewset: deactivation is the only way out, so
    even the delete right must not get through."""
    staff = make_staff("users.view_studentprofile", "users.delete_studentprofile")
    url = reverse("student-detail", args=[student.pk])
    assert auth_client(staff).delete(url).status_code == 405


# --- admin teachers ---------------------------------------------------------------

@pytest.fixture
def teacher_payload(currency_uah, language_en, lesson_type_personal, grade):
    return {
        "user": _nested_user(),
        "currency": currency_uah.pk,
        "languages": [language_en.pk],
        "lesson_types": [lesson_type_personal.pk],
        "grade": grade.pk,
    }


@pytest.mark.django_db
def test_admin_teachers_need_the_view_right(auth_client, make_staff):
    assert auth_client(make_staff()).get(TEACHERS_URL).status_code == 403


@pytest.mark.django_db
def test_admin_teachers_list_with_the_view_right(auth_client, make_staff, teacher):
    staff = make_staff("users.view_teacherprofile")
    response = auth_client(staff).get(TEACHERS_URL)
    assert response.status_code == 200
    assert [row["id"] for row in response.data["results"]] == [teacher.pk]


@pytest.mark.django_db
def test_creating_a_teacher_needs_the_add_right(auth_client, make_staff, teacher_payload):
    staff = make_staff("users.view_teacherprofile")
    response = auth_client(staff).post(TEACHERS_URL, teacher_payload, format="json")
    assert response.status_code == 403


@pytest.mark.django_db
def test_creating_a_teacher_builds_the_account_too(auth_client, make_staff, teacher_payload):
    staff = make_staff("users.view_teacherprofile", "users.add_teacherprofile")
    response = auth_client(staff).post(TEACHERS_URL, teacher_payload, format="json")
    assert response.status_code == 201

    created = User.objects.get(email="fresh@mail.loc")
    assert created.is_teacher is True
    assert TeacherProfile.objects.filter(user=created).exists()


@pytest.mark.django_db
@pytest.mark.xfail(strict=True, reason=ESCALATION_GAP)
def test_creating_a_teacher_cannot_mint_a_superuser(auth_client, make_staff, teacher_payload):
    """Teachers go through the same nested serializers, so a fix has to cover
    both endpoints and not just the student one."""
    staff = make_staff("users.view_teacherprofile", "users.add_teacherprofile")
    teacher_payload["user"] = _nested_user(is_staff=True, is_superuser=True)

    auth_client(staff).post(TEACHERS_URL, teacher_payload, format="json")

    created = User.objects.filter(email="fresh@mail.loc").first()
    assert created is None or not created.is_superuser


@pytest.mark.django_db
def test_creating_a_teacher_sanitizes_about_me(auth_client, make_staff, teacher_payload):
    staff = make_staff("users.view_teacherprofile", "users.add_teacherprofile")
    teacher_payload["about_me"] = "<p>Hi</p><script>alert(1)</script>"

    response = auth_client(staff).post(TEACHERS_URL, teacher_payload, format="json")
    assert response.status_code == 201

    profile = TeacherProfile.objects.get(user__email="fresh@mail.loc")
    assert "<script>" not in profile.about_me


@pytest.mark.django_db
def test_teachers_cannot_be_deleted_at_all(auth_client, make_staff, teacher):
    staff = make_staff("users.view_teacherprofile", "users.delete_teacherprofile")
    url = reverse("teacher-detail", args=[teacher.pk])
    assert auth_client(staff).delete(url).status_code == 405
