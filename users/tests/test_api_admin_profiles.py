import pytest
from django.contrib.auth.models import Group
from django.urls import reverse

from companies.models import Company
from pricing.models import PersonalPlan
from users.models import StudentProfile, TeacherProfile, User

STUDENTS_URL = reverse("student-list")
TEACHERS_URL = reverse("teacher-list")

PASSWORD = "New-Pass-7kd"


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
    assert response.data["user"]["is_student"] is True

    created = User.objects.get(email="fresh@mail.loc")
    assert created.is_student is True
    assert created.check_password(PASSWORD)
    assert StudentProfile.objects.filter(user=created).exists()


@pytest.mark.django_db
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
def test_updating_a_student_cannot_mint_a_superuser(auth_client, make_staff, student):
    """The same hole on the update path: the right to edit a student must not
    be the right to promote them."""
    staff = make_staff("users.view_studentprofile", "users.change_studentprofile")
    url = reverse("student-detail", args=[student.pk])

    auth_client(staff).patch(url, {"user": {"is_superuser": True}}, format="json")

    student.user.refresh_from_db()
    assert student.user.is_superuser is False


@pytest.mark.django_db
def test_the_student_form_still_carries_the_admin_tab_fields(
    auth_client, make_staff, student_payload,
):
    """The form sets rights while the person is created, so these fields have
    to come back in the response — the dialog reads them into its defaults."""
    staff = make_staff("users.view_studentprofile", "users.add_studentprofile")
    response = auth_client(staff).post(STUDENTS_URL, student_payload, format="json")
    assert response.status_code == 201

    for field in ("is_staff", "is_superuser", "groups"):
        assert field in response.data["user"]


@pytest.mark.django_db
def test_granting_staff_and_groups_needs_the_user_right(
    auth_client, make_staff, student_payload,
):
    """``add_user`` is exactly the right this would need on the Users page, so
    holding it loses nothing: the same account could be made there."""
    group = Group.objects.create(name="Managers")
    student_payload["user"] = _nested_user(is_staff=True, groups=[group.pk])

    staff = make_staff(
        "users.view_studentprofile", "users.add_studentprofile", "users.add_user",
    )
    response = auth_client(staff).post(STUDENTS_URL, student_payload, format="json")
    assert response.status_code == 201

    created = User.objects.get(email="fresh@mail.loc")
    assert created.is_staff is True
    assert list(created.groups.all()) == [group]


@pytest.mark.django_db
def test_granting_staff_without_the_user_right_is_refused(
    auth_client, make_staff, student_payload,
):
    student_payload["user"] = _nested_user(is_staff=True)

    staff = make_staff("users.view_studentprofile", "users.add_studentprofile")
    response = auth_client(staff).post(STUDENTS_URL, student_payload, format="json")
    assert response.status_code == 400
    assert "is_staff" in response.data["user"]
    assert not User.objects.filter(email="fresh@mail.loc").exists()


@pytest.mark.django_db
def test_granting_superuser_needs_a_superuser_even_with_add_user(
    auth_client, make_staff, student_payload,
):
    student_payload["user"] = _nested_user(is_superuser=True)

    staff = make_staff(
        "users.view_studentprofile", "users.add_studentprofile", "users.add_user",
    )
    response = auth_client(staff).post(STUDENTS_URL, student_payload, format="json")
    assert response.status_code == 400
    assert "is_superuser" in response.data["user"]


@pytest.mark.django_db
def test_a_superuser_can_grant_superuser_while_creating(
    auth_client, make_staff, student_payload,
):
    student_payload["user"] = _nested_user(is_superuser=True, is_staff=True)

    response = auth_client(make_staff(superuser=True)).post(
        STUDENTS_URL, student_payload, format="json",
    )
    assert response.status_code == 201
    assert User.objects.get(email="fresh@mail.loc").is_superuser is True


@pytest.mark.django_db
def test_an_ordinary_save_is_not_blocked_by_the_guard(
    auth_client, make_staff, student_payload,
):
    """The dialog submits is_staff, is_superuser and groups on every save,
    including saves that never opened the Admin tab. Only a field whose value
    actually changes may be refused, or enrolling a student would need the
    right to administer users."""
    student_payload["user"] = _nested_user(is_staff=False, is_superuser=False, groups=[])

    staff = make_staff("users.view_studentprofile", "users.add_studentprofile")
    response = auth_client(staff).post(STUDENTS_URL, student_payload, format="json")
    assert response.status_code == 201


@pytest.mark.django_db
def test_raising_the_staff_flag_on_update_needs_the_change_right(
    auth_client, make_staff, student,
):
    url = reverse("student-detail", args=[student.pk])
    payload = {"user": {"is_staff": True}}

    blocked = make_staff("users.view_studentprofile", "users.change_studentprofile")
    assert auth_client(blocked).patch(url, payload, format="json").status_code == 400

    student.user.refresh_from_db()
    assert student.user.is_staff is False


@pytest.mark.django_db
def test_raising_the_staff_flag_on_update_works_with_the_change_right(
    auth_client, make_staff, student,
):
    allowed = make_staff(
        "users.view_studentprofile", "users.change_studentprofile", "users.change_user",
    )
    url = reverse("student-detail", args=[student.pk])

    response = auth_client(allowed).patch(url, {"user": {"is_staff": True}}, format="json")
    assert response.status_code == 200

    student.user.refresh_from_db()
    assert student.user.is_staff is True


@pytest.mark.django_db
def test_changing_groups_on_update_needs_the_change_right(auth_client, make_staff, student):
    group = Group.objects.create(name="Managers")
    url = reverse("student-detail", args=[student.pk])

    blocked = make_staff("users.view_studentprofile", "users.change_studentprofile")
    response = auth_client(blocked).patch(url, {"user": {"groups": [group.pk]}}, format="json")
    assert response.status_code == 400
    assert "groups" in response.data["user"]

    assert list(student.user.groups.all()) == []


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


@pytest.fixture
def twin_plan(currency_uah, language_en, lesson_type_personal):
    """A second plan under the same key as ``personal_plan``: legal to create,
    illegal to attach to the same owner."""
    return PersonalPlan.objects.create(
        name="Personal UAH, negotiated", currency=currency_uah,
        language=language_en, lesson_type=lesson_type_personal,
    )


@pytest.fixture
def group_plan(currency_uah, language_en, lesson_type_group):
    return PersonalPlan.objects.create(
        name="Group UAH", currency=currency_uah,
        language=language_en, lesson_type=lesson_type_group,
    )


@pytest.mark.django_db
def test_creating_a_student_rejects_two_plans_under_one_key(
    auth_client, make_staff, student_payload, personal_plan, twin_plan,
):
    """``SeatPriceResolver`` takes ``.first()`` among the student's plans, so a
    second plan under the same key would price the lesson by the plan's name."""
    student_payload["personal_plans"] = [personal_plan.pk, twin_plan.pk]

    staff = make_staff("users.view_studentprofile", "users.add_studentprofile")
    response = auth_client(staff).post(STUDENTS_URL, student_payload, format="json")
    assert response.status_code == 400
    assert "personal_plans" in response.data
    assert not User.objects.filter(email="fresh@mail.loc").exists()


@pytest.mark.django_db
def test_creating_a_student_accepts_a_plan_per_lesson_type(
    auth_client, make_staff, student_payload, personal_plan, group_plan,
):
    """One plan per lesson type is what the M2M is for."""
    student_payload["personal_plans"] = [personal_plan.pk, group_plan.pk]

    staff = make_staff("users.view_studentprofile", "users.add_studentprofile")
    response = auth_client(staff).post(STUDENTS_URL, student_payload, format="json")
    assert response.status_code == 201
    assert StudentProfile.objects.get(pk=response.data["id"]).personal_plans.count() == 2


@pytest.mark.django_db
def test_a_second_plan_for_a_key_cannot_be_attached_later(
    auth_client, make_staff, student, personal_plan, twin_plan,
):
    """The realistic way in: the student already has a negotiated tariff and
    someone attaches another one on top of it."""
    student.personal_plans.add(personal_plan)

    staff = make_staff("users.view_studentprofile", "users.change_studentprofile")
    url = reverse("student-detail", args=[student.pk])
    response = auth_client(staff).patch(
        url, {"personal_plans": [personal_plan.pk, twin_plan.pk]}, format="json",
    )
    assert response.status_code == 400
    assert list(student.personal_plans.all()) == [personal_plan]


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
    assert response.data["user"]["is_teacher"] is True

    created = User.objects.get(email="fresh@mail.loc")
    assert created.is_teacher is True
    assert TeacherProfile.objects.filter(user=created).exists()


@pytest.mark.django_db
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
    # The write names the language column: the base field only reads back the
    # active language. Asserting the paragraph survives too, or an ignored
    # payload would leave the field empty and pass the script check for free.
    teacher_payload["about_me_en"] = "<p>Hi</p><script>alert(1)</script>"

    response = auth_client(staff).post(TEACHERS_URL, teacher_payload, format="json")
    assert response.status_code == 201

    profile = TeacherProfile.objects.get(user__email="fresh@mail.loc")
    assert "<script>" not in profile.about_me
    assert "<p>Hi</p>" in profile.about_me


@pytest.mark.django_db
def test_teachers_cannot_be_deleted_at_all(auth_client, make_staff, teacher):
    staff = make_staff("users.view_teacherprofile", "users.delete_teacherprofile")
    url = reverse("teacher-detail", args=[teacher.pk])
    assert auth_client(staff).delete(url).status_code == 405
