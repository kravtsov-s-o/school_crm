from django.utils.translation import gettext_lazy as _

CURRENCY_MISMATCH = {
    "student": _("All plans must match the student currency."),
    "company": _("All plans must match the company currency."),
}

DUPLICATE_KEY = _("More than one plan attached for %(language)s, %(lesson_type)s.")


def validate_attached_plans(plans, currency, owner):
    """Checks the personal plans about to be attached to a student or a company.

    Two rules, neither of them enforceable in the database. ``PersonalPlan`` is a
    shared tariff reached through a M2M, so a constraint on its own fields would
    cap the whole school at one plan per key, and ``Model.clean()`` cannot see a
    M2M at all. That leaves the attach itself as the only place to look.

    * every plan is priced in the owner's currency, or one lesson would charge
      two currencies at once;
    * no two plans share a language and a lesson type, because
      ``SeatPriceResolver`` picks among the attached plans with ``.first()``.
      Two plans under one key make the price depend on ``Meta.ordering`` -- that
      is, on the plan's name.

    Returns the messages rather than raising them: the admin form and the API
    serializer raise different exceptions over the same rules.
    """
    plans = list(plans)
    errors = []

    if currency is not None and any(plan.currency_id != currency.id for plan in plans):
        errors.append(CURRENCY_MISMATCH[owner])

    seen = set()
    for plan in plans:
        key = (plan.language_id, plan.lesson_type_id)
        if key in seen:
            errors.append(
                DUPLICATE_KEY % {"language": plan.language, "lesson_type": plan.lesson_type}
            )
        seen.add(key)

    return errors
