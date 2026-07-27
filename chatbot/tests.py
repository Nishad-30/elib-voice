"""
chatbot/tests.py
Tests for chat session lifecycle, history grouping, and session management.
Run: python manage.py test chatbot
"""

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status
from users.models import User, UserProfile
from chatbot.models import ChatSession, ChatMessage
from chatbot.session_manager import (
    get_or_create_active_session,
    create_new_session,
    add_message,
    get_chat_history_for_llm,
    auto_generate_title,
    detect_and_set_book_context,
    get_all_sessions_grouped,
)


def make_user(username="chatuser", email="chat@example.com", password="ChatPass123!"):
    user = User.objects.create_user(
        username=username, email=email,
        password=password, profile_completed=True,
    )
    UserProfile.objects.create(user=user)
    return user


class SessionManagerTests(TestCase):

    def setUp(self):
        self.user = make_user()

    def test_creates_session_on_first_call(self):
        session = get_or_create_active_session(self.user.id)
        self.assertIsNotNone(session)
        self.assertEqual(session.user, self.user)
        self.assertTrue(session.is_active)
        self.assertEqual(session.title, "New Chat")

    def test_returns_same_active_session(self):
        s1 = get_or_create_active_session(self.user.id)
        s2 = get_or_create_active_session(self.user.id)
        self.assertEqual(s1.id, s2.id)

    def test_new_chat_closes_old_session(self):
        old = get_or_create_active_session(self.user.id)
        new = create_new_session(self.user.id)
        old.refresh_from_db()
        self.assertFalse(old.is_active)
        self.assertTrue(new.is_active)
        self.assertNotEqual(old.id, new.id)

    def test_add_message(self):
        session = get_or_create_active_session(self.user.id)
        msg = add_message(session, "user", "Hello!")
        self.assertEqual(msg.role, "user")
        self.assertEqual(msg.content, "Hello!")

    def test_chat_history_for_llm_format(self):
        session = get_or_create_active_session(self.user.id)
        add_message(session, "user",      "What is Python?")
        add_message(session, "assistant", "Python is a programming language.")
        history = get_chat_history_for_llm(session, limit=10)
        self.assertEqual(len(history), 2)
        roles = [h["role"] for h in history]
        self.assertIn("user", roles)
        self.assertIn("assistant", roles)
        self.assertIn("content", history[0])

    def test_chat_history_limit(self):
        session = get_or_create_active_session(self.user.id)
        for i in range(20):
            add_message(session, "user", f"Message {i}")
        history = get_chat_history_for_llm(session, limit=10)
        self.assertEqual(len(history), 10)

    def test_auto_generate_title(self):
        session = get_or_create_active_session(self.user.id)
        auto_generate_title(session, "who is the main character in 1984?")
        session.refresh_from_db()
        self.assertNotEqual(session.title, "New Chat")
        self.assertIn("Who", session.title)

    def test_auto_title_not_overwritten(self):
        session = get_or_create_active_session(self.user.id)
        auto_generate_title(session, "First message")
        session.refresh_from_db()
        first_title = session.title
        auto_generate_title(session, "Second message")
        session.refresh_from_db()
        self.assertEqual(session.title, first_title)

    def test_message_count_property(self):
        session = get_or_create_active_session(self.user.id)
        self.assertEqual(session.message_count, 0)
        add_message(session, "user", "Hello")
        self.assertEqual(session.message_count, 1)

    def test_last_message_property(self):
        session = get_or_create_active_session(self.user.id)
        add_message(session, "user",      "First")
        add_message(session, "assistant", "Second")
        self.assertIn(session.last_message.content, ["First", "Second"])

    def test_sessions_grouped(self):
        get_or_create_active_session(self.user.id)
        grouped = get_all_sessions_grouped(self.user.id)
        self.assertIn("today", grouped)
        self.assertIn("yesterday", grouped)
        self.assertIn("previous_7_days", grouped)
        self.assertIn("older", grouped)
        total = sum(len(v) for v in grouped.values())
        self.assertEqual(total, 1)


class ChatAPITests(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.user   = make_user()
        res = self.client.post("/api/users/login/", {
            "email": "chat@example.com", "password": "ChatPass123!"
        }, format="json")
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {res.data['tokens']['access']}"
        )

    def test_new_chat_endpoint(self):
        res = self.client.post("/api/chatbot/new/")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIn("session_id", res.data)

    def test_active_session_endpoint(self):
        res = self.client.get("/api/chatbot/active/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("session_id", res.data)

    def test_history_endpoint(self):
        res = self.client.get("/api/chatbot/history/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("today", res.data)

    def test_load_session_endpoint(self):
        session = get_or_create_active_session(self.user.id)
        add_message(session, "user", "Test message")
        res = self.client.get(f"/api/chatbot/session/{session.id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res.data["messages"]), 1)

    def test_delete_session_endpoint(self):
        session = get_or_create_active_session(self.user.id)
        res = self.client.delete(f"/api/chatbot/session/{session.id}/delete/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(ChatSession.objects.filter(id=session.id).exists())

    def test_unauthenticated_blocked(self):
        self.client.credentials()
        res = self.client.get("/api/chatbot/history/")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
