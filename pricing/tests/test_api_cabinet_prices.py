from decimal import Decimal

import pytest
from django.urls import reverse

from pricing.models import SchoolPrice, SchoolPriceRow
from school_settings.models import Duration, LessonType

PRICES_URL = reverse("student-prices")
RATES_URL = reverse("teacher-rates")


@pytest.fixture
def learner(student, language_en):
    """``student`` from the root conftest has a currency but no languages."""
    student.languages.add(language_en)
    return student


@pytest.fixture
def rated(teacher, language_en, lesson_type_personal):
    """``teacher`` carries lesson types as well, and the board is keyed by them."""
    teacher.languages.add(language_en)
    teacher.lesson_types.add(lesson_type_personal)
    return teacher


# --- the door --------------------------------------------------------------------------

@pytest.mark.django_db
def test_prices_reject_anonymous(api_client):
    assert api_client.get(PRICES_URL).status_code == 401


@pytest.mark.django_db
def test_a_teacher_has_no_price_board(auth_client, teacher):
    """404 and not 403, matching every other student endpoint in the cabinet:
    what is missing is the profile, not a right."""
    assert auth_client(teacher.user).get(PRICES_URL).status_code == 404


@pytest.mark.django_db
def test_the_board_cannot_be_written_to(auth_client, learner):
    assert auth_client(learner.user).post(PRICES_URL, {}, format="json").status_code == 405


# --- the payload -----------------------------------------------------------------------

@pytest.mark.django_db
def test_the_board_comes_back_shaped_for_the_cabinet(
        auth_client,
        learner,
        school_price,
        personal_plan,
        currency_uah,
        language_en,
        lesson_type_personal,
        duration_60
):
    """The whole contract in one assertion: amounts as strings, the tier named by
    its value, and every reference flattened to a brief."""
    learner.personal_plans.add(personal_plan)

    response = auth_client(learner.user).get(PRICES_URL)

    assert response.status_code == 200
    assert response.data == {
        "currency": {
            "id": currency_uah.pk, "code": "UAH", "name": "Ukrainian Hryvna",
        },
        "languages": [{
            "language": {"id": language_en.pk, "name": "English"},
            "lesson_types": [{
                "lesson_type": {
                    "id": lesson_type_personal.pk,
                    "name": "Personal",
                    "duration_affects_price": True,
                },
                "source": "personal",
                "rows": [{
                    "duration": {"id": duration_60.pk, "minutes": 60},
                    "amount": "400.00",
                }],
            }],
        }],
    }


@pytest.mark.django_db
def test_a_half_filled_profile_gets_an_empty_board(auth_client, student, school_price):
    """No currency and no languages: the cabinet renders its empty state instead
    of being handed an error it cannot explain to the student."""
    student.currency = None
    student.save()

    response = auth_client(student.user).get(PRICES_URL)

    assert response.status_code == 200
    assert response.data == {"currency": None, "languages": []}


@pytest.mark.django_db
def test_a_type_priced_per_lesson_says_so(auth_client, learner, currency_uah, language_en):
    """The grid of such a type holds one row, the system duration's, and the
    cabinet has to label it "per lesson" instead of "60 min" -- so the flag has
    to reach the client."""
    lesson_type = LessonType.objects.create(name="Workshop", duration_affects_price=False)
    plan = SchoolPrice.objects.create(
        name="School UAH, workshops", currency=currency_uah,
        language=language_en, lesson_type=lesson_type,
    )
    SchoolPriceRow.objects.create(
        plan=plan, duration=Duration.objects.get(is_system=True), amount=Decimal(300),
    )

    response = auth_client(learner.user).get(PRICES_URL)
    types = response.data["languages"][0]["lesson_types"]

    assert response.status_code == 200
    assert [item["lesson_type"]["duration_affects_price"] for item in types] == [False]


# --- the teacher's own board -----------------------------------------------------------

@pytest.mark.django_db
def test_rates_reject_anonymous(api_client):
    assert api_client.get(RATES_URL).status_code == 401


@pytest.mark.django_db
def test_a_student_has_no_rate_board(auth_client, learner):
    """The mirror of ``test_a_teacher_has_no_price_board``: 404 for a missing
    profile, so neither board leaks which cabinets the user does not hold."""
    assert auth_client(learner.user).get(RATES_URL).status_code == 404


@pytest.mark.django_db
def test_the_rate_board_cannot_be_written_to(auth_client, rated):
    assert auth_client(rated.user).post(RATES_URL, {}, format="json").status_code == 405


@pytest.mark.django_db
def test_the_rate_board_comes_back_without_a_source(
        auth_client,
        rated,
        teacher_rate,
        currency_uah,
        language_en,
        lesson_type_personal,
        duration_60
):
    """The student's shape minus ``source``: there is one tier of rates, so there
    is nothing to tell apart and nothing for the cabinet to mark."""
    response = auth_client(rated.user).get(RATES_URL)

    assert response.status_code == 200
    assert response.data == {
        "currency": {
            "id": currency_uah.pk, "code": "UAH", "name": "Ukrainian Hryvna",
        },
        "languages": [{
            "language": {"id": language_en.pk, "name": "English"},
            "lesson_types": [{
                "lesson_type": {
                    "id": lesson_type_personal.pk,
                    "name": "Personal",
                    "duration_affects_price": True,
                },
                "rows": [{
                    "duration": {"id": duration_60.pk, "minutes": 60},
                    "amount": "300.00",
                }],
            }],
        }],
    }


@pytest.mark.django_db
def test_a_half_filled_teacher_profile_gets_an_empty_rate_board(auth_client, teacher, teacher_rate):
    """No languages and no lesson types yet: the same empty state the student's
    board answers with, and not an error the cabinet cannot explain."""
    response = auth_client(teacher.user).get(RATES_URL)

    assert response.status_code == 200
    assert response.data["languages"] == []
