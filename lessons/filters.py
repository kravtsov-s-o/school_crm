import django_filters

from lessons.models import Lesson


class NumberInFilter(django_filters.BaseInFilter, django_filters.NumberFilter):
    """?students=1,2,3"""


class LessonFilter(django_filters.FilterSet):
    date = django_filters.DateFilter(field_name="start_at", lookup_expr="date")
    date_from = django_filters.DateFilter(field_name="start_at", lookup_expr="date__gte")
    date_to = django_filters.DateFilter(field_name="start_at", lookup_expr="date__lte")
    students = NumberInFilter(field_name="students__id", lookup_expr="in")
    company = django_filters.NumberFilter(field_name="students__company")

    class Meta:
        model = Lesson
        fields = ("status", "teacher", "language", "lesson_type",
                  "date", "date_from", "date_to", "company")
