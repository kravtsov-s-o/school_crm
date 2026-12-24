from django.utils import timezone


def signed_amount(amount, code):
    from finance.models import TransactionCode

    amount = abs(amount)
    if TransactionCode(code).direction == "expense":
        amount = -amount
    return amount


def register_transaction(account, amount, currency, code, lesson=None, comment=""):
    """
    Register transaction
    A lesson-driven row is dated by the lesson itself, not by the moment its
    status was changed: a lesson marked a week late still belongs to the day it
    was taught, so lesson counts and money reconcile on any period. The moment
    the row was actually written stays in ``created_at``.

    :param account:
    :param amount:
    :param currency:
    :param code:
    :param lesson:
    :param comment:
    :return: Transaction
    """
    from finance.models import Transaction

    return Transaction.objects.create(
        account=account,
        amount=amount,
        currency=currency,
        type=code,
        lesson=lesson,
        comment=comment,
        date=timezone.localdate(lesson.start_at) if lesson else timezone.localdate(),
    )
