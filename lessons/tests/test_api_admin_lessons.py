import pytest
from django.urls import reverse
from django.utils import timezone

from finance.models import Transaction
from lessons.models import Lesson

LIST_URL = reverse("lesson-list")


def _detail(pk):
    return reverse("lesson-detail", args=[pk])


def _change_status(pk):
    return f"{_detail(pk)}change-status/"


@pytest.fixture
def payload(teacher, student, language_en, lesson_type_personal, duration_60):
    return {
        "teacher": teacher.pk,
        "language": language_en.pk,
        "lesson_type": lesson_type_personal.pk,
        "duration": duration_60.pk,
        "start_at": timezone.now().isoformat(),
        "students": [student.pk],
        "topic": "Present perfect",
    }


# --- who gets in ----------------------------------------------------------------

@pytest.mark.django_db
def test_admin_lessons_reject_anonymous(api_client):
    assert api_client.get(LIST_URL).status_code == 401


@pytest.mark.django_db
def test_admin_lessons_reject_a_teacher_without_staff(auth_client, teacher):
    """A teacher manages lessons through their cabinet; the admin endpoint is
    not a wider door into the same data."""
    assert auth_client(teacher.user).get(LIST_URL).status_code == 403


@pytest.mark.django_db
def test_reading_requires_the_view_right(auth_client, make_staff):
    assert auth_client(make_staff()).get(LIST_URL).status_code == 403


@pytest.mark.django_db
def test_reading_works_with_the_view_right(auth_client, make_staff, lesson):
    staff = make_staff("lessons.view_lesson")
    response = auth_client(staff).get(LIST_URL)
    assert response.status_code == 200
    assert [row["id"] for row in response.data["results"]] == [lesson.pk]


# --- write rights -------------------------------------------------------------------

@pytest.mark.django_db
def test_creating_requires_the_add_right(auth_client, make_staff, payload):
    staff = make_staff("lessons.view_lesson")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 403
    assert not Lesson.objects.exists()


@pytest.mark.django_db
def test_creating_works_with_the_add_right(auth_client, make_staff, payload, teacher):
    staff = make_staff("lessons.view_lesson", "lessons.add_lesson")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 201

    created = Lesson.objects.get(pk=response.data["id"])
    assert created.teacher_id == teacher.pk
    assert created.status == Lesson.Status.PLANNED


@pytest.mark.django_db
def test_creating_rejects_an_empty_student_list(auth_client, make_staff, payload):
    """The count checks live in the shared base serializer, but both doors are
    worth pinning: an override in one of them must not reopen the other."""
    payload["students"] = []

    staff = make_staff("lessons.view_lesson", "lessons.add_lesson")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 400
    assert "students" in response.data
    assert not Lesson.objects.exists()


@pytest.mark.django_db
def test_updating_requires_the_change_right(auth_client, make_staff, lesson):
    staff = make_staff("lessons.view_lesson")
    assert auth_client(staff).patch(_detail(lesson.pk), {"topic": "New"}).status_code == 403


@pytest.mark.django_db
def test_status_is_read_only_on_a_plain_update(auth_client, make_staff, lesson):
    """Writing the field directly would skip the money entirely, so the admin
    serializer keeps it read-only and the action is the only way."""
    staff = make_staff("lessons.view_lesson", "lessons.change_lesson")
    response = auth_client(staff).patch(
        _detail(lesson.pk), {"status": Lesson.Status.CONDUCTED}, format="json",
    )
    assert response.status_code == 200

    lesson.refresh_from_db()
    assert lesson.status == Lesson.Status.PLANNED
    assert not Transaction.objects.exists()


@pytest.mark.django_db
def test_lesson_price_is_read_only(auth_client, make_staff, lesson):
    staff = make_staff("lessons.view_lesson", "lessons.change_lesson")
    response = auth_client(staff).patch(
        _detail(lesson.pk), {"lesson_price": "1.00"}, format="json",
    )
    assert response.status_code == 200

    lesson.refresh_from_db()
    assert lesson.lesson_price is None


# --- delete ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_deleting_requires_the_delete_right(auth_client, make_staff, lesson):
    staff = make_staff("lessons.view_lesson")
    assert auth_client(staff).delete(_detail(lesson.pk)).status_code == 403


@pytest.mark.django_db
def test_a_planned_lesson_can_be_deleted(auth_client, make_staff, lesson):
    staff = make_staff("lessons.view_lesson", "lessons.delete_lesson")
    assert auth_client(staff).delete(_detail(lesson.pk)).status_code == 204
    assert not Lesson.objects.filter(pk=lesson.pk).exists()


@pytest.mark.django_db
def test_a_conducted_lesson_cannot_be_deleted(auth_client, make_staff, lesson):
    lesson.status = Lesson.Status.CONDUCTED
    lesson.save(update_fields=["status"])

    staff = make_staff("lessons.view_lesson", "lessons.delete_lesson")
    assert auth_client(staff).delete(_detail(lesson.pk)).status_code == 403
    assert Lesson.objects.filter(pk=lesson.pk).exists()


# --- change status ------------------------------------------------------------------------

@pytest.mark.django_db
def test_change_status_moves_the_money(auth_client, make_staff, lesson):
    staff = make_staff("lessons.view_lesson", "lessons.change_lesson")
    response = auth_client(staff).post(
        _change_status(lesson.pk), {"status": Lesson.Status.CONDUCTED},
    )
    assert response.status_code == 200
    assert response.data["status"] == Lesson.Status.CONDUCTED

    lesson.refresh_from_db()
    assert lesson.lesson_price is not None
    assert lesson.lesson_currency_id is not None
    assert lesson.transactions.count() == 2


@pytest.mark.django_db
def test_reverting_a_conducted_lesson_nets_the_money_out(
    auth_client, make_staff, lesson, student, teacher,
):
    staff = make_staff("lessons.view_lesson", "lessons.change_lesson")
    client = auth_client(staff)
    client.post(_change_status(lesson.pk), {"status": Lesson.Status.CONDUCTED})
    client.post(_change_status(lesson.pk), {"status": Lesson.Status.PLANNED})

    assert student.account.balance == 0
    assert teacher.account.balance == 0

    lesson.refresh_from_db()
    assert lesson.lesson_price is None


@pytest.mark.django_db
def test_change_status_refuses_a_forbidden_transition(auth_client, make_staff, lesson):
    staff = make_staff("lessons.view_lesson", "lessons.change_lesson")
    client = auth_client(staff)
    client.post(_change_status(lesson.pk), {"status": Lesson.Status.ANNULLED})

    response = client.post(_change_status(lesson.pk), {"status": Lesson.Status.CONDUCTED})
    assert response.status_code == 400
    assert "status" in response.data


@pytest.mark.django_db
def test_change_status_rejects_a_non_staff_user(auth_client, user, lesson):
    response = auth_client(user).post(
        _change_status(lesson.pk), {"status": Lesson.Status.CONDUCTED},
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_change_status_requires_a_right_on_lessons(auth_client, make_staff, lesson):
    """A POST on a DRF action maps to the ``add`` right, so an action that really
    means "change" has to name its own — the same trap ``CanChangeUser`` handles
    for users. Without ``CanChangeLesson`` here, any staff member could charge a
    student and accrue a teacher."""
    staff = make_staff()
    response = auth_client(staff).post(
        _change_status(lesson.pk), {"status": Lesson.Status.CONDUCTED},
    )
    assert response.status_code == 403

    lesson.refresh_from_db()
    assert lesson.status == Lesson.Status.PLANNED
    assert not Transaction.objects.exists()


# --- search and filters -----------------------------------------------------------------------

@pytest.mark.django_db
def test_search_finds_a_lesson_by_topic(auth_client, make_staff, lesson):
    lesson.topic = "Conditionals"
    lesson.save(update_fields=["topic"])

    staff = make_staff("lessons.view_lesson")
    response = auth_client(staff).get(LIST_URL, {"search": "Conditional"})
    assert response.status_code == 200
    assert [row["id"] for row in response.data["results"]] == [lesson.pk]


@pytest.mark.django_db
def test_filtering_by_status(auth_client, make_staff, lesson):
    staff = make_staff("lessons.view_lesson")
    client = auth_client(staff)

    assert client.get(LIST_URL, {"status": Lesson.Status.PLANNED}).data["count"] == 1
    assert client.get(LIST_URL, {"status": Lesson.Status.MISSED}).data["count"] == 0
