from decimal import Decimal

import pytest
from django.urls import reverse

from finance.models import Transaction, TransactionCode

LIST_URL = reverse("account-list")


def _detail(pk):
    return reverse("account-detail", args=[pk])


@pytest.mark.django_db
def test_admin_accounts_reject_anonymous(api_client):
    assert api_client.get(LIST_URL).status_code == 401


@pytest.mark.django_db
def test_admin_accounts_reject_a_student(auth_client, student):
    assert auth_client(student.user).get(LIST_URL).status_code == 403


@pytest.mark.django_db
def test_reading_requires_the_view_right(auth_client, make_staff, student):
    assert auth_client(make_staff()).get(LIST_URL).status_code == 403


@pytest.mark.django_db
def test_reading_works_with_the_view_right(auth_client, make_staff, student):
    staff = make_staff("finance.view_account")
    response = auth_client(staff).get(LIST_URL)
    assert response.status_code == 200
    assert student.account_id in [row["id"] for row in response.data["results"]]


@pytest.mark.django_db
def test_the_balance_is_the_sum_of_the_ledger(
    auth_client, make_staff, student, currency_uah,
):
    """There is no balance column: the figure comes from the queryset annotation,
    so it cannot drift away from the rows it is made of."""
    Transaction.objects.create(
        account=student.account, amount=Decimal(500), currency=currency_uah,
        type=TransactionCode.MANUAL_TOPUP,
    )
    Transaction.objects.create(
        account=student.account, amount=Decimal(200), currency=currency_uah,
        type=TransactionCode.MANUAL_PAYOUT,
    )

    staff = make_staff("finance.view_account")
    response = auth_client(staff).get(_detail(student.account_id))
    assert response.status_code == 200
    assert Decimal(response.data["balance"]) == Decimal("300.00")


@pytest.mark.django_db
def test_an_empty_account_reads_as_zero(auth_client, make_staff, student):
    staff = make_staff("finance.view_account")
    response = auth_client(staff).get(_detail(student.account_id))
    assert Decimal(response.data["balance"]) == Decimal("0.00")


@pytest.mark.django_db
def test_the_row_says_whose_account_it_is(auth_client, make_staff, student):
    staff = make_staff("finance.view_account")
    response = auth_client(staff).get(_detail(student.account_id))
    assert "Student" in response.data["owner"]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("method", "detail"),
    [("post", False), ("patch", True), ("put", True), ("delete", True)],
)
def test_accounts_cannot_be_written(auth_client, make_staff, student, method, detail):
    """Accounts are created with their profile or company and never edited here,
    and the balance is derived — there is nothing on an account to write. The
    rights are not what stops it: the routes do not exist."""
    staff = make_staff(
        "finance.view_account", "finance.add_account",
        "finance.change_account", "finance.delete_account",
    )
    url = _detail(student.account_id) if detail else LIST_URL

    assert getattr(auth_client(staff), method)(url, {}).status_code == 405


@pytest.mark.django_db
def test_search_finds_an_account_by_its_owner(auth_client, make_staff, student, teacher):
    student.user.last_name = "Kovalenko"
    student.user.save(update_fields=["last_name"])

    staff = make_staff("finance.view_account")
    response = auth_client(staff).get(LIST_URL, {"search": "Kovalen"})
    assert [row["id"] for row in response.data["results"]] == [student.account_id]
