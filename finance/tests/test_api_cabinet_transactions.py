from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from finance.models import Transaction, TransactionCode
from finance.services import register_transaction

STUDENT_URL = reverse("student-transaction-list")
TEACHER_URL = reverse("teacher-transaction-list")


def _ids(response):
    return [row["id"] for row in response.data["results"]]


@pytest.fixture
def other_student(make_user, currency_uah):
    user = make_user(is_student=True, first_name="Bob")
    profile = user.studentprofile
    profile.currency = currency_uah
    profile.save()
    return profile


@pytest.fixture
def own_topup(student, currency_uah):
    return register_transaction(
        student.account, Decimal(500), currency_uah, TransactionCode.MANUAL_TOPUP,
        comment="own money",
    )


@pytest.fixture
def other_topup(other_student, currency_uah):
    return register_transaction(
        other_student.account, Decimal(900), currency_uah, TransactionCode.MANUAL_TOPUP,
        comment="someone else's money",
    )


@pytest.fixture
def teacher_accrual(teacher, currency_uah):
    return register_transaction(
        teacher.account, Decimal(300), currency_uah, TransactionCode.TEACHER_ACCRUAL,
    )


# --- who gets in ------------------------------------------------------------------

@pytest.mark.django_db
@pytest.mark.parametrize("url", [STUDENT_URL, TEACHER_URL])
def test_cabinet_ledger_rejects_anonymous(api_client, url):
    assert api_client.get(url).status_code == 401


# --- scope --------------------------------------------------------------------------

@pytest.mark.django_db
def test_student_sees_only_their_own_ledger(auth_client, student, own_topup, other_topup):
    response = auth_client(student.user).get(STUDENT_URL)
    assert response.status_code == 200
    assert _ids(response) == [own_topup.pk]


@pytest.mark.django_db
def test_the_account_filter_cannot_reach_another_ledger(
    auth_client, student, own_topup, other_topup, other_student,
):
    """TransactionFilter exposes ``account``, so the id can be typed into the
    query by hand. The scope has to survive that: money is the one thing where
    reading someone else's rows is as bad as writing them."""
    response = auth_client(student.user).get(
        STUDENT_URL, {"account": other_student.account_id},
    )
    assert response.status_code == 200
    assert _ids(response) == []


@pytest.mark.django_db
def test_a_teacher_ledger_is_empty_for_a_student(auth_client, student, own_topup):
    """The two endpoints are scoped through different relations, so a student
    asking for the teacher ledger gets nothing rather than their own rows."""
    response = auth_client(student.user).get(TEACHER_URL)
    assert response.status_code == 200
    assert _ids(response) == []


@pytest.mark.django_db
def test_teacher_sees_only_their_own_accruals(
    auth_client, teacher, teacher_accrual, other_topup,
):
    response = auth_client(teacher.user).get(TEACHER_URL)
    assert response.status_code == 200
    assert _ids(response) == [teacher_accrual.pk]


@pytest.mark.django_db
def test_a_student_ledger_is_empty_for_a_teacher(auth_client, teacher, teacher_accrual):
    response = auth_client(teacher.user).get(STUDENT_URL)
    assert response.status_code == 200
    assert _ids(response) == []


# --- shape and filters -----------------------------------------------------------------

@pytest.mark.django_db
def test_the_row_carries_no_account_reference(auth_client, student, own_topup):
    """The ledger is the owner's own, so the account id is noise — and one less
    identifier handed to the client."""
    response = auth_client(student.user).get(STUDENT_URL)
    assert "account" not in response.data["results"][0]


@pytest.mark.django_db
def test_an_expense_keeps_its_sign(auth_client, student, currency_uah):
    """Amounts are stored signed by direction, and the cabinet shows them as
    stored — a payout must not read as a top-up."""
    register_transaction(
        student.account, Decimal(200), currency_uah, TransactionCode.MANUAL_PAYOUT,
    )
    response = auth_client(student.user).get(STUDENT_URL)
    assert Decimal(response.data["results"][0]["amount"]) == Decimal("-200.00")


@pytest.mark.django_db
def test_filtering_by_type(auth_client, student, currency_uah, own_topup):
    register_transaction(
        student.account, Decimal(200), currency_uah, TransactionCode.MANUAL_PAYOUT,
    )
    response = auth_client(student.user).get(
        STUDENT_URL, {"type": TransactionCode.MANUAL_TOPUP},
    )
    assert _ids(response) == [own_topup.pk]


@pytest.mark.django_db
def test_filtering_by_period(auth_client, student, own_topup, currency_uah):
    # The date is set at creation: a stored transaction can neither be saved
    # again nor updated through the manager, which is the whole point of it
    Transaction.objects.create(
        account=student.account,
        amount=Decimal(100),
        currency=currency_uah,
        type=TransactionCode.MANUAL_TOPUP,
        date=timezone.localdate() - timedelta(days=30),
    )

    response = auth_client(student.user).get(
        STUDENT_URL, {"date_from": timezone.localdate().isoformat()},
    )
    assert _ids(response) == [own_topup.pk]


# --- the ledger is read-only -----------------------------------------------------------

@pytest.mark.django_db
def test_the_cabinet_ledger_has_no_write_route(auth_client, student, currency_uah):
    """Only ListModelMixin, so there is nothing to post to."""
    response = auth_client(student.user).post(
        STUDENT_URL,
        {"amount": "1000", "type": TransactionCode.MANUAL_TOPUP, "currency": currency_uah.pk},
    )
    assert response.status_code == 405


@pytest.mark.django_db
def test_the_cabinet_ledger_has_no_detail_route(auth_client, student, own_topup):
    """No RetrieveModelMixin either: there is no per-row URL to guess at."""
    response = auth_client(student.user).get(f"{STUDENT_URL}{own_topup.pk}/")
    assert response.status_code == 404
