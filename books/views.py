"""
books/views.py
User-facing book API endpoints.
Admin book management is in admin_panel/views.py
"""

import logging
from django.db.models import Q
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.pagination import PageNumberPagination

from .models import Genre, Book, BookPage, ReadingHistory, SavedBook, BookRequest, BookRating
from .serializers import (
    GenreSerializer, BookListSerializer, BookDetailSerializer,
    BookPageSerializer, ReadingHistorySerializer,
    SavedBookSerializer, BookRequestSerializer, BookRatingSerializer,
)

logger = logging.getLogger("books")


class BookPagination(PageNumberPagination):
    page_size             = 12
    page_size_query_param = "page_size"
    max_page_size         = 48


# ── Genres ────────────────────────────────────────────────────
class GenreListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(GenreSerializer(Genre.objects.all(), many=True).data)


# ── Book list + search ────────────────────────────────────────
class BookListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        qs = Book.objects.filter(is_available=True).select_related("genre")

        q = request.query_params.get("q", "").strip()
        if q:
            import re
            clean_q = re.sub(r'\b(books|book|novel|novels)\b', '', q, flags=re.IGNORECASE).strip()
            search_terms = clean_q.split() if clean_q else q.split()
            
            for term in search_terms:
                qs = qs.filter(
                    Q(title__icontains=term) |
                    Q(author__icontains=term) |
                    Q(description__icontains=term)
                )

        genre_slug = request.query_params.get("genre")
        if genre_slug:
            qs = qs.filter(
                Q(genre__slug=genre_slug) |
                Q(secondary_genres__slug=genre_slug)
            ).distinct()

        if request.query_params.get("featured"):
            qs = qs.filter(is_featured=True)

        if request.query_params.get("trending"):
            qs = qs.filter(is_trending=True)

        sort = request.query_params.get("sort", "-created_at")
        allowed = ["title","-title","average_rating","-average_rating","created_at","-created_at"]
        if sort in allowed:
            qs = qs.order_by(sort)

        paginator  = BookPagination()
        page       = paginator.paginate_queryset(qs, request)
        serializer = BookListSerializer(page, many=True, context={"request": request})
        return paginator.get_paginated_response(serializer.data)


# ── Book detail ───────────────────────────────────────────────
class BookDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, book_id):
        try:
            book = Book.objects.select_related("genre").prefetch_related(
                "secondary_genres"
            ).get(id=book_id, is_available=True)
        except Book.DoesNotExist:
            return Response({"error": "Book not found."}, status=404)

        if request.user.is_authenticated:
            from recommendations.models import UserBookInteraction
            UserBookInteraction.objects.create(
                user=request.user, book=book,
                interaction_type="viewed", implicit_score=1.0
            )

        return Response(BookDetailSerializer(book, context={"request": request}).data)


# ── Book page (audiobook) ─────────────────────────────────────
class BookPageView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, book_id, page_num):
        # Try exact match first
        book_page = BookPage.objects.filter(book_id=book_id, page_number=page_num).first()

        if not book_page:
            # Blank pages are skipped during PDF extraction — fall back to nearest available
            book_page = (
                BookPage.objects.filter(book_id=book_id, page_number__gte=page_num)
                .order_by("page_number").first()
                or
                BookPage.objects.filter(book_id=book_id, page_number__lt=page_num)
                .order_by("-page_number").first()
            )

        if not book_page:
            return Response({"error": "No pages found for this book."}, status=404)

        if not book_page.audio_cache_path:
            try:
                from ai_models.tts_engine import generate_page_audio
                book_page.audio_cache_path = generate_page_audio(book_page)
                book_page.save(update_fields=["audio_cache_path"])
            except Exception as e:
                logger.warning(f"TTS generation failed for page {page_num}: {e}")

        return Response(BookPageSerializer(book_page, context={"request": request}).data)


# ── Reading progress ──────────────────────────────────────────
class UpdateProgressView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, book_id):
        try:
            book = Book.objects.get(id=book_id)
        except Book.DoesNotExist:
            return Response({"error": "Book not found."}, status=404)

        current_page = int(request.data.get("current_page", 1))
        history, _   = ReadingHistory.objects.get_or_create(
            user=request.user, book=book
        )
        history.update_progress(current_page, book.total_pages or 1)

        from recommendations.models import UserBookInteraction
        UserBookInteraction.objects.create(
            user=request.user, book=book,
            interaction_type="read", implicit_score=3.0
        )

        return Response({
            "message":          "Progress updated.",
            "progress_percent": history.progress_percent,
        })


# ── Reading history ───────────────────────────────────────────
class ReadingHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        history = ReadingHistory.objects.filter(
            user=request.user
        ).select_related("book", "book__genre")
        return Response(ReadingHistorySerializer(
            history, many=True, context={"request": request}
        ).data)


# ── Saved books ───────────────────────────────────────────────
class SavedBooksView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        saved = SavedBook.objects.filter(
            user=request.user
        ).select_related("book", "book__genre")
        return Response(SavedBookSerializer(
            saved, many=True, context={"request": request}
        ).data)


class SaveToggleView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, book_id):
        try:
            book = Book.objects.get(id=book_id)
        except Book.DoesNotExist:
            return Response({"error": "Book not found."}, status=404)

        saved, created = SavedBook.objects.get_or_create(
            user=request.user, book=book
        )
        if not created:
            saved.delete()
            return Response({"saved": False, "message": "Removed from library."})

        from recommendations.models import UserBookInteraction
        UserBookInteraction.objects.create(
            user=request.user, book=book,
            interaction_type="saved", implicit_score=2.0
        )
        return Response({"saved": True, "message": "Saved to library."})


# ── Book request (user submits) ───────────────────────────────
class BookRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = BookRequestSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save(user=request.user)
            return Response({
                "message": "Book request submitted.",
                "request": serializer.data,
            }, status=201)
        return Response(serializer.errors, status=400)

    def get(self, request):
        requests = BookRequest.objects.filter(user=request.user)
        return Response(BookRequestSerializer(requests, many=True).data)


# ── Book rating ───────────────────────────────────────────────
class BookRatingView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, book_id):
        try:
            book = Book.objects.get(id=book_id)
        except Book.DoesNotExist:
            return Response({"error": "Book not found."}, status=404)

        rating_value = request.data.get("rating")
        if not rating_value:
            return Response({"error": "Rating is required."}, status=400)

        rating_obj, _ = BookRating.objects.update_or_create(
            user=request.user,
            book=book,
            defaults={"rating": int(rating_value),
                      "review": request.data.get("review", "")}
        )
        serializer = BookRatingSerializer(rating_obj)
        return Response({"message": "Rating saved.", "rating": serializer.data})
