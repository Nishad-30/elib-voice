"""
admin_panel/urls.py
All admin API routes under /api/admin/
"""

from django.urls import path
from .views import (
    DashboardStatsView,
    BookListView, BookDetailView, BookToggleView, BookProcessView,
    RequestListView, RequestActionView,
    UserListView, UserDetailView,
    VoiceBotLogsView,
)

urlpatterns = [
    # ── Dashboard ─────────────────────────────────────────────
    path("stats/",                    DashboardStatsView.as_view(), name="admin-stats"),

    # ── Books ─────────────────────────────────────────────────
    path("books/",                    BookListView.as_view(),       name="admin-book-list"),
    path("books/<int:book_id>/",      BookDetailView.as_view(),     name="admin-book-detail"),
    path("books/<int:book_id>/toggle/", BookToggleView.as_view(),   name="admin-book-toggle"),
    path("books/<int:book_id>/process/",BookProcessView.as_view(),  name="admin-book-process"),

    # ── Book Requests ─────────────────────────────────────────
    path("requests/",                 RequestListView.as_view(),    name="admin-request-list"),
    path("requests/<int:request_id>/",RequestActionView.as_view(),  name="admin-request-action"),

    # ── Users ─────────────────────────────────────────────────
    path("users/",                    UserListView.as_view(),       name="admin-user-list"),
    path("users/<int:user_id>/",      UserDetailView.as_view(),     name="admin-user-detail"),

    # ── Voice Bot Logs ────────────────────────────────────────
    path("voice-logs/",               VoiceBotLogsView.as_view(),   name="admin-voice-logs"),
]
