"""
books/tests.py
Tests for book browsing, progress, saving, requests and ratings.
Run: python manage.py test books
"""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status
from users.models import User, UserProfile
from books.models import Genre, Book, BookPage, ReadingHistory, SavedBook, BookRequest


def make_user(username="bookuser", email="book@example.com",
              password="BookPass123!", is_admin=False):
    user = User.objects.create_user(
        username=username, email=email, password=password,
        is_admin_user=is_admin, profile_completed=True,
    )
    UserProfile.objects.create(user=user)
    return user


def make_book(title="Test Book", author="Test Author"):
    genre, _ = Genre.objects.get_or_create(name="Fiction", slug="fiction")
    return Book.objects.create(
        title=title, author=author, genre=genre,
        is_available=True, total_pages=10,
    )


class BookListTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.book   = make_book()

    def test_list_books_unauthenticated(self):
        """Public endpoint — no auth needed."""
        res = self.client.get("/api/books/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(res.data["count"], 1)

    def test_search_by_title(self):
        make_book(title="Python Programming")
        res = self.client.get("/api/books/?q=Python")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        titles = [b["title"] for b in res.data["results"]]
        self.assertIn("Python Programming", titles)

    def test_search_no_results(self):
        res = self.client.get("/api/books/?q=zzzznotabook")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["count"], 0)

    def test_filter_by_genre(self):
        res = self.client.get("/api/books/?genre=fiction")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(res.data["count"], 1)


class BookDetailTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.book   = make_book()

    def test_detail_available(self):
        res = self.client.get(f"/api/books/{self.book.id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["title"], "Test Book")

    def test_detail_unavailable(self):
        self.book.is_available = False
        self.book.save()
        res = self.client.get(f"/api/books/{self.book.id}/")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_detail_nonexistent(self):
        res = self.client.get("/api/books/999999/")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)


class ReadingProgressTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.user   = make_user()
        self.book   = make_book()
        res = self.client.post("/api/users/login/", {
            "email": "book@example.com", "password": "BookPass123!"
        }, format="json")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}"
        )

    def test_update_progress(self):
        res = self.client.post(
            f"/api/books/{self.book.id}/progress/",
            {"current_page": 5}, format="json"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        history = ReadingHistory.objects.get(user=self.user, book=self.book)
        self.assertEqual(history.current_page, 5)
        self.assertEqual(history.progress_percent, 50.0)

    def test_complete_book(self):
        self.client.post(
            f"/api/books/{self.book.id}/progress/",
            {"current_page": 10}, format="json"
        )
        history = ReadingHistory.objects.get(user=self.user, book=self.book)
        self.assertTrue(history.completed)

    def test_reading_history_list(self):
        self.client.post(
            f"/api/books/{self.book.id}/progress/",
            {"current_page": 3}, format="json"
        )
        res = self.client.get("/api/books/history/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)


class SavedBooksTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.user   = make_user()
        self.book   = make_book()
        res = self.client.post("/api/users/login/", {
            "email": "book@example.com", "password": "BookPass123!"
        }, format="json")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}"
        )

    def test_save_book(self):
        res = self.client.post(f"/api/books/{self.book.id}/save/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data["saved"])
        self.assertTrue(SavedBook.objects.filter(user=self.user, book=self.book).exists())

    def test_unsave_book(self):
        SavedBook.objects.create(user=self.user, book=self.book)
        res = self.client.post(f"/api/books/{self.book.id}/save/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(res.data["saved"])
        self.assertFalse(SavedBook.objects.filter(user=self.user, book=self.book).exists())

    def test_saved_list(self):
        SavedBook.objects.create(user=self.user, book=self.book)
        res = self.client.get("/api/books/saved/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data), 1)


class BookRequestTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.user   = make_user()
        res = self.client.post("/api/users/login/", {
            "email": "book@example.com", "password": "BookPass123!"
        }, format="json")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}"
        )

    def test_submit_request(self):
        res = self.client.post("/api/books/request/", {
            "book_title": "Clean Code",
            "author":     "Robert Martin",
            "notes":      "Great book for developers",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            BookRequest.objects.filter(user=self.user, book_title="Clean Code").exists()
        )

    def test_my_requests_list(self):
        BookRequest.objects.create(user=self.user, book_title="Some Book")
        res = self.client.get("/api/books/request/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(res.data), 1)


class BookRatingTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.user   = make_user()
        self.book   = make_book()
        res = self.client.post("/api/users/login/", {
            "email": "book@example.com", "password": "BookPass123!"
        }, format="json")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}"
        )

    def test_rate_book(self):
        res = self.client.post(
            f"/api/books/{self.book.id}/rate/",
            {"rating": 5}, format="json"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.book.refresh_from_db()
        self.assertEqual(self.book.average_rating, 5.0)

    def test_update_rating(self):
        self.client.post(
            f"/api/books/{self.book.id}/rate/",
            {"rating": 5}, format="json"
        )
        self.client.post(
            f"/api/books/{self.book.id}/rate/",
            {"rating": 3}, format="json"
        )
        self.book.refresh_from_db()
        self.assertEqual(self.book.average_rating, 3.0)
