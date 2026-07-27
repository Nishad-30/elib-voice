"""
recommendations/tests.py
Tests for the recommendation engine and cache.
Run: python manage.py test recommendations
"""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status
from users.models import User, UserProfile
from books.models import Genre, Book
from recommendations.models import (
    UserBookInteraction, RecommendationCache, BookEmbedding
)


def make_user(username="recuser", email="rec@test.com", password="RecPass123!"):
    user = User.objects.create_user(
        username=username, email=email,
        password=password, profile_completed=True,
    )
    UserProfile.objects.create(user=user, preferred_genres="fiction,mystery")
    return user


def make_book(title="Rec Book", genre_slug="fiction"):
    genre, _ = Genre.objects.get_or_create(name=genre_slug.title(), slug=genre_slug)
    return Book.objects.create(
        title=title, author="Author", genre=genre, is_available=True
    )


class UserBookInteractionTests(TestCase):

    def setUp(self):
        self.user = make_user()
        self.book = make_book()

    def test_create_interaction(self):
        interaction = UserBookInteraction.objects.create(
            user=self.user, book=self.book,
            interaction_type="viewed", implicit_score=1.0,
        )
        self.assertEqual(interaction.user, self.user)
        self.assertEqual(interaction.book, self.book)

    def test_multiple_interactions_same_book(self):
        UserBookInteraction.objects.create(
            user=self.user, book=self.book,
            interaction_type="viewed", implicit_score=1.0,
        )
        UserBookInteraction.objects.create(
            user=self.user, book=self.book,
            interaction_type="completed", implicit_score=5.0,
        )
        count = UserBookInteraction.objects.filter(
            user=self.user, book=self.book
        ).count()
        self.assertEqual(count, 2)


class RecommendationCacheTests(TestCase):

    def setUp(self):
        self.user = make_user()

    def test_cache_get_set_book_ids(self):
        cache = RecommendationCache.objects.create(
            user=self.user, algorithm_used="popularity"
        )
        cache.set_book_ids([1, 2, 3, 4, 5])
        cache.save()
        cache.refresh_from_db()
        self.assertEqual(cache.get_book_ids(), [1, 2, 3, 4, 5])

    def test_cache_invalidation(self):
        cache = RecommendationCache.objects.create(
            user=self.user, is_valid=True, algorithm_used="popularity"
        )
        self.assertTrue(cache.is_valid)
        RecommendationCache.objects.filter(user=self.user).update(is_valid=False)
        cache.refresh_from_db()
        self.assertFalse(cache.is_valid)


class PopularityFallbackTests(TestCase):
    """Tests that the popularity fallback works without ML libs."""

    def setUp(self):
        self.user = make_user()
        for i in range(5):
            make_book(f"Book {i}")

    def test_popularity_fallback(self):
        from ai_models.recommendation_engine import _popularity_fallback
        ids = _popularity_fallback(self.user.id, n=5)
        self.assertIsInstance(ids, list)
        self.assertLessEqual(len(ids), 5)
        # All returned IDs should be real books
        from books.models import Book
        for book_id in ids:
            self.assertTrue(Book.objects.filter(id=book_id).exists())


class RecommendationAPITests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.user   = make_user()
        for i in range(3):
            make_book(f"API Book {i}")
        res = self.client.post("/api/users/login/", {
            "email": "rec@test.com", "password": "RecPass123!"
        }, format="json")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}"
        )

    def test_get_recommendations_returns_list(self):
        res = self.client.get("/api/recommendations/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIsInstance(res.data, list)

    def test_recommendations_only_available_books(self):
        hidden = make_book("Hidden Book")
        hidden.is_available = False
        hidden.save()
        res = self.client.get("/api/recommendations/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        titles = [b["title"] for b in res.data]
        self.assertNotIn("Hidden Book", titles)

    def test_invalidate_cache(self):
        res = self.client.post("/api/recommendations/invalidate/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_unauthenticated_blocked(self):
        self.client.credentials()
        res = self.client.get("/api/recommendations/")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
