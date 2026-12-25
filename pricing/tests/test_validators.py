import pytest

from pricing.models import PersonalPlan
from pricing.validators import CURRENCY_MISMATCH, validate_attached_plans


@pytest.fixture
def twin_plan(currency_uah, language_en, lesson_type_personal):
    """A second plan under the same key as ``personal_plan``. Creating it is
    legal -- a personal plan is shared, and another owner may well need it --
    attaching it to the same owner is not."""
    return PersonalPlan.objects.create(
        name="Personal UAH, negotiated",
        currency=currency_uah,
        language=language_en,
        lesson_type=lesson_type_personal,
    )


@pytest.fixture
def group_plan(currency_uah, language_en, lesson_type_group):
    return PersonalPlan.objects.create(
        name="Group UAH",
        currency=currency_uah,
        language=language_en,
        lesson_type=lesson_type_group,
    )


@pytest.fixture
def group_plan_usd(currency_usd, language_en, lesson_type_group):
    return PersonalPlan.objects.create(
        name="Group USD",
        currency=currency_usd,
        language=language_en,
        lesson_type=lesson_type_group,
    )


@pytest.mark.django_db
def test_an_empty_set_is_sound(currency_uah):
    assert validate_attached_plans([], currency_uah, owner="student") == []


@pytest.mark.django_db
def test_a_plan_in_the_owners_currency_is_sound(personal_plan, currency_uah):
    assert validate_attached_plans([personal_plan], currency_uah, owner="student") == []


@pytest.mark.django_db
@pytest.mark.parametrize("owner", ["student", "company"])
def test_a_plan_in_another_currency_is_rejected(plan_usd, currency_uah, owner):
    """Each owner gets its own sentence, so the message names what the plan has
    to match rather than leaving the admin to guess."""
    errors = validate_attached_plans([plan_usd], currency_uah, owner=owner)

    assert errors == [CURRENCY_MISMATCH[owner]]


@pytest.mark.django_db
def test_an_unset_currency_skips_the_currency_rule(plan_usd):
    """A profile left half-filled has nothing to match against. The key rule
    still applies to it -- currency has no bearing on that one."""
    assert validate_attached_plans([plan_usd], None, owner="student") == []


@pytest.mark.django_db
def test_two_plans_cannot_share_a_language_and_a_lesson_type(
        personal_plan,
        twin_plan,
        currency_uah
):
    errors = validate_attached_plans([personal_plan, twin_plan], currency_uah, owner="student")

    assert len(errors) == 1
    assert "English" in str(errors[0])
    assert "Personal" in str(errors[0])


@pytest.mark.django_db
def test_plans_of_different_lesson_types_are_sound(personal_plan, group_plan, currency_uah):
    """Several plans per owner is the point of the M2M: one per lesson type."""
    errors = validate_attached_plans([personal_plan, group_plan], currency_uah, owner="student")

    assert errors == []


@pytest.mark.django_db
def test_both_rules_are_reported_together(
        personal_plan,
        twin_plan,
        group_plan_usd,
        currency_uah
):
    """Nothing short-circuits: fixing the currency should not uncover the
    duplicate key only on the next save."""
    errors = validate_attached_plans(
        [personal_plan, twin_plan, group_plan_usd], currency_uah, owner="student"
    )

    assert len(errors) == 2
    assert CURRENCY_MISMATCH["student"] in errors
