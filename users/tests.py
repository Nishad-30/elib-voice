"""
users/tests.py
Tests for user auth, voiceprint enrollment, profile completion.
Run: python manage.py test users
"""

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework import status
from users.models import User, UserProfile


class UserSignupTests(TestCase):

    def setUp(self):
        self.client = APIClient()

    def test_signup_success(self):
        res = self.client.post("/api/users/signup/", {
            "username":  "testuser",
            "email":     "test@example.com",
            "password":  "Str0ngPass!",
            "password2": "Str0ngPass!",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIn("tokens", res.data)
        self.assertIn("access", res.data["tokens"])

    def test_signup_password_mismatch(self):
        res = self.client.post("/api/users/signup/", {
            "username":  "testuser",
            "email":     "test@example.com",
            "password":  "Str0ngPass!",
            "password2": "WrongPass!",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_signup_duplicate_email(self):
        User.objects.create_user(
            username="existing", email="dup@example.com", password="pass"
        )
        res = self.client.post("/api/users/signup/", {
            "username":  "newuser",
            "email":     "dup@example.com",
            "password":  "Str0ngPass!",
            "password2": "Str0ngPass!",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)


class UserLoginTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="loginuser",
            email="login@example.com",
            password="TestPass123!",
        )
        UserProfile.objects.create(user=self.user)

    def test_login_success(self):
        res = self.client.post("/api/users/login/", {
            "email":    "login@example.com",
            "password": "TestPass123!",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("tokens", res.data)
        self.assertIn("is_admin_user", res.data)

    def test_login_wrong_password(self):
        res = self.client.post("/api/users/login/", {
            "email":    "login@example.com",
            "password": "WrongPass!",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_login_nonexistent_email(self):
        res = self.client.post("/api/users/login/", {
            "email":    "nobody@example.com",
            "password": "SomePass123!",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_admin_login_returns_is_admin_true(self):
        admin = User.objects.create_user(
            username="adminlogin",
            email="admin@example.com",
            password="AdminPass123!",
            is_admin_user=True,
        )
        UserProfile.objects.create(user=admin)
        res = self.client.post("/api/users/login/", {
            "email":    "admin@example.com",
            "password": "AdminPass123!",
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertTrue(res.data["is_admin_user"])


class MeViewTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="meuser",
            email="me@example.com",
            password="MePass123!",
        )
        UserProfile.objects.create(user=self.user)

    def _auth(self):
        res = self.client.post("/api/users/login/", {
            "email": "me@example.com", "password": "MePass123!"
        }, format="json")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}"
        )

    def test_me_authenticated(self):
        self._auth()
        res = self.client.get("/api/users/me/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["username"], "meuser")

    def test_me_unauthenticated(self):
        res = self.client.get("/api/users/me/")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)


class CompleteProfileTests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="profileuser",
            email="profile@example.com",
            password="ProfPass123!",
        )
        UserProfile.objects.create(user=self.user)

    def _auth(self):
        res = self.client.post("/api/users/login/", {
            "email": "profile@example.com", "password": "ProfPass123!"
        }, format="json")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}"
        )

    def test_complete_profile(self):
        self._auth()
        res = self.client.post("/api/users/complete-profile/", {
            "age":              25,
            "gender":           "male",
            "preferred_genres": ["fiction", "mystery"],
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertTrue(self.user.profile_completed)
