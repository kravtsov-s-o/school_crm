from decimal import Decimal

import pytest
from django.urls import reverse

from companies.models import Company
from finance.models import Transaction, TransactionCode
from pricing.models import PersonalPlan

LIST_URL = reverse("company-list")


def _detail(pk):
    return reverse("company-detail", args=[pk])


@pytest.fixture
def company(currency_uah):
    return Company.objects.create(name="ACME", currency=currency_uah)


@pytest.fixture
def twin_plan(currency_uah, language_en, lesson_type_personal):
    """A second plan under the same key as ``personal_plan``: legal to create,
    illegal to attach to the same owner."""
    return PersonalPlan.objects.create(
        name="Personal UAH, negotiated", currency=currency_uah,
        language=language_en, lesson_type=lesson_type_personal,
    )


@pytest.fixture
def group_plan(currency_uah, language_en, lesson_type_group):
    return PersonalPlan.objects.create(
        name="Group UAH", currency=currency_uah,
        language=language_en, lesson_type=lesson_type_group,
    )


@pytest.fixture
def payload(currency_uah):
    return {"name": "Globex", "currency": currency_uah.pk, "coverage_percent": 50}


# --- the door -------------------------------------------------------------------------

@pytest.mark.django_db
def test_companies_reject_anonymous(api_client):
    assert api_client.get(LIST_URL).status_code == 401


@pytest.mark.django_db
def test_companies_reject_a_student(auth_client, student):
    assert auth_client(student.user).get(LIST_URL).status_code == 403


@pytest.mark.django_db
def test_reading_requires_the_view_right(auth_client, make_staff):
    assert auth_client(make_staff()).get(LIST_URL).status_code == 403


@pytest.mark.django_db
def test_reading_works_with_the_view_right(auth_client, make_staff, company):
    response = auth_client(make_staff("companies.view_company")).get(LIST_URL)
    assert response.status_code == 200
    assert [row["id"] for row in response.data["results"]] == [company.pk]


# --- create and the account ----------------------------------------------------------------

@pytest.mark.django_db
def test_creating_requires_the_add_right(auth_client, make_staff, payload):
    staff = make_staff("companies.view_company")
    assert auth_client(staff).post(LIST_URL, payload, format="json").status_code == 403
    assert not Company.objects.filter(name="Globex").exists()


@pytest.mark.django_db
def test_a_new_company_comes_with_an_account(auth_client, make_staff, payload):
    """A company pays for its students' lessons, so it needs somewhere for that
    money to sit from the moment it exists — the signal opens the account."""
    staff = make_staff("companies.view_company", "companies.add_company")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 201

    created = Company.objects.get(pk=response.data["id"])
    assert created.account_id is not None
    assert created.account.balance == 0


# --- balance ---------------------------------------------------------------------------------

@pytest.mark.django_db
def test_the_balance_comes_from_the_ledger(
    auth_client, make_staff, company, currency_uah,
):
    company.refresh_from_db()
    Transaction.objects.create(
        account=company.account, amount=Decimal(1000), currency=currency_uah,
        type=TransactionCode.MANUAL_TOPUP,
    )

    staff = make_staff("companies.view_company")
    response = auth_client(staff).get(_detail(company.pk))
    assert Decimal(response.data["balance"]) == Decimal("1000.00")


@pytest.mark.django_db
def test_the_balance_cannot_be_written(auth_client, make_staff, company):
    """``balance`` is read-only and derived, so a figure typed into the payload
    has to be ignored rather than stored next to the real one."""
    staff = make_staff("companies.view_company", "companies.change_company")
    response = auth_client(staff).patch(
        _detail(company.pk), {"balance": "99999.00"}, format="json",
    )
    assert response.status_code == 200
    assert Decimal(response.data["balance"]) == Decimal("0.00")


# --- coverage ------------------------------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("value", [101, 200, -1])
def test_coverage_stays_within_a_hundred_percent(auth_client, make_staff, payload, value):
    """Coverage is the share of a lesson the company pays. Above 100 it would
    pay more than the lesson costs; below zero it would charge the company's
    own student."""
    payload["coverage_percent"] = value

    staff = make_staff("companies.view_company", "companies.add_company")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 400
    assert "coverage_percent" in response.data


@pytest.mark.django_db
def test_full_coverage_is_accepted(auth_client, make_staff, payload):
    payload["coverage_percent"] = 100

    staff = make_staff("companies.view_company", "companies.add_company")
    assert auth_client(staff).post(LIST_URL, payload, format="json").status_code == 201


# --- currency --------------------------------------------------------------------------

@pytest.mark.django_db
def test_a_plan_in_another_currency_is_refused(
    auth_client, make_staff, payload, personal_plan, currency_usd,
):
    """The plan decides what a lesson costs and the company pays it from an
    account kept in its own currency. Mixing them would bill hryvnia against a
    dollar balance."""
    personal_plan.currency = currency_usd
    personal_plan.save()
    payload["personal_plans"] = [personal_plan.pk]

    staff = make_staff("companies.view_company", "companies.add_company")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 400
    assert "personal_plans" in response.data


@pytest.mark.django_db
def test_a_plan_in_the_same_currency_is_accepted(
    auth_client, make_staff, payload, personal_plan,
):
    payload["personal_plans"] = [personal_plan.pk]

    staff = make_staff("companies.view_company", "companies.add_company")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 201
    assert list(Company.objects.get(pk=response.data["id"]).personal_plans.all()) == [
        personal_plan,
    ]


@pytest.mark.django_db
def test_the_currency_cannot_be_changed_under_the_students(
    auth_client, make_staff, company, student, currency_usd,
):
    """Students keep their own currency and their lessons are already billed in
    it. Re-denominating the company would leave their history unreadable."""
    student.company = company
    student.save()

    staff = make_staff("companies.view_company", "companies.change_company")
    response = auth_client(staff).patch(
        _detail(company.pk), {"currency": currency_usd.pk}, format="json",
    )
    assert response.status_code == 400
    assert "currency" in response.data

    company.refresh_from_db()
    assert company.currency_id != currency_usd.pk


@pytest.mark.django_db
def test_the_currency_can_be_changed_while_nobody_is_enrolled(
    auth_client, make_staff, company, currency_usd,
):
    staff = make_staff("companies.view_company", "companies.change_company")
    response = auth_client(staff).patch(
        _detail(company.pk), {"currency": currency_usd.pk}, format="json",
    )
    assert response.status_code == 200

    company.refresh_from_db()
    assert company.currency_id == currency_usd.pk


# --- one plan per key ------------------------------------------------------------------

@pytest.mark.django_db
def test_two_plans_cannot_share_a_key(
    auth_client, make_staff, payload, personal_plan, twin_plan,
):
    """``SeatPriceResolver`` takes ``.first()`` among the attached plans, so two
    of them under one key would price a lesson by the plan's name."""
    payload["personal_plans"] = [personal_plan.pk, twin_plan.pk]

    staff = make_staff("companies.view_company", "companies.add_company")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 400
    assert "personal_plans" in response.data
    assert not Company.objects.filter(name="Globex").exists()


@pytest.mark.django_db
def test_plans_of_different_lesson_types_are_accepted(
    auth_client, make_staff, payload, personal_plan, group_plan,
):
    """One plan per lesson type is what the M2M is for."""
    payload["personal_plans"] = [personal_plan.pk, group_plan.pk]

    staff = make_staff("companies.view_company", "companies.add_company")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 201
    assert Company.objects.get(pk=response.data["id"]).personal_plans.count() == 2


@pytest.mark.django_db
def test_a_second_plan_for_a_key_cannot_be_attached_later(
    auth_client, make_staff, company, personal_plan, twin_plan,
):
    """The realistic way in: the company already has its tariff and someone
    attaches another one on top of it."""
    company.personal_plans.add(personal_plan)

    staff = make_staff("companies.view_company", "companies.change_company")
    response = auth_client(staff).patch(
        _detail(company.pk),
        {"personal_plans": [personal_plan.pk, twin_plan.pk]},
        format="json",
    )
    assert response.status_code == 400
    assert list(company.personal_plans.all()) == [personal_plan]


# --- delete ----------------------------------------------------------------------------

@pytest.mark.django_db
def test_deleting_requires_the_delete_right(auth_client, make_staff, company):
    staff = make_staff("companies.view_company", "companies.change_company")
    assert auth_client(staff).delete(_detail(company.pk)).status_code == 403

    company.refresh_from_db()
    assert company.is_active is True


@pytest.mark.django_db
def test_deleting_a_company_deactivates_it(auth_client, make_staff, company):
    """``Company.delete`` is soft, the same way ``User.delete`` is: the row
    stays and only the flag goes down. Nothing in the viewset does this — the
    model does, so the shell and the Django admin behave the same way."""
    staff = make_staff("companies.view_company", "companies.delete_company")
    assert auth_client(staff).delete(_detail(company.pk)).status_code == 204

    company.refresh_from_db()
    assert company.is_active is False


@pytest.mark.django_db
def test_deleting_an_enrolled_company_keeps_its_students(
    auth_client, make_staff, company, student,
):
    """This is what the soft delete is for. A real delete would hit the PROTECT
    on ``StudentProfile.company`` and answer with a 500; deactivating leaves the
    enrolment intact, so the history of who paid for which lesson still reads."""
    student.company = company
    student.save()

    staff = make_staff("companies.view_company", "companies.delete_company")
    assert auth_client(staff).delete(_detail(company.pk)).status_code == 204

    company.refresh_from_db()
    student.refresh_from_db()
    assert company.is_active is False
    assert student.company_id == company.pk


@pytest.mark.django_db
def test_deleting_a_company_keeps_its_money(
    auth_client, make_staff, company, currency_uah,
):
    """The account and its ledger outlive the deactivation: the balance is what
    the school still owes the company or the other way round."""
    company.refresh_from_db()
    Transaction.objects.create(
        account=company.account, amount=Decimal(1000), currency=currency_uah,
        type=TransactionCode.MANUAL_TOPUP,
    )

    staff = make_staff("companies.view_company", "companies.delete_company")
    auth_client(staff).delete(_detail(company.pk))

    company.refresh_from_db()
    assert company.account.balance == Decimal("1000.00")


@pytest.mark.django_db
def test_a_deactivated_company_is_still_listed(auth_client, make_staff, company):
    """Soft-deleted is not hidden: the list filters by ``is_active`` on request,
    so an operator can find the company again and switch it back on."""
    staff = make_staff("companies.view_company", "companies.delete_company")
    client = auth_client(staff)
    client.delete(_detail(company.pk))

    response = client.get(LIST_URL, {"is_active": "false"})
    assert [row["id"] for row in response.data["results"]] == [company.pk]


# --- list tools ------------------------------------------------------------------------

@pytest.mark.django_db
def test_search_finds_a_company_by_name(auth_client, make_staff, company, currency_uah):
    Company.objects.create(name="Globex", currency=currency_uah)

    staff = make_staff("companies.view_company")
    response = auth_client(staff).get(LIST_URL, {"search": "Glob"})
    assert [row["name"] for row in response.data["results"]] == ["Globex"]


@pytest.mark.django_db
def test_filtering_by_active(auth_client, make_staff, company, currency_uah):
    Company.objects.create(name="Globex", currency=currency_uah, is_active=False)

    staff = make_staff("companies.view_company")
    response = auth_client(staff).get(LIST_URL, {"is_active": "true"})
    assert [row["id"] for row in response.data["results"]] == [company.pk]
