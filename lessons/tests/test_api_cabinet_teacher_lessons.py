import pytest
from django.urls import reverse
from django.utils import timezone

from finance.models import Transaction
from lessons.models import Lesson

LIST_URL = reverse("teacher-lesson-list")


def _detail(pk):
    return reverse("teacher-lesson-detail", args=[pk])


def _change_status(pk):
    return f"{_detail(pk)}change-status/"


def _ids(response):
    return [row["id"] for row in response.data["results"]]


def _student_of(teacher, make_user, currency):
    """One more student on this teacher's list, in the given currency."""
    profile = make_user(is_student=True).studentprofile
    profile.currency = currency
    profile.save()
    profile.teacher.add(teacher)
    return profile


@pytest.fixture
def own_student(student, teacher):
    """A student of this teacher — the serializer limits the choices to these."""
    student.teacher.add(teacher)
    return student


@pytest.fixture
def other_teacher(make_user, currency_uah, grade):
    user = make_user(is_teacher=True, first_name="Bea")
    profile = user.teacherprofile
    profile.currency = currency_uah
    profile.grade = grade
    profile.save()
    return profile


@pytest.fixture
def other_student(make_user, currency_uah, other_teacher):
    user = make_user(is_student=True, first_name="Bob")
    profile = user.studentprofile
    profile.currency = currency_uah
    profile.save()
    profile.teacher.add(other_teacher)
    return profile


@pytest.fixture
def other_lesson(other_teacher, other_student, language_en, lesson_type_personal, duration_60):
    lesson = Lesson.objects.create(
        teacher=other_teacher,
        language=language_en,
        lesson_type=lesson_type_personal,
        duration=duration_60,
        start_at=timezone.now(),
        topic="Someone else",
    )
    lesson.students.add(other_student)
    return lesson


@pytest.fixture
def payload(language_en, lesson_type_personal, duration_60, own_student):
    return {
        "language": language_en.pk,
        "lesson_type": lesson_type_personal.pk,
        "duration": duration_60.pk,
        "start_at": timezone.now().isoformat(),
        "students": [own_student.pk],
        "topic": "Present perfect",
    }


# --- who gets in ---------------------------------------------------------------

@pytest.mark.django_db
def test_teacher_lessons_reject_anonymous(api_client):
    assert api_client.get(LIST_URL).status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize("who", ["plain", "student"])
def test_teacher_lessons_reject_a_non_teacher(auth_client, user, student, who):
    actor = user if who == "plain" else student.user
    assert auth_client(actor).get(LIST_URL).status_code == 403


# --- scope -----------------------------------------------------------------------

@pytest.mark.django_db
def test_teacher_sees_only_their_own_lessons(auth_client, teacher, lesson, other_lesson):
    response = auth_client(teacher.user).get(LIST_URL)
    assert response.status_code == 200
    assert _ids(response) == [lesson.pk]


@pytest.mark.django_db
def test_another_teachers_lesson_is_404(auth_client, teacher, other_lesson):
    assert auth_client(teacher.user).get(_detail(other_lesson.pk)).status_code == 404


@pytest.mark.django_db
def test_another_teachers_lesson_cannot_be_edited(auth_client, teacher, other_lesson):
    response = auth_client(teacher.user).patch(_detail(other_lesson.pk), {"topic": "hijack"})
    assert response.status_code == 404

    other_lesson.refresh_from_db()
    assert other_lesson.topic == "Someone else"


# --- create -------------------------------------------------------------------------

@pytest.mark.django_db
def test_create_assigns_the_lesson_to_the_signed_in_teacher(
    auth_client, teacher, other_teacher, payload,
):
    """``teacher`` is read-only and injected by the view, so naming someone else
    in the payload must not plant a lesson in their schedule."""
    payload["teacher"] = other_teacher.pk
    response = auth_client(teacher.user).post(LIST_URL, payload, format="json")
    assert response.status_code == 201

    created = Lesson.objects.get(pk=response.data["id"])
    assert created.teacher_id == teacher.pk


@pytest.mark.django_db
def test_create_rejects_another_teachers_student(
    auth_client, teacher, payload, other_student,
):
    """The student list is narrowed to the teacher's own in the serializer: with
    ten teachers and twenty students each, picking a stranger must not be
    possible even by sending the id by hand."""
    payload["students"] = [other_student.pk]
    response = auth_client(teacher.user).post(LIST_URL, payload, format="json")
    assert response.status_code == 400
    assert "students" in response.data


@pytest.mark.django_db
def test_create_requires_at_least_one_student(auth_client, teacher, payload):
    """A lesson with nobody in it has no price and no point. The forms block it
    with a zod min(1), but the API has to hold on its own: the count checks run
    whenever a lesson type is known, empty list included."""
    payload["students"] = []
    response = auth_client(teacher.user).post(LIST_URL, payload, format="json")
    assert response.status_code == 400
    assert "students" in response.data
    assert not Lesson.objects.exists()


@pytest.mark.django_db
def test_a_personal_lesson_takes_exactly_one_student(
    auth_client, teacher, payload, own_student, make_user, currency_uah,
):
    second = _student_of(teacher, make_user, currency_uah)
    payload["students"] = [own_student.pk, second.pk]
    response = auth_client(teacher.user).post(LIST_URL, payload, format="json")
    assert response.status_code == 400
    assert "students" in response.data


@pytest.mark.django_db
def test_a_group_lesson_needs_its_minimum(
    auth_client, teacher, payload, own_student, lesson_type_group,
):
    """Small Group is seeded with min 2, so one student is not a group."""
    payload["lesson_type"] = lesson_type_group.pk
    response = auth_client(teacher.user).post(LIST_URL, payload, format="json")
    assert response.status_code == 400
    assert "students" in response.data


@pytest.mark.django_db
def test_a_group_lesson_refuses_more_than_its_maximum(
    auth_client, teacher, payload, lesson_type_group, make_user, currency_uah,
):
    """Small Group is seeded with max 6."""
    students = [_student_of(teacher, make_user, currency_uah).pk for _ in range(7)]

    payload["lesson_type"] = lesson_type_group.pk
    payload["students"] = students
    response = auth_client(teacher.user).post(LIST_URL, payload, format="json")
    assert response.status_code == 400
    assert "students" in response.data


@pytest.mark.django_db
def test_students_of_one_lesson_must_share_a_currency(
    auth_client, teacher, payload, own_student, lesson_type_group, currency_usd, make_user,
):
    """One lesson produces one charge per participant in one currency, so a
    mixed group has no single price at all."""
    second = _student_of(teacher, make_user, currency_usd)
    payload["lesson_type"] = lesson_type_group.pk
    payload["students"] = [own_student.pk, second.pk]

    response = auth_client(teacher.user).post(LIST_URL, payload, format="json")
    assert response.status_code == 400
    assert "students" in response.data


@pytest.mark.django_db
def test_create_sanitizes_the_notes(auth_client, teacher, payload):
    payload["notes"] = "<p>Fine</p><script>alert(1)</script>"
    response = auth_client(teacher.user).post(LIST_URL, payload, format="json")
    assert response.status_code == 201

    created = Lesson.objects.get(pk=response.data["id"])
    assert "<script>" not in created.notes


# --- update ----------------------------------------------------------------------

@pytest.mark.django_db
def test_a_planned_lesson_is_fully_editable(auth_client, teacher, lesson, duration_45):
    response = auth_client(teacher.user).patch(
        _detail(lesson.pk), {"topic": "New topic", "duration": duration_45.pk}, format="json",
    )
    assert response.status_code == 200

    lesson.refresh_from_db()
    assert lesson.topic == "New topic"
    assert lesson.duration_id == duration_45.pk


@pytest.mark.django_db
def test_a_conducted_lesson_only_takes_the_lesson_record(
    auth_client, teacher, lesson, duration_45,
):
    """Once money has moved, the facts that priced the lesson are frozen: the
    teacher may still write up what happened, nothing else."""
    lesson.status = Lesson.Status.CONDUCTED
    lesson.save(update_fields=["status"])
    before = lesson.duration_id

    response = auth_client(teacher.user).patch(
        _detail(lesson.pk),
        {"topic": "Written up", "homework": "Page 20", "duration": duration_45.pk},
        format="json",
    )
    assert response.status_code == 200

    lesson.refresh_from_db()
    assert lesson.topic == "Written up"
    assert lesson.homework == "Page 20"
    assert lesson.duration_id == before


@pytest.mark.django_db
def test_status_cannot_be_changed_by_a_plain_update(auth_client, teacher, lesson):
    """Status is read-only here: moving it has to go through change-status,
    which is the only path that also moves the money."""
    response = auth_client(teacher.user).patch(
        _detail(lesson.pk), {"status": Lesson.Status.CONDUCTED}, format="json",
    )
    assert response.status_code == 200

    lesson.refresh_from_db()
    assert lesson.status == Lesson.Status.PLANNED
    assert not Transaction.objects.exists()


# --- delete ------------------------------------------------------------------------

@pytest.mark.django_db
def test_a_planned_lesson_can_be_deleted(auth_client, teacher, lesson):
    assert auth_client(teacher.user).delete(_detail(lesson.pk)).status_code == 204
    assert not Lesson.objects.filter(pk=lesson.pk).exists()


@pytest.mark.django_db
def test_a_conducted_lesson_cannot_be_deleted(auth_client, teacher, lesson):
    lesson.status = Lesson.Status.CONDUCTED
    lesson.save(update_fields=["status"])

    assert auth_client(teacher.user).delete(_detail(lesson.pk)).status_code == 403
    assert Lesson.objects.filter(pk=lesson.pk).exists()


@pytest.mark.django_db
def test_a_lesson_with_transactions_cannot_be_deleted(auth_client, teacher, lesson):
    """Reverting a conducted lesson leaves the charge and its refund behind, so
    the row is planned again but still referenced by money."""
    client = auth_client(teacher.user)
    client.post(_change_status(lesson.pk), {"status": Lesson.Status.CONDUCTED})
    client.post(_change_status(lesson.pk), {"status": Lesson.Status.PLANNED})

    lesson.refresh_from_db()
    assert lesson.status == Lesson.Status.PLANNED
    assert lesson.transactions.exists()
    assert client.delete(_detail(lesson.pk)).status_code == 403


# --- change status --------------------------------------------------------------------

@pytest.mark.django_db
def test_change_status_conducts_the_lesson_and_moves_money(auth_client, teacher, lesson):
    response = auth_client(teacher.user).post(
        _change_status(lesson.pk), {"status": Lesson.Status.CONDUCTED},
    )
    assert response.status_code == 200
    assert response.data["status"] == Lesson.Status.CONDUCTED

    lesson.refresh_from_db()
    assert lesson.lesson_price is not None
    assert lesson.transactions.count() == 2


@pytest.mark.django_db
def test_change_status_refuses_a_forbidden_transition(auth_client, teacher, lesson):
    """Annulled is the soft delete, and the way back goes through planned on
    purpose — reviving a voided lesson straight into a charged state would move
    money in one unnoticed click."""
    client = auth_client(teacher.user)
    client.post(_change_status(lesson.pk), {"status": Lesson.Status.ANNULLED})

    response = client.post(_change_status(lesson.pk), {"status": Lesson.Status.CONDUCTED})
    assert response.status_code == 400
    assert "status" in response.data

    lesson.refresh_from_db()
    assert lesson.status == Lesson.Status.ANNULLED


@pytest.mark.django_db
def test_change_status_refuses_an_unknown_status(auth_client, teacher, lesson):
    response = auth_client(teacher.user).post(_change_status(lesson.pk), {"status": "paid"})
    assert response.status_code == 400


@pytest.mark.django_db
def test_change_status_on_another_teachers_lesson_is_404(
    auth_client, teacher, other_lesson,
):
    response = auth_client(teacher.user).post(
        _change_status(other_lesson.pk), {"status": Lesson.Status.CONDUCTED},
    )
    assert response.status_code == 404

    other_lesson.refresh_from_db()
    assert other_lesson.status == Lesson.Status.PLANNED


@pytest.mark.django_db
def test_change_status_rejects_a_non_teacher(auth_client, student, lesson):
    response = auth_client(student.user).post(
        _change_status(lesson.pk), {"status": Lesson.Status.CONDUCTED},
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_allowed_transitions_come_from_the_backend(auth_client, teacher, lesson):
    """The UI builds its status menu from this field instead of keeping a second
    copy of the transition table."""
    client = auth_client(teacher.user)

    planned = client.get(_detail(lesson.pk))
    assert planned.data["allowed_transitions"] == [
        Lesson.Status.CONDUCTED, Lesson.Status.MISSED, Lesson.Status.ANNULLED,
    ]

    client.post(_change_status(lesson.pk), {"status": Lesson.Status.ANNULLED})
    annulled = client.get(_detail(lesson.pk))
    assert annulled.data["allowed_transitions"] == [Lesson.Status.PLANNED]
