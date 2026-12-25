from decimal import Decimal

import pytest

from companies.models import Company
from pricing.models import (
    PersonalPlan,
    PersonalPlanRow,
    PriceSource,
    SchoolPrice,
    SchoolPriceRow,
    TeacherRate,
    TeacherRateRow,
)
from pricing.services import (
    PriceNotFound,
    SchoolPriceResolver,
    SeatPriceResolver,
    TeacherRateResolver,
)
from school_settings.models import LessonType, TeacherGrade


@pytest.mark.django_db
def test_school_resolver_returns_price(
        school_price,
        language_en,
        lesson_type_personal,
        currency_uah,
        duration_60
):
    resolved = SchoolPriceResolver(
        language_en,
        lesson_type_personal,
        currency_uah,
        duration_60
    ).resolve()
    assert resolved.amount == Decimal(500)
    assert resolved.source == "school"


@pytest.mark.django_db
def test_school_resolver_no_plan_raises(
        language_en,
        lesson_type_personal,
        currency_uah,
        duration_60
):
    with pytest.raises(PriceNotFound):
        SchoolPriceResolver(
            language_en,
            lesson_type_personal,
            currency_uah,
            duration_60
        ).resolve()


@pytest.mark.django_db
def test_school_resolver_no_duration_raises(
        school_price,
        language_en,
        lesson_type_personal,
        currency_uah,
        duration_45
):
    with pytest.raises(PriceNotFound):
        SchoolPriceResolver(
            language_en,
            lesson_type_personal,
            currency_uah,
            duration_45
        ).resolve()


@pytest.mark.django_db
def test_teacher_rate_returns_price(
        teacher_rate,
        language_en,
        lesson_type_personal,
        currency_uah,
        duration_60,
        grade
):
    resolved = TeacherRateResolver(
        language_en,
        lesson_type_personal,
        currency_uah,
        duration_60,
        grade
    ).resolve()
    assert resolved.amount == Decimal(300)
    assert resolved.source == "teacher"


@pytest.mark.django_db
def test_teacher_rate_wrong_grade_raises(
        teacher_rate,
        language_en,
        lesson_type_personal,
        currency_uah,
        duration_60
):
    other_grade = TeacherGrade.objects.create(name="Senior")
    with pytest.raises(PriceNotFound):
        TeacherRateResolver(
            language_en,
            lesson_type_personal,
            currency_uah,
            duration_60,
            other_grade
        ).resolve()


@pytest.mark.django_db
def test_seat_falls_to_school(
        student,
        school_price,
        language_en,
        lesson_type_personal,
        duration_60
):
    resolved = SeatPriceResolver(
        student,
        language_en,
        lesson_type_personal,
        duration_60
    ).resolve()
    assert resolved.amount == Decimal(500)
    assert resolved.source == "school"
    assert resolved.coverage_percent is None


@pytest.mark.django_db
def test_seat_uses_personal_plan(
        student,
        personal_plan,
        school_price,
        language_en,
        lesson_type_personal,
        duration_60
):
    student.personal_plans.add(personal_plan)
    resolved = SeatPriceResolver(
        student,
        language_en,
        lesson_type_personal,
        duration_60
    ).resolve()
    assert resolved.amount == Decimal(400)
    assert resolved.source == "personal"
    assert resolved.coverage_percent is None


@pytest.fixture
def company(currency_uah, personal_plan):
    company = Company.objects.create(name="ACME", currency=currency_uah, coverage_percent=50)
    company.personal_plans.add(personal_plan)
    return company


@pytest.mark.django_db
def test_seat_uses_company_plan(
        student,
        company,
        school_price,
        language_en,
        lesson_type_personal,
        duration_60
):
    student.company = company
    student.save()
    resolved = SeatPriceResolver(
        student,
        language_en,
        lesson_type_personal,
        duration_60
    ).resolve()
    assert resolved.amount == Decimal(400)
    assert resolved.source == "company"
    assert resolved.coverage_percent == 50


@pytest.mark.django_db
def test_company_beats_personal(
        student,
        company,
        personal_plan,
        language_en,
        lesson_type_personal,
        duration_60
):
    student.company = company
    student.save()
    student.personal_plans.add(personal_plan)
    resolved = SeatPriceResolver(student, language_en, lesson_type_personal, duration_60).resolve()
    assert resolved.source == "company"
    assert resolved.coverage_percent == 50

# --- a deactivated plan must not keep winning ---


@pytest.mark.django_db
def test_a_deactivated_personal_plan_falls_through_to_school(
        student,
        personal_plan,
        school_price,
        language_en,
        lesson_type_personal,
        duration_60
):
    student.personal_plans.add(personal_plan)
    personal_plan.is_active = False
    personal_plan.save()

    resolved = SeatPriceResolver(student, language_en, lesson_type_personal, duration_60).resolve()

    assert resolved.source == "school"
    assert resolved.amount == Decimal(500)


@pytest.mark.django_db
def test_a_deactivated_company_plan_falls_through_to_school(
        student,
        company,
        personal_plan,
        school_price,
        language_en,
        lesson_type_personal,
        duration_60
):
    student.company = company
    student.save()
    personal_plan.is_active = False
    personal_plan.save()

    resolved = SeatPriceResolver(student, language_en, lesson_type_personal, duration_60).resolve()

    assert resolved.source == "school"
    assert resolved.amount == Decimal(500)
    assert resolved.coverage_percent is None

# --- a lesson type that is not priced by the minute ---


@pytest.fixture
def per_lesson_type(db):
    """Something sold by the seat rather than by the minute -- a workshop. Its
    grid holds a single row, the system duration's."""
    return LessonType.objects.create(name="Workshop", duration_affects_price=False)


@pytest.fixture
def workshop_price(currency_uah, language_en, per_lesson_type, duration_60):
    plan = SchoolPrice.objects.create(
        name="School UAH, workshops", currency=currency_uah,
        language=language_en, lesson_type=per_lesson_type,
    )
    SchoolPriceRow.objects.create(plan=plan, duration=duration_60, amount=Decimal(300))
    return plan


@pytest.mark.django_db
def test_a_type_priced_per_lesson_ignores_the_lessons_duration(
        workshop_price,
        language_en,
        per_lesson_type,
        currency_uah,
        duration_45
):
    """The lesson still has its own duration; it simply does not reach the price.
    Looked up literally, a 45-minute workshop would find no row at all."""
    resolved = SchoolPriceResolver(
        language_en, per_lesson_type, currency_uah, duration_45
    ).resolve()

    assert resolved.amount == Decimal(300)


@pytest.mark.django_db
def test_the_teacher_rate_follows_the_same_flag(
        currency_uah,
        language_en,
        per_lesson_type,
        duration_60,
        duration_45,
        grade
):
    """The flag sits on the lesson type, so it unhooks the teacher's pay from the
    duration as well -- a workshop is paid per workshop."""
    rate = TeacherRate.objects.create(
        name="Rate workshops", currency=currency_uah, language=language_en,
        lesson_type=per_lesson_type, grade=grade,
    )
    TeacherRateRow.objects.create(plan=rate, duration=duration_60, amount=Decimal(120))

    resolved = TeacherRateResolver(
        language_en, per_lesson_type, currency_uah, duration_45, grade
    ).resolve()

    assert resolved.amount == Decimal(120)


@pytest.mark.django_db
def test_the_substitution_reaches_the_personal_tier_too(
        student,
        workshop_price,
        language_en,
        per_lesson_type,
        currency_uah,
        duration_60,
        duration_45
):
    """``SeatPriceResolver`` looks its rows up in two more places of its own, and
    a personal plan left out of the substitution would quietly fall through to
    the school grid instead of winning."""
    plan = PersonalPlan.objects.create(
        name="Personal UAH, workshops", currency=currency_uah,
        language=language_en, lesson_type=per_lesson_type,
    )
    PersonalPlanRow.objects.create(plan=plan, duration=duration_60, amount=Decimal(250))
    student.personal_plans.add(plan)

    resolved = SeatPriceResolver(student, language_en, per_lesson_type, duration_45).resolve()

    assert resolved.amount == Decimal(250)
    assert resolved.source == PriceSource.PERSONAL


@pytest.mark.django_db
def test_a_type_priced_by_the_minute_still_needs_its_own_row(
        school_price,
        language_en,
        lesson_type_personal,
        currency_uah,
        duration_45
):
    """The control: with the flag on, nothing is substituted and a duration the
    grid does not price is still an error."""
    with pytest.raises(PriceNotFound):
        SchoolPriceResolver(
            language_en, lesson_type_personal, currency_uah, duration_45
        ).resolve()
