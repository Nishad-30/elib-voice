"""recommendations/views.py"""

import json
import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from books.serializers import BookListSerializer
from books.models import Book

logger = logging.getLogger("recommendations")


class RecommendationsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            from ai_models.recommendation_engine import get_recommendations
            book_ids = get_recommendations(request.user.id)
        except Exception as e:
            logger.warning(f"Recommendation engine failed: {e}. Falling back to popular books.")
            book_ids = list(
                Book.objects.filter(is_available=True)
                .order_by("-average_rating", "-created_at")
                .values_list("id", flat=True)[:12]
            )

        books = Book.objects.filter(id__in=book_ids, is_available=True)
        # Preserve recommendation order
        books_map = {b.id: b for b in books}
        ordered   = [books_map[bid] for bid in book_ids if bid in books_map]

        return Response(BookListSerializer(ordered, many=True,
                        context={"request": request}).data)


class InvalidateCacheView(APIView):
    """Called when user reads a new book — forces fresh recommendations."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from recommendations.models import RecommendationCache
        RecommendationCache.objects.filter(user=request.user).update(is_valid=False)
        return Response({"message": "Recommendation cache cleared."})
