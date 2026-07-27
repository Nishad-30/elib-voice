"""
elib_voice/urls.py — root URL configuration
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import TemplateView
from django.http import JsonResponse
from django.views import View


class HealthCheckView(View):
    def get(self, request):
        import shutil
        status  = "ok"
        details = {}

        # Check database
        try:
            from django.db import connection
            connection.ensure_connection()
            details["db"] = "connected"
        except Exception as e:
            details["db"] = f"error: {str(e)[:50]}"
            status = "degraded"

        # Check STT model loaded
        try:
            from voice_bot.views import _stt_backend
            details["stt"] = _stt_backend or "not_loaded"
        except Exception:
            details["stt"] = "not_loaded"

        # Check disk usage (media directory)
        try:
            from django.conf import settings
            total, used, free = shutil.disk_usage(str(settings.MEDIA_ROOT))
            disk_pct = round((used / total) * 100, 1)
            details["disk_usage_pct"] = disk_pct
            if disk_pct > 90:
                status = "degraded"
        except Exception:
            details["disk_usage_pct"] = "unknown"

        # Check Pinecone (optional — don't fail health if Pinecone is slow)
        details["pinecone"] = "not_checked"  # add real check if needed

        return JsonResponse({
            "status":  status,
            "project": "E-lib Voice",
            **details
        })


urlpatterns = [
    # ── Django built-in admin ─────────────────────────────────
    path("django-admin/", admin.site.urls),

    # ── Health check ──────────────────────────────────────────
    path("health/", HealthCheckView.as_view(), name="health"),
    path("favicon.ico", lambda r: __import__("django.http",fromlist=["FileResponse"]).FileResponse(
        open("frontend/static/assets/favicon.ico","rb"), content_type="image/x-icon"
    ), name="favicon"),

    # ── API Routes ────────────────────────────────────────────
    path("api/users/",           include("users.urls")),
    path("api/books/",           include("books.urls")),
    path("api/chatbot/",         include("chatbot.urls")),
    path("api/voice-bot/",       include("voice_bot.urls")),
    path("api/recommendations/", include("recommendations.urls")),
    path("api/admin/",           include("admin_panel.urls")),   # ← admin panel API

    # ── Public pages ──────────────────────────────────────────
    path("",               TemplateView.as_view(template_name="mlp.html"),   name="landing"),
    path("signup/",        TemplateView.as_view(template_name="sup.html"),   name="signup-page"),
    path("login/",         TemplateView.as_view(template_name="lp.html"),    name="login-page"),
    path("profile-setup/", TemplateView.as_view(template_name="up.html"),    name="profile-setup"),
    path("logout/",        TemplateView.as_view(template_name="logout.html"),name="logout-page"),

    # ── User pages ────────────────────────────────────────────
    path("dashboard/",       TemplateView.as_view(template_name="udp.html"),  name="dashboard"),
    path("search/",          TemplateView.as_view(template_name="usp.html"),  name="search"),
    path("recommendations/", TemplateView.as_view(template_name="ubr.html"),  name="recommendations-page"),
    path("chatbot/",         TemplateView.as_view(template_name="aca.html"),  name="chatbot-page"),
    path("request/",         TemplateView.as_view(template_name="brp.html"),  name="book-request-page"),
    path("book/<int:book_id>/",      TemplateView.as_view(template_name="ubdp.html"), name="book-detail-page"),
    path("book/<int:book_id>/read/", TemplateView.as_view(template_name="abp.html"),  name="audiobook"),

    # ── Admin pages ───────────────────────────────────────────
    path("admin/",           TemplateView.as_view(template_name="adp.html"),             name="admin-dashboard"),
    path("admin/books/",     TemplateView.as_view(template_name="abap.html"),            name="admin-books"),
    path("admin/book/<int:book_id>/", TemplateView.as_view(template_name="admin_book_edit.html"), name="admin-book-edit-page"),
    path("admin/requests/",  TemplateView.as_view(template_name="admin_requests.html"),  name="admin-requests-page"),
    path("admin/users/",     TemplateView.as_view(template_name="admin_users.html"),     name="admin-users-page"),
    path("admin/signup/",    TemplateView.as_view(template_name="asp.html"),             name="admin-signup-page"),
    path("admin/voice-logs/",TemplateView.as_view(template_name="admin_voice_logs.html"),  name="admin-voice-logs-page"),

] + static(settings.MEDIA_URL,  document_root=settings.MEDIA_ROOT) \
  + static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
