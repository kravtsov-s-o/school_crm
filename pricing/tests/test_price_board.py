from decimal import Decimal

import pytest

from companies.models import Company
from pricing.models import (
    PersonalPlan,
    PersonalPlanRow,
    PriceSource,
    SchoolPrice,
    SchoolPriceRow,
)
from pricing.services import SeatPriceResolver, StudentPriceBoard
from school_settings.models import Language


@pytest.fixture
def learner(student, language_en):
    """``student`` from the root conftest has a currency but no languages, and
    without one the board has nothing to look prices up by."""
    student.languages.add(language_en)
    return student


@pytest.fixture
def group_price(currency_uah, language_en, lesson_type_group, duration_45, duration_60):
    """A school grid for the other lesson type, two durations wide."""
    plan = SchoolPrice.objects.create(
        name="School UAH, groups", currency=currency_uah,
        language=language_en, lesson_type=lesson_type_group,
    )
    SchoolPriceRow.objects.create(plan=plan, duration=duration_45, amount=Decimal(200))
    SchoolPriceRow.objects.create(plan=plan, duration=duration_60, amount=Decimal(250))
    return plan


@pytest.fixture
def company(currency_uah, personal_plan):
    company = Company.objects.create(name="ACME", currency=currency_uah, coverage_percent=50)
    company.personal_plans.add(personal_plan)
    return company


def _types(board, language_index=0):
    return board["languages"][language_index]["lesson_types"]


# --- the shape of an empty board -------------------------------------------------------

@pytest.mark.django_db
def test_a_student_without_a_currency_gets_an_empty_board(student, language_en, school_price):
    """A profile left half-filled after the cabinet was switched on. Nothing can
    be priced for it, and a cabinet showing nothing beats a 500."""
    student.languages.add(language_en)
    student.currency = None
    student.save()

    board = StudentPriceBoard(student).build()

    assert board == {"currency": None, "languages": []}


@pytest.mark.django_db
def test_a_student_without_languages_gets_an_empty_board(student, school_price, currency_uah):
    board = StudentPriceBoard(student).build()

    assert board["currency"] == currency_uah
    assert board["languages"] == []


@pytest.mark.django_db
def test_a_language_nobody_priced_is_absent(learner, school_price, lesson_type_personal):
    """The board is built out of the tariffs, so a language with no plan behind
    it simply does not appear -- there are no empty tabs to render."""
    german = Language.objects.create(name="German")
    learner.languages.add(german)

    board = StudentPriceBoard(learner).build()

    assert [item["language"] for item in board["languages"]] == [school_price.language]


# --- which tier wins -------------------------------------------------------------------

@pytest.mark.django_db
def test_the_school_grid_is_the_default_tier(learner, school_price, duration_60):
    board = StudentPriceBoard(learner).build()
    types = _types(board)

    assert len(types) == 1
    assert types[0]["lesson_type"] == school_price.lesson_type
    assert types[0]["source"] == PriceSource.SCHOOL
    assert [(row.duration, row.amount) for row in types[0]["rows"]] == [
        (duration_60, Decimal(500)),
    ]


@pytest.mark.django_db
def test_a_personal_plan_beats_the_school_grid(learner, school_price, personal_plan):
    learner.personal_plans.add(personal_plan)

    types = _types(StudentPriceBoard(learner).build())

    assert len(types) == 1
    assert types[0]["source"] == PriceSource.PERSONAL
    assert types[0]["rows"][0].amount == Decimal(400)


@pytest.mark.django_db
def test_a_company_tariff_beats_a_personal_plan(learner, school_price, company, personal_plan):
    """Both tiers are served by the same plan object here, so what the test pins
    is the label: a student in a company is shown the company's tariff."""
    learner.company = company
    learner.personal_plans.add(personal_plan)
    learner.save()

    types = _types(StudentPriceBoard(learner).build())

    assert types[0]["source"] == PriceSource.COMPANY


@pytest.mark.django_db
def test_a_deactivated_plan_does_not_win(learner, school_price, personal_plan):
    learner.personal_plans.add(personal_plan)
    personal_plan.is_active = False
    personal_plan.save()

    types = _types(StudentPriceBoard(learner).build())

    assert types[0]["source"] == PriceSource.SCHOOL
    assert types[0]["rows"][0].amount == Decimal(500)


@pytest.mark.django_db
def test_a_plan_in_another_currency_does_not_win(learner, school_price, plan_usd):
    """Attaching it is refused at the API, but an older row may still be there,
    and a hryvnia student must never be shown a dollar price."""
    learner.personal_plans.add(plan_usd)

    types = _types(StudentPriceBoard(learner).build())

    assert types[0]["source"] == PriceSource.SCHOOL


@pytest.mark.django_db
def test_a_plan_without_rows_falls_through_to_the_school_grid(
        learner,
        school_price,
        currency_uah,
        language_en,
        lesson_type_personal
):
    """An empty grid prices nothing, and the resolver walks straight past it. If
    the board showed it instead, the student would see no price at all for a
    lesson that charges him perfectly well."""
    empty = PersonalPlan.objects.create(
        name="Personal UAH, not filled in yet", currency=currency_uah,
        language=language_en, lesson_type=lesson_type_personal,
    )
    learner.personal_plans.add(empty)

    types = _types(StudentPriceBoard(learner).build())

    assert types[0]["source"] == PriceSource.SCHOOL
    assert types[0]["rows"][0].amount == Decimal(500)


@pytest.mark.django_db
def test_several_plans_under_one_key_take_the_first_by_name(
        learner,
        currency_uah,
        language_en,
        lesson_type_personal,
        duration_60
):
    """The API refuses to attach a second plan under one key, but data from
    before that rule can still hold one. The board then has to pick what the
    resolver picks -- ``.first()``, which orders by name."""
    for name, amount in (("B plan", 300), ("A plan", 200)):
        plan = PersonalPlan.objects.create(
            name=name, currency=currency_uah,
            language=language_en, lesson_type=lesson_type_personal,
        )
        PersonalPlanRow.objects.create(plan=plan, duration=duration_60, amount=Decimal(amount))
        learner.personal_plans.add(plan)

    types = _types(StudentPriceBoard(learner).build())

    assert types[0]["rows"][0].amount == Decimal(200)


# --- grouping --------------------------------------------------------------------------

@pytest.mark.django_db
def test_lesson_types_are_separate_and_ordered_by_name(learner, school_price, group_price):
    types = _types(StudentPriceBoard(learner).build())

    assert [item["lesson_type"].name for item in types] == ["Personal", "Small Group"]
    assert [len(item["rows"]) for item in types] == [1, 2]


@pytest.mark.django_db
def test_rows_are_ordered_by_duration(learner, group_price):
    rows = _types(StudentPriceBoard(learner).build())[0]["rows"]

    assert [row.duration.minutes for row in rows] == [45, 60]


@pytest.mark.django_db
def test_lesson_types_stay_ordered_across_tiers(learner, group_price, personal_plan):
    """The tiers are merged lowest first, so without an explicit sort the types
    would come back in tier order -- the school's group grid ahead of the
    personal plan -- and the tabs would reshuffle the moment a plan is attached."""
    learner.personal_plans.add(personal_plan)

    types = _types(StudentPriceBoard(learner).build())

    assert [item["lesson_type"].name for item in types] == ["Personal", "Small Group"]
    assert [item["source"] for item in types] == [PriceSource.PERSONAL, PriceSource.SCHOOL]


# --- the promise the docstring makes -----------------------------------------------------

@pytest.mark.django_db
def test_every_cell_agrees_with_the_resolver(
        learner,
        school_price,
        group_price,
        personal_plan,
        company
):
    """The board and the lesson charge must never disagree: a price list that
    drifts from what is billed is worse than no price list. One tier is set up
    per lesson type, and then every cell is asked of the resolver as well."""
    learner.company = company
    learner.save()

    board = StudentPriceBoard(learner).build()
    checked = 0

    for language in board["languages"]:
        for item in language["lesson_types"]:
            for row in item["rows"]:
                resolved = SeatPriceResolver(
                    learner, language["language"], item["lesson_type"], row.duration
                ).resolve()

                assert resolved.amount == row.amount
                assert resolved.source == item["source"]
                checked += 1

    assert checked == 3
