import pytest
from django.urls import reverse
from django.utils import timezone

from lessons.models import Lesson

LIST_URL = reverse("student-lesson-list")


def _detail(pk):
    return reverse("student-lesson-detail", args=[pk])


def _ids(response):
    return [row["id"] for row in response.data["results"]]


@pytest.fixture
def other_student(make_user, currency_uah):
    user = make_user(is_student=True, first_name="Bob")
    profile = user.studentprofile
    profile.currency = currency_uah
    profile.save()
    return profile


@pytest.fixture
def other_lesson(teacher, other_student, language_en, lesson_type_personal, duration_60):
    """A lesson of someone else's — what "sees only their own" must exclude."""
    lesson = Lesson.objects.create(
        teacher=teacher,
        language=language_en,
        lesson_type=lesson_type_personal,
        duration=duration_60,
        start_at=timezone.now(),
        status=Lesson.Status.PLANNED,
        topic="Someone else",
    )
    lesson.students.add(other_student)
    return lesson


@pytest.mark.django_db
def test_student_lessons_reject_anonymous(api_client):
    assert api_client.get(LIST_URL).status_code == 401


@pytest.mark.django_db
def test_student_sees_only_their_own_lessons(auth_client, student, lesson, other_lesson):
    response = auth_client(student.user).get(LIST_URL)
    assert response.status_code == 200
    assert _ids(response) == [lesson.pk]


@pytest.mark.django_db
def test_another_students_lesson_is_404(auth_client, student, other_lesson):
    assert auth_client(student.user).get(_detail(other_lesson.pk)).status_code == 404


@pytest.mark.django_db
def test_the_students_filter_cannot_reach_another_student(
    auth_client, student, lesson, other_lesson, other_student,
):
    """LessonFilter runs on top of the scoped queryset, not instead of it: asking
    for someone else's id by hand must return nothing, not their lessons."""
    response = auth_client(student.user).get(LIST_URL, {"students": other_student.pk})
    assert response.status_code == 200
    assert _ids(response) == []


@pytest.mark.django_db
def test_status_filter_stays_inside_the_scope(
    auth_client, student, lesson, other_lesson,
):
    response = auth_client(student.user).get(LIST_URL, {"status": Lesson.Status.PLANNED})
    assert response.status_code == 200
    assert _ids(response) == [lesson.pk]


@pytest.mark.django_db
def test_a_teacher_gets_an_empty_student_list(auth_client, teacher, lesson):
    """The viewset has no role permission class — the queryset is the only
    guard, and for a teacher it has to come back empty."""
    response = auth_client(teacher.user).get(LIST_URL)
    assert response.status_code == 200
    assert _ids(response) == []


@pytest.mark.django_db
def test_detail_shows_the_fields_a_student_needs(auth_client, student, lesson):
    lesson.meeting_url = "https://meet.example/room"
    lesson.homework = "Read chapter 3"
    lesson.save(update_fields=["meeting_url", "homework"])

    response = auth_client(student.user).get(_detail(lesson.pk))
    assert response.status_code == 200
    assert response.data["meeting_url"] == "https://meet.example/room"
    assert response.data["homework"] == "Read chapter 3"


@pytest.mark.django_db
def test_the_list_row_stays_compact(auth_client, student, lesson):
    """Notes and the meeting link are detail-only — the list is a schedule."""
    response = auth_client(student.user).get(LIST_URL)
    row = response.data["results"][0]
    for field in ("notes", "homework", "meeting_url"):
        assert field not in row


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("method", "detail"),
    [("post", False), ("patch", True), ("put", True), ("delete", True)],
)
def test_students_cannot_write_their_lessons(auth_client, student, lesson, method, detail):
    """A student reads the schedule; everything about a lesson is the teacher's
    or the administrator's to change."""
    client = auth_client(student.user)
    url = _detail(lesson.pk) if detail else LIST_URL
    assert getattr(client, method)(url, {"topic": "hijack"}).status_code == 405
