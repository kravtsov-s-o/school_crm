from decimal import Decimal

import pytest
from django.urls import reverse

from finance.models import Transaction, TransactionCode

LIST_URL = reverse("transaction-list")


def _detail(pk):
    return reverse("transaction-detail", args=[pk])


@pytest.fixture
def payload(student, currency_uah):
    return {
        "account": student.account_id,
        "type": TransactionCode.MANUAL_TOPUP.value,
        "amount": "500.00",
        "currency": currency_uah.pk,
        "comment": "Cash",
    }


# --- who gets in -------------------------------------------------------------------

@pytest.mark.django_db
def test_admin_transactions_reject_anonymous(api_client):
    assert api_client.get(LIST_URL).status_code == 401


@pytest.mark.django_db
def test_admin_transactions_reject_a_student(auth_client, student):
    assert auth_client(student.user).get(LIST_URL).status_code == 403


@pytest.mark.django_db
def test_reading_requires_the_view_right(auth_client, make_staff):
    assert auth_client(make_staff()).get(LIST_URL).status_code == 403


@pytest.mark.django_db
def test_reading_works_with_the_view_right(auth_client, make_staff):
    assert auth_client(make_staff("finance.view_transaction")).get(LIST_URL).status_code == 200


# --- append-only ----------------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("method", ["patch", "put", "delete"])
def test_a_stored_transaction_cannot_be_touched(
    auth_client, make_staff, student, currency_uah, method,
):
    """The ledger is append-only, and the rights are not what stops it: there is
    no route at all, so even a staff member holding change and delete gets 405.
    A correction is a new row of its own."""
    stored = Transaction.objects.create(
        account=student.account,
        amount=Decimal(100),
        currency=currency_uah,
        type=TransactionCode.MANUAL_TOPUP,
    )
    staff = make_staff(
        "finance.view_transaction", "finance.change_transaction", "finance.delete_transaction",
    )

    response = getattr(auth_client(staff), method)(_detail(stored.pk), {"amount": "1.00"})
    assert response.status_code == 405

    stored.refresh_from_db()
    assert stored.amount == Decimal("100.00")


# --- create ----------------------------------------------------------------------------

@pytest.mark.django_db
def test_creating_requires_the_add_right(auth_client, make_staff, payload):
    staff = make_staff("finance.view_transaction")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 403
    assert not Transaction.objects.exists()


@pytest.mark.django_db
def test_a_top_up_is_stored_positive(auth_client, make_staff, payload, student):
    staff = make_staff("finance.view_transaction", "finance.add_transaction")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 201

    stored = Transaction.objects.get(pk=response.data["id"])
    assert stored.amount == Decimal("500.00")
    assert student.account.balance == Decimal("500.00")


@pytest.mark.django_db
def test_a_payout_is_stored_negative(auth_client, make_staff, payload, student):
    """Amount goes in positive and the direction of the code decides the sign,
    so an operator cannot make a payout that adds money by typing a minus."""
    payload["type"] = TransactionCode.MANUAL_PAYOUT.value

    staff = make_staff("finance.view_transaction", "finance.add_transaction")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 201

    stored = Transaction.objects.get(pk=response.data["id"])
    assert stored.amount == Decimal("-500.00")
    assert student.account.balance == Decimal("-500.00")


@pytest.mark.django_db
def test_a_negative_amount_cannot_flip_the_direction(auth_client, make_staff, payload):
    payload["amount"] = "-500.00"

    staff = make_staff("finance.view_transaction", "finance.add_transaction")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 201

    stored = Transaction.objects.get(pk=response.data["id"])
    assert stored.amount == Decimal("500.00")


@pytest.mark.django_db
@pytest.mark.parametrize("code", [
    TransactionCode.LESSON_CHARGE,
    TransactionCode.LESSON_REFUND,
    TransactionCode.TEACHER_ACCRUAL,
    TransactionCode.TEACHER_REFUND,
])
def test_automatic_codes_cannot_be_posted_by_hand(auth_client, make_staff, payload, code):
    """The four lesson codes are written by the status machine and tie a row to
    a lesson. A hand-made one would be money without a lesson behind it."""
    payload["type"] = code.value

    staff = make_staff("finance.view_transaction", "finance.add_transaction")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 400
    assert "type" in response.data
    assert not Transaction.objects.exists()


@pytest.mark.django_db
def test_the_currency_must_match_the_account(auth_client, make_staff, payload, currency_usd):
    """An account has no currency of its own — it takes the owner's. A row in
    another currency would be summed into the balance as if it were the same
    money."""
    payload["currency"] = currency_usd.pk

    staff = make_staff("finance.view_transaction", "finance.add_transaction")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 400
    assert "currency" in response.data
    assert not Transaction.objects.exists()


@pytest.mark.django_db
def test_a_manual_row_cannot_be_pinned_to_a_lesson(auth_client, make_staff, payload, lesson):
    """``lesson`` is read-only: only the status machine links money to a lesson,
    and that link is what a revert uses to find what to give back."""
    payload["lesson"] = lesson.pk

    staff = make_staff("finance.view_transaction", "finance.add_transaction")
    response = auth_client(staff).post(LIST_URL, payload, format="json")
    assert response.status_code == 201

    stored = Transaction.objects.get(pk=response.data["id"])
    assert stored.lesson_id is None


# --- read -------------------------------------------------------------------------------

@pytest.mark.django_db
def test_the_admin_row_names_its_account(auth_client, make_staff, student, currency_uah):
    """Unlike the cabinet ledger, the admin one spans everybody, so each row has
    to say whose it is."""
    stored = Transaction.objects.create(
        account=student.account,
        amount=Decimal(100),
        currency=currency_uah,
        type=TransactionCode.MANUAL_TOPUP,
    )
    staff = make_staff("finance.view_transaction")

    response = auth_client(staff).get(_detail(stored.pk))
    assert response.status_code == 200
    assert response.data["account"]["id"] == student.account_id


@pytest.mark.django_db
def test_search_finds_a_row_by_comment(auth_client, make_staff, student, currency_uah):
    Transaction.objects.create(
        account=student.account, amount=Decimal(100), currency=currency_uah,
        type=TransactionCode.MANUAL_TOPUP, comment="Scholarship",
    )
    Transaction.objects.create(
        account=student.account, amount=Decimal(50), currency=currency_uah,
        type=TransactionCode.MANUAL_TOPUP, comment="Cash",
    )

    staff = make_staff("finance.view_transaction")
    response = auth_client(staff).get(LIST_URL, {"search": "Scholar"})
    assert response.data["count"] == 1
