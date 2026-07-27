"""
admin_panel/tests.py
Tests for all admin API endpoints.
Run: python manage.py test admin_panel
"""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status
from users.models import User, UserProfile
from books.models import Genre, Book, BookRequest


def make_user(username="user", email="user@test.com",
              password="Pass123!", is_admin=False):
    user = User.objects.create_user(
        username=username, email=email, password=password,
        is_admin_user=is_admin, profile_completed=True,
    )
    UserProfile.objects.create(user=user)
    return user


def make_book(title="Test Book"):
    genre, _ = Genre.objects.get_or_create(name="Fiction", slug="fiction")
    return Book.objects.create(
        title=title, author="Author", genre=genre, is_available=True
    )


class AdminAuthTests(TestCase):

    def setUp(self):
        self.client     = APIClient()
        self.regular    = make_user("regular", "regular@test.com", "Pass123!")
        self.admin_user = make_user("admin",   "admin@test.com",   "Pass123!", is_admin=True)

    def _auth(self, email, password):
        res = self.client.post("/api/users/login/",
            {"email": email, "password": password}, format="json")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}"
        )

    def test_regular_user_blocked_from_stats(self):
        self._auth("regular@test.com", "Pass123!")
        res = self.client.get("/api/admin/stats/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_access_stats(self):
        self._auth("admin@test.com", "Pass123!")
        res = self.client.get("/api/admin/stats/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("total_users", res.data)
        self.assertIn("total_books", res.data)
        self.assertIn("daily_logins", res.data)

    def test_unauthenticated_blocked(self):
        res = self.client.get("/api/admin/stats/")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)


class AdminBookTests(TestCase):

    def setUp(self):
        self.client     = APIClient()
        self.admin_user = make_user("admin2", "admin2@test.com", "Pass123!", is_admin=True)
        res = self.client.post("/api/users/login/",
            {"email": "admin2@test.com", "password": "Pass123!"}, format="json")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}"
        )

    def test_admin_book_list(self):
        make_book("Visible Book")
        res = self.client.get("/api/admin/books/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(res.data), 1)

    def test_admin_book_list_includes_hidden(self):
        b = make_book("Hidden Book")
        b.is_available = False
        b.save()
        res = self.client.get("/api/admin/books/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        titles = [book["title"] for book in res.data]
        self.assertIn("Hidden Book", titles)

    def test_admin_toggle_book(self):
        book = make_book("Toggle Me")
        self.assertTrue(book.is_available)
        res = self.client.post(f"/api/admin/books/{book.id}/toggle/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        book.refresh_from_db()
        self.assertFalse(book.is_available)

    def test_admin_delete_book(self):
        book = make_book("Delete Me")
        book_id = book.id
        res = self.client.delete(f"/api/admin/books/{book_id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(Book.objects.filter(id=book_id).exists())

    def test_admin_edit_book(self):
        book = make_book("Original Title")
        res = self.client.patch(
            f"/api/admin/books/{book.id}/",
            {"title": "Updated Title"},
            format="json"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        book.refresh_from_db()
        self.assertEqual(book.title, "Updated Title")


class AdminRequestTests(TestCase):

    def setUp(self):
        self.client     = APIClient()
        self.regular    = make_user("requser", "req@test.com", "Pass123!")
        self.admin_user = make_user("reqadmin","reqadmin@test.com","Pass123!", is_admin=True)
        BookRequest.objects.create(user=self.regular, book_title="Some Book")

    def _auth_admin(self):
        res = self.client.post("/api/users/login/",
            {"email": "reqadmin@test.com", "password": "Pass123!"}, format="json")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}"
        )

    def test_list_requests(self):
        self._auth_admin()
        res = self.client.get("/api/admin/requests/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(res.data), 1)

    def test_filter_pending_requests(self):
        self._auth_admin()
        res = self.client.get("/api/admin/requests/?status=pending")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        for r in res.data:
            self.assertEqual(r["status"], "pending")

    def test_approve_request(self):
        self._auth_admin()
        req = BookRequest.objects.first()
        res = self.client.patch(
            f"/api/admin/requests/{req.id}/",
            {"status": "approved"},
            format="json"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, "approved")

    def test_reject_request_with_note(self):
        self._auth_admin()
        req = BookRequest.objects.first()
        res = self.client.patch(
            f"/api/admin/requests/{req.id}/",
            {"status": "rejected", "admin_note": "Not available."},
            format="json"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        req.refresh_from_db()
        self.assertEqual(req.status, "rejected")
        self.assertEqual(req.admin_note, "Not available.")


class AdminUserTests(TestCase):

    def setUp(self):
        self.client     = APIClient()
        self.admin_user = make_user("useradmin","useradmin@test.com","Pass123!", is_admin=True)
        make_user("normaluser", "normal@test.com", "Pass123!")
        res = self.client.post("/api/users/login/",
            {"email": "useradmin@test.com", "password": "Pass123!"}, format="json")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}"
        )

    def test_list_users(self):
        res = self.client.get("/api/admin/users/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        # Should return non-admin users only
        for user in res.data:
            self.assertFalse(user["is_admin_user"])

    def test_deactivate_user(self):
        from users.models import User as UserModel
        target = UserModel.objects.get(email="normal@test.com")
        res = self.client.patch(
            f"/api/admin/users/{target.id}/",
            {"is_active": False},
            format="json"
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        target.refresh_from_db()
        self.assertFalse(target.is_active)
