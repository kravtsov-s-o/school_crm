from rest_framework import permissions


class IsTeacherUser(permissions.BasePermission):
    """Allows only users with the ``is_teacher`` flag (safe for AnonymousUser)."""

    def has_permission(self, request, view):
        return getattr(request.user, "is_teacher", False)


class HasModelPermission(permissions.BasePermission):
    """Checks one explicitly named model permission (e.g. ``users.change_user``).

    For custom ``@action`` endpoints: ``DjangoModelPermissions`` maps POST to the
    ``add`` right, so an action that semantically means "change" has to state its
    own right. Subclass and set ``perm``."""

    perm = ""

    def has_permission(self, request, view):
        return bool(request.user and request.user.has_perm(self.perm))


class CanChangeUser(HasModelPermission):
    """Right to change a User — used by the admin set-password action."""

    perm = "users.change_user"


class DjangoModelPermissionsWithView(permissions.DjangoModelPermissions):
    """``DjangoModelPermissions`` that also guards reading.

    DRF leaves GET/HEAD/OPTIONS unchecked, so any staff member can read every
    admin endpoint regardless of the rights granted through their groups. Here
    GET and HEAD require the ``view_*`` right; OPTIONS stays open because the
    SPA reads choice lists from it before a form is filled in."""

    perms_map = {
        **permissions.DjangoModelPermissions.perms_map,
        "GET": ["%(app_label)s.view_%(model_name)s"],
        "HEAD": ["%(app_label)s.view_%(model_name)s"],
    }


class CanChangeLesson(HasModelPermission):
    """Right to change a Lesson — used by the admin change-status action."""

    perm = "lessons.change_lesson"
