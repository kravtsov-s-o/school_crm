from decimal import Decimal

import pytest
from django.urls import reverse

from pricing.models import PersonalPlan, SchoolPrice, TeacherRate

# The three grids share PriceAdminBaseSerializer but each has its own row model,
# so the wiring is checked on all three rather than on one of them
GRIDS = ["school-price", "teacher-rate", "personal-plan"]

MODELS = {
    "school-price": SchoolPrice,
    "teacher-rate": TeacherRate,
    "personal-plan": PersonalPlan,
}

PERMS = {
    "school-price": "schoolprice",
    "teacher-rate": "teacherrate",
    "personal-plan": "personalplan",
}


def _list(basename):
    return reverse(f"{basename}-list")


def _detail(basename, pk):
    return reverse(f"{basename}-detail", args=[pk])


def _perms(basename, *actions):
    return [f"pricing.{action}_{PERMS[basename]}" for action in ("view", *actions)]


@pytest.fixture
def payload(currency_uah, language_en, lesson_type_personal, duration_60, duration_45, grade):
    """A full grid: the header plus two priced rows."""

    def _make(basename, name=None, **overrides):
        name = name or f"Grid for {basename}"
        data = {
            # ``name`` is the resolved read of a translated field and the
            # serializer keeps it read-only -- a write names the language
            # column. Both required languages are filled: with neither of them
            # the base column stays empty, and a second plan would collide with
            # the first on its unique index.
            "name_en": name,
            "name_uk": f"{name} (uk)",
            "currency": currency_uah.pk,
            "language": language_en.pk,
            "lesson_type": lesson_type_personal.pk,
            "rows": [
                {"duration": duration_60.pk, "amount": "400.00"},
                {"duration": duration_45.pk, "amount": "300.00"},
            ],
        }
        if basename == "teacher-rate":
            data["grade"] = grade.pk
        return {**data, **overrides}

    return _make


# --- the door -----------------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("basename", GRIDS)
def test_price_grids_reject_anonymous(api_client, basename):
    assert api_client.get(_list(basename)).status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize("basename", GRIDS)
def test_price_grids_reject_a_teacher(auth_client, teacher, basename):
    """Rates are what a teacher is paid. Reading the grid is an admin matter —
    a teacher sees only the figure on their own lesson."""
    assert auth_client(teacher.user).get(_list(basename)).status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("basename", GRIDS)
def test_price_grids_need_their_view_right(auth_client, make_staff, basename):
    assert auth_client(make_staff()).get(_list(basename)).status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("basename", GRIDS)
def test_price_grids_open_with_their_view_right(auth_client, make_staff, basename):
    staff = make_staff(*_perms(basename))
    assert auth_client(staff).get(_list(basename)).status_code == 200


# --- nested rows: create ---------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("basename", GRIDS)
def test_a_grid_is_created_with_its_rows(auth_client, make_staff, payload, basename):
    """Each grid writes into its own row model. A header saved without its rows
    would resolve to no price at all once a lesson is conducted."""
    staff = make_staff(*_perms(basename, "add"))
    response = auth_client(staff).post(_list(basename), payload(basename), format="json")
    assert response.status_code == 201

    plan = MODELS[basename].objects.get(pk=response.data["id"])
    assert plan.rows.count() == 2
    assert sorted(row.amount for row in plan.rows.all()) == [
        Decimal("300.00"), Decimal("400.00"),
    ]


@pytest.mark.django_db
@pytest.mark.parametrize("basename", GRIDS)
def test_creating_a_grid_needs_the_add_right(auth_client, make_staff, payload, basename):
    staff = make_staff(*_perms(basename))
    response = auth_client(staff).post(_list(basename), payload(basename), format="json")
    assert response.status_code == 403
    assert not MODELS[basename].objects.exists()


@pytest.mark.django_db
def test_a_duration_cannot_be_priced_twice_in_one_grid(
    auth_client, make_staff, payload, duration_60,
):
    """Two rows for the same duration would make the resolved price depend on
    row order. The database constraint would fail with a 500, so the serializer
    catches it first."""
    staff = make_staff(*_perms("school-price", "add"))
    data = payload("school-price", rows=[
        {"duration": duration_60.pk, "amount": "400.00"},
        {"duration": duration_60.pk, "amount": "900.00"},
    ])

    response = auth_client(staff).post(_list("school-price"), data, format="json")
    assert response.status_code == 400
    assert "rows" in response.data
    assert not SchoolPrice.objects.exists()


@pytest.mark.django_db
def test_a_grid_cannot_be_created_without_a_rows_key(auth_client, make_staff, payload):
    staff = make_staff(*_perms("school-price", "add"))
    data = payload("school-price")
    del data["rows"]

    response = auth_client(staff).post(_list("school-price"), data, format="json")
    assert response.status_code == 400
    assert "rows" in response.data


# --- nested rows: update is replace-all -----------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("basename", GRIDS)
def test_sending_rows_replaces_the_whole_grid(
    auth_client, make_staff, payload, basename, duration_60,
):
    """Rows are replaced, not merged: the form posts the grid as the operator
    sees it, so a duration cleared on screen has to disappear from the plan."""
    staff = make_staff(*_perms(basename, "add", "change"))
    client = auth_client(staff)

    created = client.post(_list(basename), payload(basename), format="json")
    plan = MODELS[basename].objects.get(pk=created.data["id"])
    assert plan.rows.count() == 2

    response = client.patch(
        _detail(basename, plan.pk),
        {"rows": [{"duration": duration_60.pk, "amount": "555.00"}]},
        format="json",
    )
    assert response.status_code == 200

    rows = list(plan.rows.all())
    assert len(rows) == 1
    assert rows[0].amount == Decimal("555.00")


@pytest.mark.django_db
def test_an_update_without_rows_leaves_the_grid_alone(auth_client, make_staff, payload):
    """``rows`` absent and ``rows`` empty are different things: renaming a plan
    from the list must not wipe its prices."""
    staff = make_staff(*_perms("school-price", "add", "change"))
    client = auth_client(staff)

    created = client.post(_list("school-price"), payload("school-price"), format="json")
    plan = SchoolPrice.objects.get(pk=created.data["id"])

    response = client.patch(
        _detail("school-price", plan.pk), {"name_en": "Renamed"}, format="json",
    )
    assert response.status_code == 200

    plan.refresh_from_db()
    assert plan.name == "Renamed"
    assert plan.rows.count() == 2


@pytest.mark.django_db
def test_updating_a_grid_needs_the_change_right(auth_client, make_staff, school_price):
    staff = make_staff(*_perms("school-price"))
    response = auth_client(staff).patch(
        _detail("school-price", school_price.pk), {"name_en": "Renamed"}, format="json",
    )
    assert response.status_code == 403


# --- the key ----------------------------------------------------------------------------------

@pytest.mark.django_db
def test_two_school_prices_cannot_share_a_key(auth_client, make_staff, payload):
    """currency + language + lesson_type is what the resolver looks a price up
    by, so a second row under the same key would make the answer arbitrary."""
    staff = make_staff(*_perms("school-price", "add"))
    client = auth_client(staff)

    assert client.post(_list("school-price"), payload("school-price"), format="json"
                       ).status_code == 201

    response = client.post(
        _list("school-price"), payload("school-price", name="Another"), format="json",
    )
    assert response.status_code == 400
    assert SchoolPrice.objects.count() == 1


@pytest.mark.django_db
def test_personal_plans_may_share_a_key_on_purpose(auth_client, make_staff, payload):
    """A personal plan is a shareable tariff, so several of them exist for the
    same key and a student is pointed at one of them by name. PersonalPlan
    clears the unique constraint its base class declares — that is deliberate,
    and this test is here so clearing it is not read later as an oversight."""
    staff = make_staff(*_perms("personal-plan", "add"))
    client = auth_client(staff)

    assert client.post(_list("personal-plan"), payload("personal-plan"), format="json"
                       ).status_code == 201
    response = client.post(
        _list("personal-plan"), payload("personal-plan", name="Corporate"), format="json",
    )
    assert response.status_code == 201
    assert PersonalPlan.objects.count() == 2


@pytest.mark.django_db
def test_two_grids_cannot_share_a_name(auth_client, make_staff, payload):
    """The name is how a plan is picked in the student form, so it is unique."""
    staff = make_staff(*_perms("personal-plan", "add"))
    client = auth_client(staff)

    client.post(_list("personal-plan"), payload("personal-plan"), format="json")
    response = client.post(_list("personal-plan"), payload("personal-plan"), format="json")
    assert response.status_code == 400
    assert "name_en" in response.data


@pytest.mark.django_db
def test_teacher_rates_differ_by_grade(auth_client, make_staff, payload, grade):
    """A rate is keyed by grade as well, so the same lesson in the same language
    pays a junior and a senior differently."""
    from school_settings.models import TeacherGrade

    senior = TeacherGrade.objects.create(name="Senior", sort_order=2)
    staff = make_staff(*_perms("teacher-rate", "add"))
    client = auth_client(staff)

    assert client.post(_list("teacher-rate"), payload("teacher-rate"), format="json"
                       ).status_code == 201
    response = client.post(
        _list("teacher-rate"),
        payload("teacher-rate", name="Senior rate", grade=senior.pk),
        format="json",
    )
    assert response.status_code == 201
    assert TeacherRate.objects.count() == 2


# --- read -------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_the_list_is_served_without_rows(auth_client, make_staff, school_price):
    """The list uses a compact serializer: the grid of every plan on one page
    would be a row query per plan and nothing on screen uses it."""
    staff = make_staff(*_perms("school-price"))
    response = auth_client(staff).get(_list("school-price"))
    assert response.status_code == 200
    assert "rows" not in response.data["results"][0]


@pytest.mark.django_db
def test_the_detail_carries_the_grid(auth_client, make_staff, school_price):
    staff = make_staff(*_perms("school-price"))
    response = auth_client(staff).get(_detail("school-price", school_price.pk))
    assert response.status_code == 200
    assert len(response.data["rows"]) == school_price.rows.count()
    assert "duration" in response.data["rows"][0]


# --- delete ---------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_deleting_a_grid_needs_the_delete_right(auth_client, make_staff, school_price):
    staff = make_staff(*_perms("school-price", "change"))
    assert auth_client(staff).delete(
        _detail("school-price", school_price.pk)
    ).status_code == 403


@pytest.mark.django_db
def test_deleting_a_grid_takes_its_rows_with_it(auth_client, make_staff, school_price):
    from pricing.models import SchoolPriceRow

    staff = make_staff(*_perms("school-price", "delete"))
    assert auth_client(staff).delete(
        _detail("school-price", school_price.pk)
    ).status_code == 204
    assert not SchoolPriceRow.objects.filter(plan_id=school_price.pk).exists()
