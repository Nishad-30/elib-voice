"""
voice_bot/tests.py
Tests for intent classification, smart routing, and voice bot pipeline.
Run: python manage.py test voice_bot
"""

from django.test import TestCase


class IntentClassifierTests(TestCase):
    """Tests for the TF-IDF intent classifier."""

    def setUp(self):
        from ai_models.intent_classifier import intent_classifier
        self.clf = intent_classifier

    def test_navigate_dashboard_intent(self):
        result = self.clf.predict("go to dashboard")
        self.assertEqual(result["intent"], "navigate_dashboard")
        self.assertGreater(result["confidence"], 0.5)

    def test_navigate_search_intent(self):
        result = self.clf.predict("go to search")
        self.assertEqual(result["intent"], "navigate_search")

    def test_search_books_intent(self):
        result = self.clf.predict("find books about machine learning")
        self.assertEqual(result["intent"], "search_books")

    def test_playback_pause_intent(self):
        result = self.clf.predict("pause")
        self.assertEqual(result["intent"], "playback_pause")

    def test_playback_next_intent(self):
        result = self.clf.predict("next page")
        self.assertEqual(result["intent"], "playback_next")

    def test_ask_chatbot_intent(self):
        result = self.clf.predict("who is the main character")
        self.assertEqual(result["intent"], "ask_chatbot")

    def test_logout_intent(self):
        result = self.clf.predict("log out")
        self.assertEqual(result["intent"], "logout")

    def test_returns_confidence_float(self):
        result = self.clf.predict("open dashboard")
        self.assertIsInstance(result["confidence"], float)
        self.assertGreaterEqual(result["confidence"], 0.0)
        self.assertLessEqual(result["confidence"], 1.0)


class SmartRouterTests(TestCase):
    """Tests for the voice bot smart router."""

    def setUp(self):
        from voice_bot.router import route
        self.route = route

    def _intent(self, intent, confidence=0.8):
        return {"intent": intent, "confidence": confidence}

    # ── Should route to COMMAND ───────────────────────────────
    def test_navigate_routes_to_command(self):
        result = self.route("go to dashboard",
                            self._intent("navigate_dashboard"), "udp")
        self.assertEqual(result, "command")

    def test_search_routes_to_command(self):
        result = self.route("find books about science",
                            self._intent("search_books"), "usp")
        self.assertEqual(result, "command")

    def test_playback_routes_to_command(self):
        result = self.route("pause",
                            self._intent("playback_pause"), "abp")
        self.assertEqual(result, "command")

    def test_logout_routes_to_command(self):
        result = self.route("log out",
                            self._intent("logout"), "udp")
        self.assertEqual(result, "command")

    def test_short_utterance_routes_to_command(self):
        result = self.route("play", self._intent("playback_play"), "abp")
        self.assertEqual(result, "command")

    def test_keyword_command_pattern(self):
        result = self.route("go to search", self._intent("unknown", 0.2), "udp")
        self.assertEqual(result, "command")

    def test_reading_command_on_chatbot_page_routes_to_command(self):
        result = self.route(
            "start reading the atomic habits book",
            self._intent("unknown", 0.2),
            "aca"
        )
        self.assertEqual(result, "command")

    # ── Should route to CHATBOT ───────────────────────────────
    def test_who_is_question_routes_to_chatbot(self):
        result = self.route("who is Harry Potter",
                            self._intent("ask_chatbot"), "udp")
        self.assertEqual(result, "chatbot")

    def test_what_is_question_routes_to_chatbot(self):
        result = self.route("what is the theme of this book",
                            self._intent("ask_chatbot"), "abp")
        self.assertEqual(result, "chatbot")

    def test_chatbot_page_context_routes_to_chatbot(self):
        # On the chatbot page, anything not clearly a command → chatbot
        result = self.route("tell me about the author",
                            self._intent("unknown", 0.3), "aca")
        self.assertEqual(result, "chatbot")

    def test_audiobook_question_routes_to_chatbot(self):
        result = self.route("what happens in chapter 3",
                            self._intent("ask_chatbot"), "abp")
        self.assertEqual(result, "chatbot")

    def test_chatbot_keyword_pattern(self):
        result = self.route("explain the plot of this book",
                            self._intent("unknown", 0.2), "udp")
        self.assertEqual(result, "chatbot")

    # ── Low confidence fallback ───────────────────────────────
    def test_low_confidence_falls_back_to_command(self):
        # Low confidence, no keyword matches, not on chatbot page → command
        result = self.route("uh hey um",
                            self._intent("unknown", 0.1), "udp")
        self.assertEqual(result, "command")


class DispatcherTests(TestCase):
    """Tests for the voice bot action dispatcher."""

    def setUp(self):
        from voice_bot.dispatcher import dispatch
        self.dispatch = dispatch
        from voice_bot.dispatcher import extract_entities
        self.extract_entities = extract_entities

    def test_dispatch_navigate_dashboard(self):
        result = self.dispatch(
            "go to dashboard", "udp", {}, user_id=1
        )
        self.assertEqual(result["action"], "navigate")
        self.assertIn("/dashboard/", result["target_url"])

    def test_dispatch_navigate_chatbot(self):
        result = self.dispatch(
            "go to chatbot", "udp", {}, user_id=1
        )
        self.assertEqual(result["action"], "navigate")
        self.assertIn("/chatbot/", result["target_url"])

    def test_dispatch_playback_pause(self):
        result = self.dispatch("pause", "abp", {}, user_id=1)
        self.assertEqual(result["action"], "control_playback")
        self.assertEqual(result["params"]["command"], "pause")

    def test_dispatch_playback_on_wrong_page(self):
        # Trying to play when not on audiobook page
        result = self.dispatch("play", "udp", {}, user_id=1)
        self.assertEqual(result["action"], "speak_only")

    def test_dispatch_search_books(self):
        result = self.dispatch(
            "find books about python", "usp", {}, user_id=1
        )
        self.assertEqual(result["action"], "search_books")
        self.assertIn("python", result["params"]["query"])

    def test_dispatch_logout(self):
        result = self.dispatch("log out", "udp", {}, user_id=1)
        self.assertEqual(result["action"], "navigate")
        self.assertIn("/logout/", result["target_url"])

    def test_dispatch_low_confidence_speaks_only(self):
        result = self.dispatch(
            "xyzzy gibberish zzz", "udp", {}, user_id=1
        )
        # Low confidence → speak_only with "didn't catch" message
        self.assertEqual(result["action"], "speak_only")
        self.assertIn("speak_text", result)

    def test_extracts_book_title_from_reading_command(self):
        entities = self.extract_entities(
            "start reading the atomic habits book",
            "playback_play"
        )
        self.assertEqual(entities.get("book_title"), "atomic habits")


class VoiceBotLogModelTests(TestCase):
    """Tests for the VoiceBotLog model."""

    def setUp(self):
        from users.models import User, UserProfile
        self.user = User.objects.create_user(
            username="loguser", email="log@test.com",
            password="LogPass123!", profile_completed=True,
        )
        UserProfile.objects.create(user=self.user)

    def test_log_creation(self):
        from voice_bot.models import VoiceBotLog
        log = VoiceBotLog.objects.create(
            user           = self.user,
            page           = "udp",
            transcript     = "go to dashboard",
            detected_intent = "navigate_dashboard",
            intent_confidence = 0.92,
            action_taken   = "navigate",
            success        = True,
            processing_time_ms = 450,
        )
        self.assertEqual(log.detected_intent, "navigate_dashboard")
        self.assertTrue(log.success)
        self.assertEqual(VoiceBotLog.objects.filter(user=self.user).count(), 1)
