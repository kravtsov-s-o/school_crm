from django.db.models import Count, Sum

from finance.models import Transaction
from lessons.models import Lesson
from users.models import StudentProfile


class TeacherPeriodReport:
    """A teacher's own summary for a period: how many lessons of each type and
    duration they gave each student, and what those lessons earned.

    Three questions, three queries. Counting per student needs the ``students``
    m2m, and that join multiplies a group lesson into one row per participant;
    counting the lessons themselves must not touch that join at all. Money lives
    in another table.

    The period applies to ``start_at`` and nothing else. Money is reached through
    ``Transaction.lesson``, never through ``Transaction.date``, so the sum always
    describes exactly the lessons in the table — see
    ``finance.services.register_transaction``.
    """

    # Both statuses move money (lessons.services.LessonChangeStatus), so a report
    # cannot tell them apart: either way it is work the teacher was paid for.
    STATUSES = (Lesson.Status.CONDUCTED, Lesson.Status.MISSED)

    def __init__(self, teacher, date_from, date_to):
        self.teacher = teacher
        self.date_from = date_from
        self.date_to = date_to
        self.lessons = Lesson.objects.filter(
            teacher=teacher,
            status__in=self.STATUSES,
            start_at__date__gte=date_from,
            start_at__date__lte=date_to,
        )

    def build(self):
        """The whole report as plain data, ready for the response serializer."""
        return {
            "period": {"date_from": self.date_from, "date_to": self.date_to},
            "earned": self.get_earned(),
            "groups": self.get_groups(),
        }

    def get_earned(self):
        """What the period's lessons brought the teacher, by currency.

        Every transaction of theirs tied to those lessons, not just the accruals:
        a refund then cancels its own accrual, so a lesson conducted, reverted and
        conducted again counts once. Grouped by currency because the currency sits
        on the row itself — if the profile's currency was ever changed, older rows
        keep the old one and adding them up would be meaningless.
        """
        rows = (Transaction.objects
                .filter(account=self.teacher.account, lesson__in=self.lessons)
                .values("currency__code")
                .annotate(amount=Sum("amount"))
                .order_by())

        return [{"currency": row["currency__code"], "amount": row["amount"]} for row in rows]

    def get_cells(self):
        """Lesson counts by student, lesson type and duration — the table bodies.

        The type's name and the duration's minutes are selected next to the ids
        they depend on: free in the GROUP BY, and no second query for the labels.
        Minutes are unique, so grouping by them is the same as grouping by id.

        Lessons with no participants are left out — the m2m is a LEFT JOIN and
        they would arrive as a row with no student. They are still counted in
        ``get_lesson_counts`` and still paid for in ``get_earned``.
        """
        return (self.lessons
                .filter(students__isnull=False)
                .values("students__id",
                        "lesson_type_id",
                        "lesson_type__name",
                        "duration__minutes")
                .annotate(count=Count("id")))

    def get_lesson_counts(self):
        """The lessons themselves, by type and duration — the footer.

        A separate query that never mentions ``students``: one group lesson is one
        lesson however many people sat in it. This is the figure a teacher checks
        against their own notes, so it must not be the sum of the cells above.
        """
        return (self.lessons
                .values("lesson_type_id", "duration__minutes")
                .annotate(count=Count("id")))

    def get_groups(self):
        """One group per lesson type, each a table of students by duration.

        Types and durations without lessons never show up — there is nothing to
        filter out, they are simply absent from the result.
        """
        cells = list(self.get_cells())
        students = StudentProfile.objects.select_related("user").in_bulk(
            {cell["students__id"] for cell in cells}
        )
        groups = {}

        for cell in cells:
            group = groups.setdefault(cell["lesson_type_id"], {
                "lesson_type": {"id": cell["lesson_type_id"],
                                "name": cell["lesson_type__name"]},
                "durations": set(),
                "rows": {},
                "lessons": {},
                "lessons_total": 0,
            })
            row = group["rows"].setdefault(cell["students__id"], {
                "student": students[cell["students__id"]],
                "counts": {},
            })
            row["counts"][cell["duration__minutes"]] = cell["count"]

        # Columns come from this pass, not from the cells: every duration a cell can
        # mention is counted here too, plus any that only participant-less lessons
        # used, so no row can hold a column the header is missing.
        for total in self.get_lesson_counts():
            group = groups.get(total["lesson_type_id"])
            if group is None:
                continue  # only participant-less lessons — no table to put them under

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
                key=lambda row: (row["student"].user.last_name,
                                 row["student"].user.first_name),
            )
            result.append(group)

        return result
