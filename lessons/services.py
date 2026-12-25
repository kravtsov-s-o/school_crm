import logging
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from finance.models import TransactionCode
from finance.services import register_transaction
from lessons.models import Lesson
from pricing.models import PriceSource
from pricing.services import SeatPriceResolver, TeacherRateResolver

logger = logging.getLogger(__name__)


# Allowed status transitions. ANNULLED is the soft delete for a lesson that can
# no longer be removed physically (its transactions reference it), so every state
# can reach it. Leaving it goes through PLANNED on purpose: reviving a voided
# lesson straight into a charged state would move money in one unnoticed click.
STATUS_TRANSITIONS = {
    Lesson.Status.PLANNED: {
        Lesson.Status.CONDUCTED, Lesson.Status.MISSED, Lesson.Status.ANNULLED,
    },
    Lesson.Status.CONDUCTED: {
        Lesson.Status.PLANNED, Lesson.Status.MISSED, Lesson.Status.ANNULLED,
    },
    Lesson.Status.MISSED: {
        Lesson.Status.PLANNED, Lesson.Status.CONDUCTED, Lesson.Status.ANNULLED,
    },
    Lesson.Status.ANNULLED: {Lesson.Status.PLANNED},
}


class LessonChangeStatus:
    """Changes one lesson's status and moves money to match the transition.

        Entering a charged state (CONDUCTED/MISSED) charges the students and accrues
        the teacher; leaving it refunds both. Transitions between two charged states
        (or between two non-charged) move no money. The lesson row is locked with
        select_for_update so concurrent status changes can't double-charge.
        Everything runs in one transaction.
        """

    def __init__(self, lesson, status):
        self.lesson = lesson
        self.status = status

    def apply(self):
        CHARGED = {Lesson.Status.CONDUCTED, Lesson.Status.MISSED}

        try:
            with transaction.atomic():
                self.lesson = Lesson.objects.select_for_update().get(pk=self.lesson.pk)
                old = self.lesson.status

                if self.status == old:
                    logger.warning("lesson %s: status already %s, nothing to do",
                                   self.lesson.pk, old)
                    return

                if self.status not in STATUS_TRANSITIONS[old]:
                    logger.warning("lesson %s: forbidden transition %s→%s",
                                   self.lesson.pk, old, self.status)
                    raise ValidationError(
                        {"status": _("A lesson cannot go from %(old)s to %(new)s.")
                                   % {"old": old, "new": self.status}}
                    )

                entering = old not in CHARGED and self.status in CHARGED
                leaving = old in CHARGED and self.status not in CHARGED

                self.lesson.status = self.status

                if entering:
                    lesson_code = TransactionCode.LESSON_CHARGE
                    teacher_code = TransactionCode.TEACHER_ACCRUAL
                elif leaving:
                    lesson_code = TransactionCode.LESSON_REFUND
                    teacher_code = TransactionCode.TEACHER_REFUND
                else:
                    self.lesson.save()
                    logger.info("lesson %s: status-only transition %s→%s (no money)",
                                   self.lesson.pk, old, self.status)
                    return

                teacher_price, teacher_currency, _source = self.get_teacher_price()
                register_transaction(
                    self.lesson.teacher.account,
                    teacher_price,
                    teacher_currency,
                    teacher_code,
                    self.lesson
                )

                total = Decimal("0.00")
                currency = None
                for student in self.lesson.students.all():
                    student_part, company_part, currency = self.calc_participant_price(student)
                    total += student_part + company_part
                    if student_part:
                        register_transaction(
                            student.account,
                            student_part,
                            currency,
                            lesson_code,
                            self.lesson
                        )
                    if company_part:
                        register_transaction(
                            student.company.account,
                            company_part,
                            currency,
                            lesson_code,
                            self.lesson
                        )

                self.lesson.lesson_price = total if entering else None
                self.lesson.lesson_currency = currency if entering else None

                self.lesson.save()
                logger.info("lesson %s: %s→%s applied", self.lesson.pk, old, self.status)
        except ValidationError:
            raise
        except Exception:
            logger.exception("lesson %s: applying failed → %s", self.lesson.pk, self.status)
            raise

    def calc_participant_price(self, student):
        student_price = SeatPriceResolver(
            student,
            self.lesson.language,
            self.lesson.lesson_type,
            self.lesson.duration
        ).resolve()

        if student_price.source == PriceSource.COMPANY:
            company_price = ((student_price.amount * student_price.coverage_percent / 100)
                             .quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
            price = student_price.amount - company_price
        else:
            price = student_price.amount
            company_price = 0

        return price, company_price, student_price.currency

    def get_teacher_price(self):
        teacher = self.lesson.teacher
        teacher_price = TeacherRateResolver(
            self.lesson.language,
            self.lesson.lesson_type,
            teacher.currency,
            self.lesson.duration,
            teacher.grade,
        ).resolve()

        return teacher_price.amount, teacher_price.currency, teacher_price.source


class LessonListChangeStatus:
    """Applies a status change to a queryset of lessons, each via
        LessonChangeStatus, all in one transaction (all-or-nothing).
        Returns the number of lessons actually changed."""

    def __init__(self, lessons, status):
        self.lessons = lessons
        self.status = status

    def update(self):
        count = 0
        with transaction.atomic():
            for lesson in self.lessons:
                if lesson.status != self.status:
                    LessonChangeStatus(lesson, self.status).apply()
                    count += 1

        return count
