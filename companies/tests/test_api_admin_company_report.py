from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from companies.models import Company
from finance.models import TransactionCode
from finance.services import register_transaction
from lessons.models import Lesson
from lessons.services import LessonChangeStatus


def _url(company):
    return reverse("company-report", args=[company.pk])


def _group(response, index=0):
    return response.data["groups"][index]


@pytest.fixture
def company(currency_uah, personal_plan):
    """A company that covers half of its people's lessons.

    ``personal_plan`` is the UAH/English/Personal grid with 400 for an hour, so a
    seat splits into 200 for the company and 200 for the student — that is what
    makes ``SeatPriceResolver`` answer with ``PriceSource.COMPANY`` at all.
    """
    company = Company.objects.create(name="ACME", currency=currency_uah,
                                     coverage_percent=50)
    company.personal_plans.add(personal_plan)
    company.refresh_from_db()  # the signal opened the account
    return company


@pytest.fixture
def make_student(make_user, currency_uah):
    def _make(company=None):
        profile = make_user(is_student=True).studentprofile
        profile.currency = currency_uah
        profile.company = company
        profile.save()
        return profile

    return _make


@pytest.fixture
def employee(company, make_student):
    return make_student(company)


@pytest.fixture
def colleague(company, make_student):
    return make_student(company)


@pytest.fixture
def stranger(make_student):
    """A student of nobody's, to sit in the same group lesson."""
    return make_student()


@pytest.fixture
def make_lesson(teacher, language_en, lesson_type_personal, duration_60):
    """Lessons straight through the ORM, like the teacher report's own tests.

    What puts a lesson into a company's report is a charge on its account, not
    the price engine, so counting tests write that charge themselves. The engine
    is exercised at the bottom, where the money is the subject.
    """

    def _make(*students, status=Lesson.Status.CONDUCTED, days_ago=0,
              lesson_type=None, duration=None):
        lesson = Lesson.objects.create(
            teacher=teacher,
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
def charge(currency_uah):
    """One seat's charge on an account, the way the lesson service writes it."""

    def _charge(account, lesson, amount=200):
        return register_transaction(account, Decimal(amount), currency_uah,
                                    TransactionCode.LESSON_CHARGE, lesson)

    return _charge


# --- the door --------------------------------------------------------------------------

@pytest.mark.django_db
def test_anonymous_is_turned_away(api_client, company):
    assert api_client.get(_url(company)).status_code == 401


@pytest.mark.django_db
def test_a_student_has_no_business_here(auth_client, student, company):
    assert auth_client(student.user).get(_url(company)).status_code == 403


@pytest.mark.django_db
def test_reading_requires_the_view_right(auth_client, make_staff, company):
    assert auth_client(make_staff()).get(_url(company)).status_code == 403


@pytest.mark.django_db
def test_the_view_right_on_the_company_is_enough(auth_client, make_staff, company):
    """The report is the company read through another lens, so it is let in by the
    right to the company itself — there is no report model to hold a right of."""
    response = auth_client(make_staff("companies.view_company")).get(_url(company))

    assert response.status_code == 200


@pytest.mark.django_db
def test_the_report_cannot_be_written_to(auth_client, make_staff, company):
    """Every right there is, and the answer is still that there is nothing to
    write here: the action declares GET and nothing else."""
    staff = make_staff("companies.view_company", "companies.add_company",
                       "companies.change_company")

    assert auth_client(staff).post(_url(company), {}).status_code == 405


# --- whose lessons ---------------------------------------------------------------------

@pytest.fixture
def staff_client(auth_client, make_staff):
    return auth_client(make_staff("companies.view_company"))


@pytest.mark.django_db
def test_a_lesson_nobody_charged_the_company_for_stays_out(staff_client, company,
                                                           employee, make_lesson):
    """Its own employee sat in it, but the company was not billed — the seat went
    on a plan of the student's own. Counting it would leave the tables describing
    lessons the money below them knows nothing about."""
    make_lesson(employee)

    response = staff_client.get(_url(company))

    assert response.data["groups"] == []
    assert response.data["totals"] == []


@pytest.mark.django_db
def test_another_companys_lesson_stays_out(staff_client, company, currency_uah,
                                           make_student, make_lesson, charge):
    other = Company.objects.create(name="Globex", currency=currency_uah)
    other.refresh_from_db()
    lesson = make_lesson(make_student(other))
    charge(other.account, lesson)

    response = staff_client.get(_url(company))

    assert response.data["groups"] == []


@pytest.mark.django_db
def test_somebody_elses_employee_is_not_shown_in_a_shared_lesson(staff_client, company,
                                                                 employee, stranger,
                                                                 make_lesson, charge,
                                                                 lesson_type_group):
    """A group lesson may seat someone from outside, and that person is nobody to
    show here. The lesson itself stays — the company did pay for its own seat."""
    lesson = make_lesson(employee, stranger, lesson_type=lesson_type_group)
    charge(company.account, lesson)

    response = staff_client.get(_url(company))
    group = _group(response)

    assert [seat["id"] for seat in group["rows"][0]["students"]] == [employee.pk]
    assert group["lessons_total"] == 1
    assert response.data["totals"][0]["seats"] == 1


# --- the period ------------------------------------------------------------------------

@pytest.mark.django_db
def test_the_default_period_is_the_current_month(staff_client, company, employee,
                                                 make_lesson, charge):
    charge(company.account, make_lesson(employee))
    charge(company.account, make_lesson(employee, days_ago=40))

    response = staff_client.get(_url(company))

    assert _group(response)["lessons_total"] == 1


@pytest.mark.django_db
def test_a_period_that_ends_before_it_starts_is_refused(staff_client, company):
    response = staff_client.get(_url(company),
                                {"date_from": "2026-12-31", "date_to": "2026-12-01"})

    assert response.status_code == 400
    assert "date_to" in response.data


# --- the tables ------------------------------------------------------------------------

@pytest.mark.django_db
def test_a_group_lesson_is_one_row_for_its_line_up(staff_client, company, employee,
                                                   colleague, make_lesson, charge,
                                                   lesson_type_group):
    """Two seats, one lesson, one row. Spread over a row per employee the column
    would add up to two under a footer saying one."""
    lesson = make_lesson(employee, colleague, lesson_type=lesson_type_group)
    charge(company.account, lesson)
    charge(company.account, lesson)

    response = staff_client.get(_url(company))
    group = _group(response)

    assert len(group["rows"]) == 1
    assert {seat["id"] for seat in group["rows"][0]["students"]} == {employee.pk,
                                                                    colleague.pk}
    assert group["rows"][0]["counts"] == {"60": 1}
    assert group["lessons_total"] == 1


@pytest.mark.django_db
def test_durations_do_not_blend_in_the_totals(staff_client, company, employee,
                                              make_lesson, charge, duration_45):
    """An hour and three quarters of one are two lines of an invoice. Added into
    one they are neither: the count no longer says what was taught, and the sum no
    longer says what either of them cost."""
    charge(company.account, make_lesson(employee), 200)
    charge(company.account, make_lesson(employee), 200)
    charge(company.account, make_lesson(employee, duration=duration_45), 150)

    response = staff_client.get(_url(company))

    assert [(total["minutes"], total["seats"]) for total in response.data["totals"]] == [
        (45, 1), (60, 2),
    ]
    assert [total["amounts"][0]["amount"] for total in response.data["totals"]] == [
        "-150.00", "-400.00",
    ]


@pytest.mark.django_db
def test_lesson_types_do_not_blend_in_the_totals(staff_client, company, employee,
                                                 make_lesson, charge, lesson_type_group):
    charge(company.account, make_lesson(employee))
    charge(company.account, make_lesson(employee, lesson_type=lesson_type_group))

    names = [total["lesson_type"]["name"]
             for total in staff_client.get(_url(company)).data["totals"]]

    assert names == ["Personal", "Small Group"]


@pytest.mark.django_db
def test_the_totals_add_up_to_what_was_charged(staff_client, company, employee,
                                               make_lesson, charge, duration_45):
    charge(company.account, make_lesson(employee), 200)
    charge(company.account, make_lesson(employee, duration=duration_45), 150)

    response = staff_client.get(_url(company))
    lines = sum(Decimal(total["amounts"][0]["amount"]) for total in response.data["totals"])

    assert Decimal(response.data["charged"][0]["amount"]) == lines == Decimal("-350.00")


@pytest.mark.django_db
def test_an_empty_period_is_empty_and_not_an_error(staff_client, company):
    response = staff_client.get(_url(company))

    assert response.status_code == 200
    assert response.data["groups"] == []
    assert response.data["totals"] == []
    assert response.data["charged"] == []


@pytest.mark.django_db
def test_a_company_without_an_account_is_empty_and_not_an_error(staff_client, company):
    """An account is opened by a signal, so this is a company from before that or
    one whose account was taken away. It has paid for nothing, which is an answer
    and not a failure."""
    Company.objects.filter(pk=company.pk).update(account=None)

    response = staff_client.get(_url(company))

    assert response.status_code == 200
    assert response.data["charged"] == []


# --- the money -------------------------------------------------------------------------

@pytest.mark.django_db
def test_charged_is_the_company_half_of_the_seat(staff_client, company, employee,
                                                 teacher_rate, make_lesson, currency_uah):
    """End to end through the price engine: 400 for the hour, 50% coverage, so the
    company's account is charged 200 and the student's the other 200."""
    lesson = make_lesson(employee, status=Lesson.Status.PLANNED)
    LessonChangeStatus(lesson, Lesson.Status.CONDUCTED).apply()

    response = staff_client.get(_url(company))

    assert response.data["charged"] == [{"currency": currency_uah.code,
                                         "amount": "-200.00"}]
    assert response.data["totals"][0]["seats"] == 1


@pytest.mark.django_db
def test_a_reverted_lesson_leaves_neither_a_count_nor_money(staff_client, company,
                                                            employee, teacher_rate,
                                                            make_lesson):
    """Its charge and its refund are both tied to it, and it is no longer in a
    charged status, so it drops out of the report whole."""
    lesson = make_lesson(employee, status=Lesson.Status.PLANNED)
    LessonChangeStatus(lesson, Lesson.Status.CONDUCTED).apply()
    LessonChangeStatus(lesson, Lesson.Status.PLANNED).apply()

    response = staff_client.get(_url(company))

    assert response.data["groups"] == []
    assert response.data["charged"] == []


@pytest.mark.django_db
def test_a_top_up_does_not_touch_what_the_lessons_cost(staff_client, company, employee,
                                                       make_lesson, charge, currency_uah):
    """``charged`` answers what the lessons cost, not what moved through the
    account: money put on it is the company funding itself, and netting it off
    would make the figure meaningless."""
    charge(company.account, make_lesson(employee))
    register_transaction(company.account, Decimal(1000), currency_uah,
                         TransactionCode.MANUAL_TOPUP)

    response = staff_client.get(_url(company))

    assert response.data["charged"] == [{"currency": currency_uah.code,
                                         "amount": "-200.00"}]
