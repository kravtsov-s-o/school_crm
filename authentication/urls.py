from django.urls import path

from authentication.views import (
    CookieTokenBlacklistView,
    CookieTokenObtainPairView,
    CookieTokenRefreshView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
)

urlpatterns = [
    path("login/", CookieTokenObtainPairView.as_view(), name="jwt-login"),
    path("refresh/", CookieTokenRefreshView.as_view(), name="jwt-refresh"),
    path("logout/", CookieTokenBlacklistView.as_view(), name="jwt-logout"),
    path("password-reset/", PasswordResetRequestView.as_view(), name="password-reset"),
    path("password-reset/confirm/", PasswordResetConfirmView.as_view(),
         name="password-reset-confirm"),
]
