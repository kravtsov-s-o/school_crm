import pytest
from django.urls import reverse

from school_settings.models import Currency, Duration, Language, LessonType

# Every reference endpoint behaves the same way at the door, so the door is
# checked once for all of them instead of six near-identical test files
ADMIN_ENDPOINTS = [
    ("language", "school_settings.view_language"),
    ("currency", "school_settings.view_currency"),
    ("exchange-rate", "school_settings.view_exchangerate"),
    ("duration", "school_settings.view_duration"),
    ("lesson-type", "school_settings.view_lessontype"),
    ("teacher-grade", "school_settings.view_teachergrade"),
]

CABINET_DURATIONS_URL = reverse("teacher-durations-list")


def _list(basename):
    return reverse(f"{basename}-list")


def _detail(basename, pk):
    return reverse(f"{basename}-detail", args=[pk])


# --- the door, for every reference endpoint ------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize(("basename", "perm"), ADMIN_ENDPOINTS)
def test_reference_endpoints_reject_anonymous(api_client, basename, perm):
    assert api_client.get(_list(basename)).status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize(("basename", "perm"), ADMIN_ENDPOINTS)
def test_reference_endpoints_reject_a_non_staff_user(auth_client, user, basename, perm):
    assert auth_client(user).get(_list(basename)).status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize(("basename", "perm"), ADMIN_ENDPOINTS)
def test_reference_endpoints_need_their_view_right(auth_client, make_staff, basename, perm):
    """One reference right does not open the others: the lists feed every admin
    form, so this is the widest read surface in the project."""
    other = next(p for _, p in ADMIN_ENDPOINTS if p != perm)
    assert auth_client(make_staff(other)).get(_list(basename)).status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize(("basename", "perm"), ADMIN_ENDPOINTS)
def test_reference_endpoints_open_with_their_view_right(
    auth_client, make_staff, basename, perm,
):
    assert auth_client(make_staff(perm)).get(_list(basename)).status_code == 200


# --- system records -------------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("basename", ["language", "currency", "duration"])
def test_a_system_record_cannot_be_deleted(auth_client, make_staff, basename):
    """The seeded records are what every price and profile points at. The model
    raises, and the exception handler turns that into 403 on a DELETE."""
    model = {"language": Language, "currency": Currency, "duration": Duration}[basename]
    record = model.objects.get(is_system=True)

    staff = make_staff(
        f"school_settings.view_{model._meta.model_name}",
        f"school_settings.delete_{model._meta.model_name}",
    )
    response = auth_client(staff).delete(_detail(basename, record.pk))
    assert response.status_code == 403
    assert model.objects.filter(pk=record.pk).exists()


@pytest.mark.django_db
def test_the_system_flag_cannot_be_cleared_through_the_api(auth_client, make_staff):
    """``is_system`` is read-only in the serializer, so the value is dropped
    before it reaches the model guard — the record simply stays a system one."""
    currency = Currency.objects.get(code="UAH")
    staff = make_staff("school_settings.view_currency", "school_settings.change_currency")

    response = auth_client(staff).patch(
        _detail("currency", currency.pk), {"is_system": False}, format="json",
    )
    assert response.status_code == 200

    currency.refresh_from_db()
    assert currency.is_system is True


@pytest.mark.django_db
def test_the_system_flag_cannot_be_set_on_a_new_record(auth_client, make_staff):
    staff = make_staff("school_settings.view_language", "school_settings.add_language")
    # ``name`` is the resolved read of a translated field and the serializer keeps
    # it read-only -- a write names the language column it belongs to.
    response = auth_client(staff).post(
        _list("language"),
        {"name_en": "Testish", "name_uk": "Тестова", "is_system": True},
        format="json",
    )
    assert response.status_code == 201
    assert Language.objects.get(name="Testish").is_system is False


@pytest.mark.django_db
def test_an_ordinary_record_can_be_deleted(auth_client, make_staff):
    language = Language.objects.create(name="Testish")
    staff = make_staff("school_settings.view_language", "school_settings.delete_language")

    assert auth_client(staff).delete(_detail("language", language.pk)).status_code == 204
    assert not Language.objects.filter(pk=language.pk).exists()


# --- write rights -----------------------------------------------------------------------

@pytest.mark.django_db
def test_creating_a_language_needs_the_add_right(auth_client, make_staff):
    staff = make_staff("school_settings.view_language")
    response = auth_client(staff).post(_list("language"), {"name": "Testish"}, format="json")
    assert response.status_code == 403
    assert not Language.objects.filter(name="Testish").exists()


@pytest.mark.django_db
def test_updating_a_grade_needs_the_change_right(auth_client, make_staff, grade):
    staff = make_staff("school_settings.view_teachergrade")
    response = auth_client(staff).patch(_detail("teacher-grade", grade.pk), {"name": "Senior"})
    assert response.status_code == 403


@pytest.mark.django_db
def test_a_grade_can_be_renamed_with_the_change_right(auth_client, make_staff, grade):
    staff = make_staff("school_settings.view_teachergrade", "school_settings.change_teachergrade")
    # Renaming writes a language column; ``name`` only reads back the active one.
    response = auth_client(staff).patch(_detail("teacher-grade", grade.pk), {"name_en": "Senior"})
    assert response.status_code == 200

    grade.refresh_from_db()
    assert grade.name == "Senior"


# --- lesson type bounds ---------------------------------------------------------------------

@pytest.mark.django_db
def test_a_lesson_type_refuses_an_upside_down_range(auth_client, make_staff):
    """The participant bounds decide whether a lesson may be created at all, so
    an impossible range would quietly block every lesson of that type."""
    staff = make_staff("school_settings.view_lessontype", "school_settings.add_lessontype")
    response = auth_client(staff).post(
        _list("lesson-type"),
        {"name": "Broken", "min_participants": 5, "max_participants": 2},
        format="json",
    )
    assert response.status_code == 400
    assert "max_participants" in response.data
    assert not LessonType.objects.filter(name="Broken").exists()


@pytest.mark.django_db
def test_a_lesson_type_accepts_a_sane_range(auth_client, make_staff):
    staff = make_staff("school_settings.view_lessontype", "school_settings.add_lessontype")
    response = auth_client(staff).post(
        _list("lesson-type"),
        {"name": "Trio", "min_participants": 2, "max_participants": 3},
        format="json",
    )
    assert response.status_code == 201


# --- exchange rates are not edited by hand ------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("method", ["post", "patch", "delete"])
def test_exchange_rates_cannot_be_written(
    auth_client, make_staff, currency_usd, method,
):
    """Rates come from the NBU job. The rights are not what stops a hand edit —
    the viewset is read-only, so the routes are simply absent."""
    from datetime import date
    from decimal import Decimal

    from school_settings.models import ExchangeRate

    rate = ExchangeRate.objects.create(
        currency=currency_usd, rate=Decimal("41.50"), date=date(2026, 1, 1),
    )
    staff = make_staff(
        "school_settings.view_exchangerate", "school_settings.add_exchangerate",
        "school_settings.change_exchangerate", "school_settings.delete_exchangerate",
    )
    url = _list("exchange-rate") if method == "post" else _detail("exchange-rate", rate.pk)

    assert getattr(auth_client(staff), method)(url, {}).status_code == 405


# --- the cabinet duration list --------------------------------------------------------------------

@pytest.mark.django_db
def test_cabinet_durations_reject_anonymous(api_client):
    assert api_client.get(CABINET_DURATIONS_URL).status_code == 401


@pytest.mark.django_db
def test_cabinet_durations_need_no_reference_right(auth_client, teacher):
    """The lesson form reads this list, so it is open to any signed-in user and
    does not ask for the admin view_duration right."""
    assert auth_client(teacher.user).get(CABINET_DURATIONS_URL).status_code == 200


@pytest.mark.django_db
def test_cabinet_durations_hide_the_inactive_ones(auth_client, teacher, duration_45):
    """Deactivating a duration has to take it out of the form, otherwise the
    only thing the flag does is hide it from the admin list."""
    duration_45.is_active = False
    duration_45.save()

    response = auth_client(teacher.user).get(CABINET_DURATIONS_URL)
    assert duration_45.pk not in [row["id"] for row in response.data["results"]]


@pytest.mark.django_db
def test_cabinet_durations_are_read_only(auth_client, teacher):
    before = Duration.objects.count()

    response = auth_client(teacher.user).post(CABINET_DURATIONS_URL, {"minutes": 7})
    assert response.status_code == 405
    assert Duration.objects.count() == before


@pytest.mark.django_db
def test_cabinet_durations_carry_the_system_flag(auth_client, teacher):
    """The lesson form preselects the system duration, so the flag has to be in
    the payload — the first row by minutes is not the system one."""
    response = auth_client(teacher.user).get(CABINET_DURATIONS_URL)
    rows = response.data["results"]
    assert all("is_system" in row for row in rows)
    assert any(row["is_system"] for row in rows)
