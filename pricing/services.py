from dataclasses import dataclass
from decimal import Decimal
from functools import cached_property

from pricing.models import PriceSource, SchoolPrice, TeacherRate
from school_settings.models import Duration


class PriceNotFound(Exception):
    """Raised when no price matches the requested key. There is no default price."""


@dataclass
class ResolvedPrice:
    """Outcome of price resolution: the amount, its currency, which tier produced
    it (``source``), and the company coverage percent (set only when it came from
    a company tariff, otherwise ``None``)."""

    amount: Decimal
    currency: object
    source: PriceSource
    coverage_percent: int | None = None


class BasePriceResolver:
    """Abstract resolver: find a price plan by key, then its row by duration.
    Subclasses set ``model`` and ``source`` and may extend ``get_plan_filter``."""

    model = None
    source = None

    def __init__(self, language, lesson_type, currency, duration):
        self.language = language
        self.lesson_type = lesson_type
        self.currency = currency
        self.duration = duration

    def get_plan_filter(self):
        return {
            "language": self.language,
            "lesson_type": self.lesson_type,
            "currency": self.currency,
            "is_active": True,
        }

    def resolve(self) -> ResolvedPrice:
        plan = self.model.objects.filter(**self.get_plan_filter()).first()
        if not plan:
            raise PriceNotFound("no plan for this key")
        row = plan.rows.filter(duration=self.row_duration).first()
        if not row:
            raise PriceNotFound(f"plan has no row for this duration ({self.row_duration})")
        return ResolvedPrice(row.amount, self.currency, self.source)

    @cached_property
    def row_duration(self):
        """The duration a price row is looked up by.

        A lesson type with ``duration_affects_price`` off is priced per lesson,
        not per minute, so its grid holds a single row -- the system duration's.
        The lesson keeps a duration of its own, it simply does not reach the
        price. Without this substitution a 90-minute lesson of such a type would
        find no row and raise ``PriceNotFound``, and its status change would fail.
        """
        if self.lesson_type.duration_affects_price:
            return self.duration
        return Duration.objects.filter(is_system=True).first()


class SchoolPriceResolver(BasePriceResolver):
    """Resolves the school base price grid. The fallback tier for a student."""

    model = SchoolPrice
    source = PriceSource.SCHOOL


class TeacherRateResolver(BasePriceResolver):
    """Resolves a teacher's pay rate. Keyed additionally by grade."""

    model = TeacherRate
    source = PriceSource.TEACHER

    def __init__(self, language, lesson_type, currency, duration, grade):
        super().__init__(language, lesson_type, currency, duration)
        self.grade = grade

    def get_plan_filter(self):
        return {**super().get_plan_filter(), "grade": self.grade}


class SeatPriceResolver(SchoolPriceResolver):
    """Resolves the full seat price for a student's lesson, in priority order:
    company tariff -> personal plan -> school grid. Payer-neutral: the company/
    student split is applied downstream from ``source``/``coverage_percent``."""

    def __init__(self, student, language, lesson_type, duration):
        super().__init__(language, lesson_type, student.currency, duration)
        self.student = student

    def resolve(self) -> ResolvedPrice:
        return self._from_company() or self._from_personal() or super().resolve()

    def _from_company(self):
        if not self.student.company_id:
            return None

        plan = self.student.company.personal_plans.filter(**self.get_plan_filter()).first()

        if not plan:
            return None
        row = plan.rows.filter(duration=self.row_duration).first()
        return ResolvedPrice(
            row.amount,
            self.currency,
            PriceSource.COMPANY,
            coverage_percent=self.student.company.coverage_percent
        ) if row else None

    def _from_personal(self):
        plan = self.student.personal_plans.filter(**self.get_plan_filter()).first()

        if not plan:
            return None
        row = plan.rows.filter(duration=self.row_duration).first()
        return ResolvedPrice(row.amount, self.currency, PriceSource.PERSONAL) if row else None


class BasePriceBoard:
    """Every price one cabinet can show, grouped the way its tabs need it.

    A resolver answers "what does this one lesson cost"; a board answers "what
    can be charged or paid at all". Both walk the same tiers in the same order,
    so the two must agree, and a test pins that: a showcase that drifts from
    the charge is worse than no showcase.

    What differs is the direction of the lookup. A resolver is handed a
    language, a lesson type and a duration and finds one amount. Here nothing is
    given but the profile: the currency and the languages come from it, and the
    lesson types are stored nowhere at all -- they are whatever the tariffs
    happen to price. So a board is built out of the plans themselves, one query
    per tier, rather than by resolving every cell.

    Resolution is per plan: the winning plan for a (language, lesson type) pair
    shows its whole grid. A plan with no rows at all is skipped and the next
    tier takes over, because that is what a resolver does with it anyway -- it
    finds no row and falls through. Within a tier, a key served by several plans
    takes the first by name, matching the resolver's ``.first()``.

    A profile with no currency gets an empty board instead of an error. That is
    a profile left half-filled after a cabinet was switched on, and the cabinet
    showing nothing is a better symptom than a 500.
    """

    model = None
    source = None

    def __init__(self, profile):
        self.profile = profile

    def build(self):
        board = {"currency": self.profile.currency, "languages": []}
        if not self.profile.currency_id:
            return board

        grouped = {}
        for plan, source, rows in self.get_winning_plans().values():
            language = grouped.setdefault(
                plan.language_id, {"language": plan.language, "lesson_types": []}
            )
            language["lesson_types"].append(
                {"lesson_type": plan.lesson_type, "source": source, "rows": rows}
            )

        board["languages"] = self._as_lists(grouped)
        return board

    def get_winning_plans(self):
        """The plan that wins each (language, lesson type) key. A single tier
        here; a board with more of them overrides this and writes the lowest
        tier first, so the higher ones overwrite it."""
        return self.get_plans(self.model.objects, self.source)

    def get_plans(self, manager, source):
        """One tier's plans for this profile's key, keyed by (language, lesson
        type). Rows are materialised here: an empty plan is dropped so the tier
        below it can win the key."""
        plans = (
            manager.filter(**self.get_plan_filter())
            .select_related("language", "lesson_type")
            .prefetch_related("rows__duration")
        )

        found = {}
        for plan in plans:
            rows = list(plan.rows.all())
            if rows:
                found.setdefault((plan.language_id, plan.lesson_type_id), (plan, source, rows))
        return found

    def get_plan_filter(self):
        """The same key as ``BasePriceResolver.get_plan_filter``, as far as a
        board knows it: a resolver is handed one language, a board takes them
        all."""
        return {
            "currency": self.profile.currency,
            "language__in": self.profile.languages.all(),
            "is_active": True,
        }

    @staticmethod
    def _as_lists(grouped):
        """Flattens the grouping into ordered lists: languages and lesson types
        by name, so the cabinet's tabs don't reshuffle between requests."""
        languages = sorted(grouped.values(), key=lambda item: item["language"].name)
        for language in languages:
            language["lesson_types"].sort(key=lambda item: item["lesson_type"].name)
        return languages


class StudentPriceBoard(BasePriceBoard):
    """Every price a student can be charged: company tariff, then personal plan,
    then the school grid -- the order ``SeatPriceResolver`` charges by."""

    def get_winning_plans(self):
        plans = self.get_plans(SchoolPrice.objects, PriceSource.SCHOOL)
        plans.update(self.get_plans(self.profile.personal_plans, PriceSource.PERSONAL))
        if self.profile.company_id:
            plans.update(self.get_plans(self.profile.company.personal_plans, PriceSource.COMPANY))
        return plans


class TeacherRateBoard(BasePriceBoard):
    """What the school pays this teacher, by language and lesson type.

    One tier, so nothing overrides anything: a rate is found or it is not. The
    key carries the grade as well, and ``unique_teachers_rates_key`` keeps it
    unique, so unlike the student's board there is never a tie to break. A
    teacher with no grade is a key of its own and not an error -- the resolver
    reads ``grade=None`` the same way.

    Narrowed to the teacher's own lesson types, which a student has no
    equivalent of. Note that nothing stops a lesson of another type from being
    assigned to them -- only the admin form offers their types -- so a rate can
    be paid that this board does not show. Closing that belongs on the lesson.
    """

    model = TeacherRate
    source = PriceSource.TEACHER

    def get_plan_filter(self):
        return {
            **super().get_plan_filter(),
            "lesson_type__in": self.profile.lesson_types.all(),
            "grade": self.profile.grade,
        }
