from django.utils import timezone
from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme
from rest_framework_simplejwt.authentication import JWTAuthentication


class TimezoneJWTAuthentication(JWTAuthentication):
    """JWT-authentification, which also includes the user's
    time zone for the duration of the request."""

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is not None:
            user, _token = result
            if user.timezone:
                timezone.activate(user.timezone)
        return result


class TimezoneJWTScheme(SimpleJWTScheme):
    """Description of the schema for our JWT authentication subclass."""

    target_class = TimezoneJWTAuthentication
