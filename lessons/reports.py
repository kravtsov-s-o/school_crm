from django.db.models import Count, Sum

from finance.models import Transaction
from lessons.models import Lesson
from users.models import StudentProfile


class PeriodReport:
    """A period of lessons counted by student, lesson type and duration, plus the
    money those very lessons moved on one account.

    Three questions, three queries. Counting per student needs the ``students``
    m2m, and that join multiplies a group lesson into one row per participant;
    counting the lessons themselves must not touch that join at all. Money lives
    in another table.

    The period applies to ``start_at`` and nothing else. Money is reached through
    ``Transaction.lesson``, never through ``Transaction.date``, so the sum always
    describes exactly the lessons in the table — see
    ``finance.services.register_transaction``.

    Only three things differ between owners: which of the period's lessons are
    theirs (``get_lessons``), whose account holds the money (``account``) and
    which participants belong in the rows (``cells_filter``).
    """

    # Both statuses move money (lessons.services.LessonChangeStatus), so a report
    # cannot tell them apart: either way it is work that was paid for.
    STATUSES = (Lesson.Status.CONDUCTED, Lesson.Status.MISSED)

    def __init__(self, owner, date_from, date_to):
        self.owner = owner
        self.date_from = date_from
        self.date_to = date_to
        self.lessons = self.get_lessons()

    @property
    def account(self):
        """The account whose rows are this report's money."""
        raise NotImplementedError

    @property
    def cells_filter(self):
        """How the participants behind the rows are narrowed.

        Lessons with no participants are left out — the m2m is a LEFT JOIN and
        they would arrive as a row with no student. They are still counted in
        ``get_lesson_counts`` and still paid for in ``get_money``.
        """
        return {"students__isnull": False}

    def get_lessons(self):
        """The period's lessons that belong to this owner."""
        raise NotImplementedError

    def period_lessons(self):
        """Every lesson of the period that moved money, whoever it belongs to."""
        return Lesson.objects.filter(
            status__in=self.STATUSES,
            start_at__date__gte=self.date_from,
            start_at__date__lte=self.date_to,
        )

    def get_period(self):
        return {"date_from": self.date_from, "date_to": self.date_to}

    def get_money(self):
        """What the period's lessons moved on the owner's account, by currency.

        Every transaction of theirs tied to those lessons, not just one direction:
        a refund then cancels its own accrual, so a lesson conducted, reverted and
        conducted again counts once. Grouped by currency because the currency sits
        on the row itself — if the owner's currency was ever changed, older rows
        keep the old one and adding them up would be meaningless.
        """
        rows = (Transaction.objects
                .filter(account=self.account, lesson__in=self.lessons)
                .values("currency__code")
                .annotate(amount=Sum("amount"))
                .order_by())

        return [{"currency": row["currency__code"], "amount": row["amount"]} for row in rows]

    def get_seats(self):
        """Every (lesson, participant) pair of the period — the table bodies.

        Not aggregated, unlike the footer: a row of the table is a set of people
        and not a person, and a set can only be assembled by walking the seats of
        each lesson. The type's name and the duration's minutes ride along next to
        the ids they depend on, so the labels cost no second query.

        Lessons with no participants are left out — the m2m is a LEFT JOIN and they
        would arrive as a seat with no student. They are still counted in
        ``get_lesson_counts`` and still paid for in ``get_money``.
        """
        return (self.lessons
                .filter(**self.cells_filter)
                .values("id",
                        "students__id",
                        "lesson_type_id",
                        "lesson_type__name",
                        "duration__minutes"))

    def get_lesson_counts(self):
        """The lessons themselves, by type and duration — the footer.

        A separate query that never mentions ``students``: one group lesson is one
        lesson however many people sat in it. This is the figure the owner checks
        against their own notes, so it must not be the sum of the cells above.
        """
        return (self.lessons
                .values("lesson_type_id", "duration__minutes")
                .annotate(count=Count("id")))

    def get_groups(self):
        """One group per lesson type, each a table of participant sets by duration.

        A row is who sat in the lesson, not one of them: a group lesson used to
        spread into a row per student, each saying one, under a footer saying the
        lesson was one — the table argued with itself. Keyed by the set, every
        lesson falls into exactly one row, and the column adds up to the footer.
        A one-to-one type has sets of one, so its table is a list of students as
        before. A group's line-up rarely changes, so the rows stay few.

        Types and durations without lessons never show up — there is nothing to
        filter out, they are simply absent from the result.
        """
        seats = list(self.get_seats())
        students = StudentProfile.objects.select_related("user").in_bulk(
            {seat["students__id"] for seat in seats}
        )

        lessons = {}
        for seat in seats:
            lesson = lessons.setdefault(seat["id"], {
                "lesson_type": {"id": seat["lesson_type_id"],
                                "name": seat["lesson_type__name"]},
                "minutes": seat["duration__minutes"],
                "students": set(),
            })
            lesson["students"].add(seat["students__id"])

        groups = {}
        for lesson in lessons.values():
            group = groups.setdefault(lesson["lesson_type"]["id"], {
                "lesson_type": lesson["lesson_type"],
                "durations": set(),
                "rows": {},
                "lessons": {},
                "lessons_total": 0,
            })
            row = group["rows"].setdefault(frozenset(lesson["students"]), {
                "students": sorted(
                    (students[pk] for pk in lesson["students"]),
                    key=lambda student: (student.user.last_name, student.user.first_name),
                ),
                "counts": {},
            })
            row["counts"][lesson["minutes"]] = row["counts"].get(lesson["minutes"], 0) + 1

        # Columns come from this pass, not from the rows: every duration a row can
        # mention is counted here too, plus any that participant-less lessons used,
        # so no row can hold a column the header is missing.
        for total in self.get_lesson_counts():
            group = groups.get(total["lesson_type_id"])
            if group is None:
                continue  # nobody in the rows under this type — no table to put them under

            group["durations"].add(total["duration__minutes"])
            group["lessons"][total["duration__minutes"]] = total["count"]
            group["lessons_total"] += total["count"]

        return self._as_lists(groups)

    @staticmethod
    def _as_lists(groups):
        """Turn the maps into ordered lists: types by name, columns by minutes,
        students by name.

        Sorting belongs here rather than in the queries: ordering by a column in
        SQL drags it into the GROUP BY, which would split the groups apart and
        leave every count equal to one.
        """
        result = []

        for group in sorted(groups.values(), key=lambda g: g["lesson_type"]["name"]):
            group["durations"] = sorted(group["durations"])
            group["rows"] = sorted(
                group["rows"].values(),
                key=lambda row: [(student.user.last_name, student.user.first_name)
                                 for student in row["students"]],
            )
            result.append(group)

        return result


class TeacherPeriodReport(PeriodReport):
    """A teacher's own summary for a period: how many lessons of each type and
    duration they gave each student, and what those lessons earned."""

    @property
    def account(self):
        return self.owner.account

    def get_lessons(self):
        return self.period_lessons().filter(teacher=self.owner)

    def build(self):
        """The whole report as plain data, ready for the response serializer."""
        return {
            "period": self.get_period(),
            "earned": self.get_money(),
            "groups": self.get_groups(),
        }


class CompanyPeriodReport(PeriodReport):
    """A company's summary for a period: the lessons it paid for, who sat in them,
    and what each lesson type cost it.

    Only lessons its own account was charged for. A company student whose seat the
    company did not cover — a personal plan of their own — pays it themselves, and
    such a lesson is none of the company's business, so the counts and the money
    always describe one and the same set of lessons.

    The rows list the company's own students only: a group lesson may seat somebody
    else's employee, and that person is nobody to show here. The company is read
    off the student's profile as it stands now, so a student who has since left
    takes their lessons out of the rows while those lessons stay in the footer and
    in the money.
    """

    @property
    def account(self):
        return self.owner.account

    @property
    def cells_filter(self):
        return {"students__company": self.owner}

    def get_lessons(self):
        # Through a subquery and not a join on ``transactions``: the join would
        # multiply a lesson by the number of its rows, and Count("id") in the cells
        # would count those rows instead of lessons.
        paid = Transaction.objects.filter(account=self.account).values("lesson")
        return self.period_lessons().filter(pk__in=paid)

    def get_totals(self):
        """Per lesson type and duration: how many seats the company paid for, and
        their cost.

        Grouped by both, because an hour and half an hour are not the same line in
        an invoice: three personal lessons of 30 minutes and one of 60 are two
        facts, and added together they are neither.

        Seats and not lessons: the company is charged once per participant, so this
        is the count its money answers to. For a one-to-one type a seat is a lesson;
        for a group type the seats are what the body of the table adds up to, while
        the footer there keeps counting the lessons themselves.
        """
        totals = {}

        def line(lesson_type_id, name, minutes):
            return totals.setdefault((lesson_type_id, minutes), {
                "lesson_type": {"id": lesson_type_id, "name": name},
                "minutes": minutes,
                "seats": 0,
                "amounts": [],
            })

        for row in (self.lessons
                .filter(**self.cells_filter)
                .values("lesson_type_id", "lesson_type__name", "duration__minutes")
                .annotate(seats=Count("id"))
                .order_by()):
            total = line(row["lesson_type_id"],
                         row["lesson_type__name"],
                         row["duration__minutes"])
            total["seats"] = row["seats"]

        for row in (Transaction.objects
                .filter(account=self.account, lesson__in=self.lessons)
                .values("lesson__lesson_type_id",
                        "lesson__lesson_type__name",
                        "lesson__duration__minutes",
                        "currency__code")
                .annotate(amount=Sum("amount"))
                .order_by()):
            # A line can arrive with money and no seats: everyone it was paid for
            # has left the company since
            total = line(row["lesson__lesson_type_id"],
                         row["lesson__lesson_type__name"],
                         row["lesson__duration__minutes"])
            total["amounts"].append({"currency": row["currency__code"],
                                     "amount": row["amount"]})

        return sorted(totals.values(),
                      key=lambda total: (total["lesson_type"]["name"], total["minutes"]))

    def build(self):
        """The whole report as plain data, ready for the response serializer."""
        return {
            "period": self.get_period(),
            "charged": self.get_money(),
            "groups": self.get_groups(),
            "totals": self.get_totals(),
        }
