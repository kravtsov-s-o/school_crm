import pytest
from django.urls import reverse

from companies.models import Company
from school_settings.models import TeacherGrade

STUDENT_PROFILE_URL = "/api/v1/cabinet/student/"
TEACHER_PROFILE_URL = "/api/v1/cabinet/teacher/"
TEACHER_CARDS_URL = reverse("teacher-card-list")
TEACHER_STUDENTS_URL = reverse("teacher-students-list")


def _ids(response):
    return [row["id"] for row in response.data["results"]]


@pytest.fixture
def teacher_b(make_user, currency_uah, grade):
    """A second teacher, so that "sees only their own" has something to fail on."""
    user = make_user(is_teacher=True, first_name="Bea")
    profile = user.teacherprofile
    profile.currency = currency_uah
    profile.grade = grade
    profile.save()
    return profile


@pytest.fixture
def student_a(student, teacher):
    student.teacher.add(teacher)
    return student


@pytest.fixture
def student_b(make_user, currency_uah, teacher_b):
    user = make_user(is_student=True, first_name="Bob", email="bob@mail.loc")
    profile = user.studentprofile
    profile.currency = currency_uah
    profile.save()
    profile.teacher.add(teacher_b)
    return profile


# --- own student profile -----------------------------------------------------

@pytest.mark.django_db
def test_student_profile_returns_own(auth_client, student_a):
    response = auth_client(student_a.user).get(STUDENT_PROFILE_URL)
    assert response.status_code == 200
    assert response.data["id"] == student_a.pk


@pytest.mark.django_db
def test_student_profile_is_404_without_one(auth_client, user):
    assert auth_client(user).get(STUDENT_PROFILE_URL).status_code == 404


@pytest.mark.django_db
def test_student_profile_is_404_for_a_teacher(auth_client, teacher):
    assert auth_client(teacher.user).get(STUDENT_PROFILE_URL).status_code == 404


@pytest.mark.django_db
def test_student_profile_is_read_only(auth_client, student_a):
    """Everything here is set by the school: plans, company, currency. The
    student's own editable field is meeting_url on the teacher's side."""
    response = auth_client(student_a.user).patch(
        STUDENT_PROFILE_URL,
        {"meeting_url": "https://meet.example/hijack"},
    )
    assert response.status_code == 405


@pytest.mark.django_db
def test_student_profile_tells_how_much_the_company_covers(auth_client, student_a, currency_uah):
    """The cabinet shows the coverage next to the balance, so the percent has to
    travel with the company. ``CompanyBriefSerializer`` deliberately leaves it
    out -- that one serves the admin, where a company is only a reference."""
    student_a.company = Company.objects.create(
        name="ACME", currency=currency_uah, coverage_percent=70,
    )
    student_a.save()

    response = auth_client(student_a.user).get(STUDENT_PROFILE_URL)

    assert response.status_code == 200
    assert response.data["company"] == {
        "id": student_a.company_id, "name": "ACME", "coverage_percent": 70,
    }


@pytest.mark.django_db
def test_a_student_outside_a_company_has_none(auth_client, student_a):
    """Nothing to render the coverage block from, and that is the common case."""
    response = auth_client(student_a.user).get(STUDENT_PROFILE_URL)

    assert response.data["company"] is None


# --- own teacher profile ------------------------------------------------------

@pytest.mark.django_db
def test_teacher_profile_returns_own(auth_client, teacher):
    response = auth_client(teacher.user).get(TEACHER_PROFILE_URL)
    assert response.status_code == 200
    assert response.data["id"] == teacher.pk


@pytest.mark.django_db
def test_teacher_profile_is_404_for_a_non_teacher(auth_client, user):
    assert auth_client(user).get(TEACHER_PROFILE_URL).status_code == 404


@pytest.mark.django_db
def test_teacher_profile_updates_the_two_own_fields(auth_client, teacher):
    # ``about_me`` is translated now: it reads back the active language and a
    # write names the column it belongs to.
    response = auth_client(teacher.user).patch(
        TEACHER_PROFILE_URL,
        {"about_me_en": "<p>Hello</p>", "experience_since": 2015},
    )
    assert response.status_code == 200

    teacher.refresh_from_db()
    assert teacher.about_me == "<p>Hello</p>"
    assert teacher.experience_since == 2015


@pytest.mark.django_db
def test_teacher_profile_sanitizes_about_me(auth_client, teacher):
    """about_me is rendered as HTML in the student's teacher card, so it is the
    one stored-XSS surface in the cabinet. The language columns are generated
    from the model and would be plain char fields, so the mixin is what carries
    the cleaning over to them."""
    response = auth_client(teacher.user).patch(
        TEACHER_PROFILE_URL,
        {"about_me_en": "<p>Hi</p><script>alert(1)</script>"},
    )
    assert response.status_code == 200

    teacher.refresh_from_db()
    assert "<script>" not in teacher.about_me
    assert "<p>Hi</p>" in teacher.about_me


@pytest.mark.django_db
def test_teacher_profile_rejects_an_impossible_year(auth_client, teacher):
    response = auth_client(teacher.user).patch(
        TEACHER_PROFILE_URL,
        {"experience_since": 1800},
    )
    assert response.status_code == 400
    assert "experience_since" in response.data


@pytest.mark.django_db
def test_teacher_cannot_change_their_own_grade_or_currency(
    auth_client, teacher, currency_uah, currency_usd, grade,
):
    """Grade and currency decide what the school pays the teacher, so they are
    read-only here — only an admin may touch them."""
    senior = TeacherGrade.objects.create(name="Senior")
    response = auth_client(teacher.user).patch(
        TEACHER_PROFILE_URL,
        {"grade": senior.pk, "currency": currency_usd.pk, "is_active": False},
    )
    assert response.status_code == 200

    teacher.refresh_from_db()
    assert teacher.grade_id == grade.pk
    assert teacher.currency_id == currency_uah.pk
    assert teacher.is_active is True


# --- teacher cards a student sees ---------------------------------------------

@pytest.mark.django_db
def test_teacher_cards_list_only_the_students_own(auth_client, student_a, teacher, teacher_b):
    response = auth_client(student_a.user).get(TEACHER_CARDS_URL)
    assert response.status_code == 200
    assert _ids(response) == [teacher.pk]


@pytest.mark.django_db
def test_teacher_card_of_an_unrelated_teacher_is_404(auth_client, student_a, teacher_b):
    response = auth_client(student_a.user).get(f"{TEACHER_CARDS_URL}{teacher_b.pk}/")
    assert response.status_code == 404


@pytest.mark.django_db
def test_teacher_cards_are_empty_without_a_teacher(auth_client, student, teacher):
    response = auth_client(student.user).get(TEACHER_CARDS_URL)
    assert response.status_code == 200
    assert _ids(response) == []


@pytest.mark.django_db
def test_teacher_card_hides_pay_related_fields(auth_client, student_a, teacher):
    """A student must not learn the teacher's grade, currency or balance."""
    response = auth_client(student_a.user).get(f"{TEACHER_CARDS_URL}{teacher.pk}/")
    assert response.status_code == 200
    for field in ("grade", "currency", "balance"):
        assert field not in response.data


@pytest.mark.django_db
def test_teacher_cards_are_read_only(auth_client, student_a):
    response = auth_client(student_a.user).post(TEACHER_CARDS_URL, {})
    assert response.status_code == 405


# --- students a teacher sees ---------------------------------------------------

@pytest.mark.django_db
def test_teacher_students_list_only_their_own(auth_client, teacher, student_a, student_b):
    response = auth_client(teacher.user).get(TEACHER_STUDENTS_URL)
    assert response.status_code == 200
    assert _ids(response) == [student_a.pk]


@pytest.mark.django_db
def test_another_teachers_student_is_404(auth_client, teacher, student_a, student_b):
    response = auth_client(teacher.user).get(f"{TEACHER_STUDENTS_URL}{student_b.pk}/")
    assert response.status_code == 404


@pytest.mark.django_db
def test_search_cannot_reach_another_teachers_student(
    auth_client, teacher, student_a, student_b,
):
    """Scoping has to hold with a filter backend in the chain too: the search
    runs on top of the queryset, not instead of it."""
    response = auth_client(teacher.user).get(TEACHER_STUDENTS_URL, {"search": "bob@mail.loc"})
    assert response.status_code == 200
    assert _ids(response) == []


@pytest.mark.django_db
def test_teacher_updates_their_students_meeting_url(auth_client, teacher, student_a):
    response = auth_client(teacher.user).patch(
        f"{TEACHER_STUDENTS_URL}{student_a.pk}/",
        {"meeting_url": "https://meet.example/room"},
    )
    assert response.status_code == 200

    student_a.refresh_from_db()
    assert student_a.meeting_url == "https://meet.example/room"


@pytest.mark.django_db
def test_teacher_cannot_update_another_teachers_student(
    auth_client, teacher, student_a, student_b,
):
    response = auth_client(teacher.user).patch(
        f"{TEACHER_STUDENTS_URL}{student_b.pk}/",
        {"meeting_url": "https://meet.example/hijack"},
    )
    assert response.status_code == 404

    student_b.refresh_from_db()
    assert student_b.meeting_url == ""


@pytest.mark.django_db
def test_teacher_students_is_empty_for_a_student(auth_client, student_a, student_b):
    """The viewset has no role permission class — the queryset is the only
    guard. A student hitting it must get nothing, not everyone."""
    response = auth_client(student_a.user).get(TEACHER_STUDENTS_URL)
    assert response.status_code == 200
    assert _ids(response) == []


@pytest.mark.django_db
@pytest.mark.parametrize("method", ["post", "delete"])
def test_teacher_students_allows_neither_create_nor_delete(
    auth_client, teacher, student_a, method,
):
    client = auth_client(teacher.user)
    url = TEACHER_STUDENTS_URL if method == "post" else f"{TEACHER_STUDENTS_URL}{student_a.pk}/"
    assert getattr(client, method)(url).status_code == 405
