from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from .views import (
    SignupView, EnrollVoiceView, LoginView, VoiceLoginView,
    CompleteProfileView, MeView, LogoutView, AdminSignupView
)

urlpatterns = [
    # Auth
    path("signup/",          SignupView.as_view(),          name="signup"),
    path("enroll-voice/",    EnrollVoiceView.as_view(),     name="enroll-voice"),
    path("login/",           LoginView.as_view(),           name="login"),
    path("voice-login/",     VoiceLoginView.as_view(),      name="voice-login"),
    path("logout/",          LogoutView.as_view(),          name="logout"),
    path("token/refresh/",   TokenRefreshView.as_view(),    name="token-refresh"),
    # Profile
    path("me/",              MeView.as_view(),              name="me"),
    path("complete-profile/",CompleteProfileView.as_view(), name="complete-profile"),
    # Admin
    path("admin/signup/",    AdminSignupView.as_view(),     name="admin-signup"),
]
