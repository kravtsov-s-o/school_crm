from decimal import Decimal

import pytest

from pricing.models import PriceSource, TeacherRate, TeacherRateRow
from pricing.services import TeacherRateBoard, TeacherRateResolver
from school_settings.models import Language, TeacherGrade


@pytest.fixture
def rated(teacher, language_en, lesson_type_personal):
    """``teacher`` from the root conftest has a currency and a grade but neither
    languages nor lesson types, and the board is keyed by all four."""
    teacher.languages.add(language_en)
    teacher.lesson_types.add(lesson_type_personal)
    return teacher


@pytest.fixture
def group_rate(currency_uah, language_en, lesson_type_group, duration_45, duration_60, grade):
    """A rate for the other lesson type, two durations wide."""
    plan = TeacherRate.objects.create(
        name="Rate Middle, groups", currency=currency_uah,
        language=language_en, lesson_type=lesson_type_group, grade=grade,
    )
    TeacherRateRow.objects.create(plan=plan, duration=duration_45, amount=Decimal(150))
    TeacherRateRow.objects.create(plan=plan, duration=duration_60, amount=Decimal(180))
    return plan


def _types(board, language_index=0):
    return board["languages"][language_index]["lesson_types"]


# --- the shape of an empty board -------------------------------------------------------

@pytest.mark.django_db
def test_a_teacher_without_a_currency_gets_an_empty_board(rated, teacher_rate):
    """A profile left half-filled after the cabinet was switched on. Nothing can
    be rated for it, and a cabinet showing nothing beats a 500."""
    rated.currency = None
    rated.save()

    board = TeacherRateBoard(rated).build()

    assert board == {"currency": None, "languages": []}


@pytest.mark.django_db
def test_a_teacher_without_languages_gets_an_empty_board(
        teacher,
        teacher_rate,
        lesson_type_personal,
        currency_uah
):
    teacher.lesson_types.add(lesson_type_personal)

    board = TeacherRateBoard(teacher).build()

    assert board["currency"] == currency_uah
    assert board["languages"] == []


@pytest.mark.django_db
def test_a_teacher_without_lesson_types_gets_an_empty_board(teacher, teacher_rate, language_en):
    """Unlike a student, a teacher carries the lesson types they are put on, and
    the board is narrowed to them. A profile with none yet shows nothing."""
    teacher.languages.add(language_en)

    assert TeacherRateBoard(teacher).build()["languages"] == []


@pytest.mark.django_db
def test_a_language_nobody_rated_is_absent(rated, teacher_rate):
    """The board is built out of the rates, so a language with none behind it
    simply does not appear -- there are no empty tabs to render."""
    german = Language.objects.create(name="German")
    rated.languages.add(german)

    board = TeacherRateBoard(rated).build()

    assert [item["language"] for item in board["languages"]] == [teacher_rate.language]


# --- which rate is found ---------------------------------------------------------------

@pytest.mark.django_db
def test_the_rate_for_the_teachers_own_key_is_shown(rated, teacher_rate, duration_60):
    types = _types(TeacherRateBoard(rated).build())

    assert len(types) == 1
    assert types[0]["lesson_type"] == teacher_rate.lesson_type
    assert types[0]["source"] == PriceSource.TEACHER
    assert [(row.duration, row.amount) for row in types[0]["rows"]] == [
        (duration_60, Decimal(300)),
    ]


@pytest.mark.django_db
def test_a_rate_for_another_grade_is_not_shown(rated, teacher_rate):
    """Grade is part of the key, and the whole point of grades is that a senior
    is paid more for the very same lesson."""
    teacher_rate.grade = TeacherGrade.objects.create(name="Senior")
    teacher_rate.save()

    assert TeacherRateBoard(rated).build()["languages"] == []


@pytest.mark.django_db
def test_a_teacher_without_a_grade_is_a_key_of_its_own(
        rated,
        teacher_rate,
        currency_uah,
        language_en,
        lesson_type_personal,
        duration_60
):
    """``grade`` is nullable on both sides, so having none is a key rather than
    an error -- ``TeacherRateResolver`` reads it exactly the same way. The graded
    rate stops matching and the ungraded one takes over."""
    ungraded = TeacherRate.objects.create(
        name="Rate, no grade", currency=currency_uah,
        language=language_en, lesson_type=lesson_type_personal, grade=None,
    )
    TeacherRateRow.objects.create(plan=ungraded, duration=duration_60, amount=Decimal(250))
    rated.grade = None
    rated.save()

    types = _types(TeacherRateBoard(rated).build())

    assert [row.amount for row in types[0]["rows"]] == [Decimal(250)]


@pytest.mark.django_db
def test_a_deactivated_rate_is_not_shown(rated, teacher_rate):
    teacher_rate.is_active = False
    teacher_rate.save()

    assert TeacherRateBoard(rated).build()["languages"] == []


@pytest.mark.django_db
def test_a_rate_in_another_currency_is_not_shown(rated, teacher_rate, currency_usd):
    """A teacher paid in hryvnia must never be shown a dollar rate: the amount
    would be right and the money wrong."""
    teacher_rate.currency = currency_usd
    teacher_rate.save()

    assert TeacherRateBoard(rated).build()["languages"] == []


@pytest.mark.django_db
def test_a_rate_without_rows_is_not_shown(
        rated,
        currency_uah,
        language_en,
        lesson_type_personal,
        grade
):
    """A student's board drops an empty plan so the tier below can win the key.
    Here there is no tier below, so the type just does not appear -- an absent
    tab beats one with an empty table under it."""
    TeacherRate.objects.create(
        name="Rate Middle, not filled in yet", currency=currency_uah,
        language=language_en, lesson_type=lesson_type_personal, grade=grade,
    )

    assert TeacherRateBoard(rated).build()["languages"] == []


@pytest.mark.django_db
def test_a_type_the_teacher_is_not_put_on_is_not_shown(rated, teacher_rate, group_rate):
    """``group_rate`` matches this grade, currency and language, and the only
    thing keeping it off the board is the profile's own list of types."""
    types = _types(TeacherRateBoard(rated).build())

    assert [item["lesson_type"].name for item in types] == ["Personal"]


# --- grouping --------------------------------------------------------------------------

@pytest.mark.django_db
def test_lesson_types_are_separate_and_ordered_by_name(
        rated,
        teacher_rate,
        group_rate,
        lesson_type_group
):
    rated.lesson_types.add(lesson_type_group)

    types = _types(TeacherRateBoard(rated).build())

    assert [item["lesson_type"].name for item in types] == ["Personal", "Small Group"]
    assert [len(item["rows"]) for item in types] == [1, 2]


@pytest.mark.django_db
def test_rows_are_ordered_by_duration(rated, group_rate, lesson_type_group):
    rated.lesson_types.add(lesson_type_group)

    rows = _types(TeacherRateBoard(rated).build())[0]["rows"]

    assert [row.duration.minutes for row in rows] == [45, 60]


@pytest.mark.django_db
def test_languages_are_ordered_by_name(
        rated,
        teacher_rate,
        currency_uah,
        lesson_type_personal,
        duration_60,
        grade
):
    """Rates arrive ordered by their own name, which says nothing about the
    language they price. This one is named to arrive first and still has to end
    up second, or the cabinet's language tabs would reshuffle whenever a rate is
    renamed."""
    german = Language.objects.create(name="German")
    rated.languages.add(german)
    plan = TeacherRate.objects.create(
        name="A rate, German", currency=currency_uah,
        language=german, lesson_type=lesson_type_personal, grade=grade,
    )
    TeacherRateRow.objects.create(plan=plan, duration=duration_60, amount=Decimal(320))

    board = TeacherRateBoard(rated).build()

    assert [item["language"].name for item in board["languages"]] == ["English", "German"]


# --- the promise the docstring makes -----------------------------------------------------

@pytest.mark.django_db
def test_every_cell_agrees_with_the_resolver(rated, teacher_rate, group_rate, lesson_type_group):
    """What the cabinet shows and what the lesson accrues must never disagree: a
    rate card that drifts from the payout is worse than no card. Every cell the
    board returns is asked of the resolver as well."""
    rated.lesson_types.add(lesson_type_group)

    board = TeacherRateBoard(rated).build()
    checked = 0

    for language in board["languages"]:
        for item in language["lesson_types"]:
            for row in item["rows"]:
                resolved = TeacherRateResolver(
                    language["language"],
                    item["lesson_type"],
                    rated.currency,
                    row.duration,
                    rated.grade,
                ).resolve()

                assert resolved.amount == row.amount
                assert resolved.source == item["source"]
                checked += 1

    assert checked == 3
