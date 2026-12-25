from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from finance.models import TransactionCode
from finance.services import register_transaction
from lessons.models import Lesson
from lessons.services import LessonChangeStatus
from users.models import TeacherProfile

URL = reverse("teacher-report")


@pytest.fixture
def make_lesson(teacher, language_en, lesson_type_personal, duration_60):
    """Lessons straight through the ORM.

    The report is about aggregation, and going through the API would drag price
    resolution into every counting test — money has its own tests at the bottom.
    """

    def _make(*students, status=Lesson.Status.CONDUCTED, days_ago=0,
              lesson_type=None, duration=None, owner=None):
        lesson = Lesson.objects.create(
            teacher=owner or teacher,
            language=language_en,
            lesson_type=lesson_type or lesson_type_personal,
            duration=duration or duration_60,
            start_at=timezone.now() - timedelta(days=days_ago),
            status=status,
        )
        lesson.students.set(students)
        return lesson

    return _make


@pytest.fixture
def other_student(make_user, currency_uah):
    profile = make_user(is_student=True).studentprofile
    profile.currency = currency_uah
    profile.save()
    return profile


@pytest.fixture
def third_student(make_user, currency_uah):
    profile = make_user(is_student=True).studentprofile
    profile.currency = currency_uah
    profile.save()
    return profile


@pytest.fixture
def other_teacher(make_user, currency_uah, grade):
    profile = make_user(is_teacher=True).teacherprofile
    profile.currency = currency_uah
    profile.grade = grade
    profile.save()
    return profile


def _group(response, index=0):
    return response.data["groups"][index]


# --- the door --------------------------------------------------------------------------

@pytest.mark.django_db
def test_anonymous_is_turned_away(api_client):
    assert api_client.get(URL).status_code == 401


@pytest.mark.django_db
def test_a_student_has_no_report_here(auth_client, student):
    """The cabinet report is the teacher's; a student's own is a separate story."""
    assert auth_client(student.user).get(URL).status_code == 403


@pytest.mark.django_db
def test_a_teacher_flag_without_a_profile_is_a_404(auth_client, make_user):
    """IsTeacherUser only reads the flag, so a flag with no profile behind it has
    to be caught by the view itself."""
    user = make_user(is_teacher=True)
    TeacherProfile.objects.filter(user=user).delete()

    assert auth_client(user).get(URL).status_code == 404


@pytest.mark.django_db
def test_the_report_cannot_be_written_to(auth_client, teacher):
    assert auth_client(teacher.user).post(URL, {}).status_code == 405


# --- whose lessons ---------------------------------------------------------------------

@pytest.mark.django_db
def test_another_teachers_lessons_stay_out(auth_client, teacher, student,
                                           other_teacher, make_lesson):
    make_lesson(student, owner=other_teacher)

    response = auth_client(teacher.user).get(URL)

    assert response.data["groups"] == []


@pytest.mark.django_db
def test_the_scope_cannot_be_widened_by_a_parameter(auth_client, teacher, student,
                                                    other_teacher, make_lesson):
    """The teacher comes from the request and nowhere else: a teacher filter is
    not declared, so asking for somebody else's id changes nothing."""
    make_lesson(student, owner=other_teacher)

    response = auth_client(teacher.user).get(URL, {"teacher": other_teacher.pk})

    assert response.data["groups"] == []


# --- which statuses --------------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize(
    ("status", "counted"), [
        (Lesson.Status.CONDUCTED, True),
        (Lesson.Status.MISSED, True),
        (Lesson.Status.PLANNED, False),
        (Lesson.Status.ANNULLED, False),
    ],
)
def test_only_the_statuses_that_move_money_are_counted(auth_client, teacher, student,
                                                       make_lesson, status, counted):
    """A missed lesson charges the student and pays the teacher exactly like a
    conducted one, so the report cannot tell them apart."""
    make_lesson(student, status=status)

    response = auth_client(teacher.user).get(URL)

    assert bool(response.data["groups"]) is counted


# --- the period ------------------------------------------------------------------------

@pytest.mark.django_db
def test_the_default_period_is_the_current_month(auth_client, teacher, student, make_lesson):
    make_lesson(student)
    make_lesson(student, days_ago=40)

    response = auth_client(teacher.user).get(URL)

    assert _group(response)["lessons_total"] == 1


@pytest.mark.django_db
def test_an_explicit_period_cuts_off_what_is_outside(auth_client, teacher, student,
                                                     make_lesson):
    make_lesson(student)
    old = make_lesson(student, days_ago=40)
    taught_on = timezone.localdate(old.start_at)

    response = auth_client(teacher.user).get(
        URL, {"date_from": taught_on.isoformat(), "date_to": taught_on.isoformat()},
    )

    assert _group(response)["lessons_total"] == 1
    assert response.data["period"]["date_from"] == taught_on.isoformat()


@pytest.mark.django_db
def test_a_period_that_ends_before_it_starts_is_refused(auth_client, teacher):
    response = auth_client(teacher.user).get(
        URL, {"date_from": "2026-12-31", "date_to": "2026-12-01"},
    )

    assert response.status_code == 400
    assert "date_to" in response.data


# --- the tables ------------------------------------------------------------------------

@pytest.mark.django_db
def test_counts_are_grouped_by_duration(auth_client, teacher, student, make_lesson,
                                        duration_45):
    make_lesson(student)
    make_lesson(student)
    make_lesson(student, duration=duration_45)

    response = auth_client(teacher.user).get(URL)
    group = _group(response)

    assert group["durations"] == [45, 60]
    assert group["rows"][0]["counts"] == {"45": 1, "60": 2}


@pytest.mark.django_db
def test_durations_without_lessons_never_appear(auth_client, teacher, student,
                                                make_lesson, duration_45):
    """45 minutes exists in the reference book, but nothing was taught in it."""
    make_lesson(student)

    response = auth_client(teacher.user).get(URL)

    assert _group(response)["durations"] == [60]
    assert duration_45.minutes == 45


@pytest.mark.django_db
def test_lesson_types_do_not_blend(auth_client, teacher, student, make_lesson,
                                   lesson_type_group):
    make_lesson(student)
    make_lesson(student, lesson_type=lesson_type_group)

    response = auth_client(teacher.user).get(URL)
    names = [group["lesson_type"]["name"] for group in response.data["groups"]]

    assert names == ["Personal", "Small Group"]
    assert all(group["lessons_total"] == 1 for group in response.data["groups"])


@pytest.mark.django_db
def test_a_group_lesson_is_one_row_for_its_line_up(auth_client, teacher, student,
                                                   other_student, make_lesson,
                                                   lesson_type_group):
    """A row is who sat in the lesson, not one of them. Spread over a row per
    student the column would add up to two under a footer saying one, and the
    table would be arguing with itself."""
    make_lesson(student, other_student, lesson_type=lesson_type_group)

    response = auth_client(teacher.user).get(URL)
    group = _group(response)

    assert len(group["rows"]) == 1
    assert ({row["id"] for row in group["rows"][0]["students"]}
            == {student.pk, other_student.pk})
    assert group["rows"][0]["counts"] == {"60": 1}
    assert group["lessons"] == {"60": 1}
    assert group["lessons_total"] == 1


@pytest.mark.django_db
def test_a_different_line_up_is_a_different_row(auth_client, teacher, student,
                                                other_student, third_student,
                                                make_lesson, lesson_type_group):
    """Two people one week and three the next are two line-ups, and the table
    keeps them apart — otherwise a changed group would hide inside one row."""
    make_lesson(student, other_student, lesson_type=lesson_type_group)
    make_lesson(student, other_student, lesson_type=lesson_type_group)
    make_lesson(student, other_student, third_student, lesson_type=lesson_type_group)

    response = auth_client(teacher.user).get(URL)
    group = _group(response)

    assert sorted(row["counts"]["60"] for row in group["rows"]) == [1, 2]
    assert group["lessons_total"] == 3


@pytest.mark.django_db
def test_a_student_with_nothing_in_the_period_is_not_listed(auth_client, teacher, student,
                                                            other_student, make_lesson):
    make_lesson(student)

    response = auth_client(teacher.user).get(URL)
    rows = _group(response)["rows"]

    assert [[seat["id"] for seat in row["students"]] for row in rows] == [[student.pk]]
    assert other_student.pk not in [seat["id"] for row in rows for seat in row["students"]]


@pytest.mark.django_db
def test_a_lesson_with_no_participants_is_counted_but_has_no_row(auth_client, teacher,
                                                                 student, make_lesson):
    """Nobody was listed on it, yet the teacher gave it and was paid for it, so it
    belongs in the footer and nowhere else. The m2m is a LEFT JOIN, which is why
    it would otherwise arrive as a row with no student at all."""
    make_lesson(student)
    make_lesson()

    response = auth_client(teacher.user).get(URL)
    group = _group(response)

    assert group["lessons_total"] == 2
    assert len(group["rows"]) == 1


@pytest.mark.django_db
def test_an_empty_period_is_empty_and_not_an_error(auth_client, teacher):
    response = auth_client(teacher.user).get(URL)

    assert response.status_code == 200
    assert response.data["groups"] == []
    assert response.data["earned"] == []


@pytest.mark.django_db
def test_the_student_is_named_the_same_way_as_everywhere_else(auth_client, teacher,
                                                              student, make_lesson):
    """StudentBriefSerializer builds full_name from the user, so the report does
    not spell names its own way."""
    student.user.first_name = "Ivan"
    student.user.last_name = "Petrov"
    student.user.save(update_fields=["first_name", "last_name"])
    make_lesson(student)

    response = auth_client(teacher.user).get(URL)

    assert _group(response)["rows"][0]["students"] == [{"id": student.pk,
                                                        "full_name": "Ivan Petrov"}]


# --- the money -------------------------------------------------------------------------

@pytest.mark.django_db
def test_earned_is_what_the_lessons_accrued(auth_client, teacher, lesson, currency_uah):
    LessonChangeStatus(lesson, Lesson.Status.CONDUCTED).apply()

    response = auth_client(teacher.user).get(URL)

    assert response.data["earned"] == [{"currency": currency_uah.code, "amount": "300.00"}]


@pytest.mark.django_db
def test_a_reverted_lesson_leaves_neither_a_count_nor_money(auth_client, teacher, lesson):
    """Its accrual and its refund are both tied to it, and it is no longer in a
    charged status, so it drops out of the report whole."""
    LessonChangeStatus(lesson, Lesson.Status.CONDUCTED).apply()
    LessonChangeStatus(lesson, Lesson.Status.PLANNED).apply()

    response = auth_client(teacher.user).get(URL)

    assert response.data["groups"] == []
    assert response.data["earned"] == []


@pytest.mark.django_db
def test_a_lesson_conducted_twice_is_paid_once(auth_client, teacher, lesson):
    """Accrual, refund, accrual — the sum has to be one accrual, and it is,
    because the refund cancels its own row instead of being filtered out."""
    LessonChangeStatus(lesson, Lesson.Status.CONDUCTED).apply()
    LessonChangeStatus(lesson, Lesson.Status.PLANNED).apply()
    LessonChangeStatus(lesson, Lesson.Status.CONDUCTED).apply()

    response = auth_client(teacher.user).get(URL)

    assert response.data["earned"][0]["amount"] == "300.00"
    assert _group(response)["lessons_total"] == 1


@pytest.mark.django_db
def test_money_belongs_to_the_month_of_the_lesson(auth_client, teacher, lesson):
    """A lesson taught last month but marked today: the rows were written now, yet
    both the count and the money belong to the month it was taught."""
    lesson.start_at -= timedelta(days=40)
    lesson.save(update_fields=["start_at"])
    LessonChangeStatus(lesson, Lesson.Status.CONDUCTED).apply()

    client = auth_client(teacher.user)
    current = client.get(URL)

    assert current.data["groups"] == []
    assert current.data["earned"] == []

    taught_on = timezone.localdate(lesson.start_at).isoformat()
    past = client.get(URL, {"date_from": taught_on, "date_to": taught_on})

    assert past.data["earned"] == [{"currency": "UAH", "amount": "300.00"}]
    assert _group(past)["lessons_total"] == 1
    assert Decimal(past.data["earned"][0]["amount"]) == Decimal(300)


@pytest.mark.django_db
def test_a_payout_does_not_touch_what_the_lessons_earned(auth_client, teacher, lesson,
                                                         currency_uah):
    """``earned`` answers what the lessons brought in, not what moved through the
    account: a payout in the same period is the teacher taking the money out, and
    subtracting it would make the figure meaningless."""
    LessonChangeStatus(lesson, Lesson.Status.CONDUCTED).apply()
    register_transaction(teacher.account, Decimal(300), currency_uah,
                         TransactionCode.MANUAL_PAYOUT)

    response = auth_client(teacher.user).get(URL)

    assert response.data["earned"] == [{"currency": currency_uah.code, "amount": "300.00"}]
