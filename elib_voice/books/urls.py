"""
books/urls.py
User-facing book endpoints only.
Admin book management has moved to admin_panel/urls.py
"""

from django.urls import path
from .views import (
    GenreListView,
    BookListView, BookDetailView, BookPageView,
    UpdateProgressView, ReadingHistoryView,
    SavedBooksView, SaveToggleView,
    BookRequestView, BookRatingView,
)

urlpatterns = [
    # ── Genres ────────────────────────────────────────────────
    path("genres/",                             GenreListView.as_view(),      name="genres"),

    # ── Book browsing ─────────────────────────────────────────
    path("",                                    BookListView.as_view(),       name="book-list"),
    path("<int:book_id>/",                      BookDetailView.as_view(),     name="book-detail"),
    path("<int:book_id>/page/<int:page_num>/",  BookPageView.as_view(),       name="book-page"),

    # ── Reading ───────────────────────────────────────────────
    path("<int:book_id>/progress/",             UpdateProgressView.as_view(), name="update-progress"),
    path("<int:book_id>/rate/",                 BookRatingView.as_view(),     name="rate-book"),
    path("<int:book_id>/save/",                 SaveToggleView.as_view(),     name="save-book"),
    path("history/",                            ReadingHistoryView.as_view(), name="reading-history"),
    path("saved/",                              SavedBooksView.as_view(),     name="saved-books"),

    # ── Book requests (user side) ─────────────────────────────
    path("request/",                            BookRequestView.as_view(),    name="book-request"),
]
