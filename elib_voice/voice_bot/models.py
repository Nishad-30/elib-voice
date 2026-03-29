"""
voice_bot/models.py

Tables:
  - VoiceBotLog → every voice command processed (for debugging + analytics)
"""

from django.db import models


# ─────────────────────────────────────────────────────────────
class VoiceBotLog(models.Model):
    """
    Logs every voice command attempt.
    Useful for:
      - Debugging intent misclassification
      - Analytics (most used commands, failure rates)
      - Improving training data for the intent classifier
    """

    user = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="voice_logs"
    )

    # Raw text from Whisper
    transcript = models.TextField(blank=True, default="")

    # Which page the user was on
    page = models.CharField(max_length=20, blank=True, default="")

    # Detected intent + confidence
    detected_intent = models.CharField(max_length=50, blank=True, default="")
    intent_confidence = models.FloatField(default=0.0)

    # Extracted entities as JSON string
    # e.g. '{"book_title": "1984", "author": "Orwell"}'
    extracted_entities = models.TextField(blank=True, default="{}")

    # What action was taken
    ACTION_CHOICES = [
        ("navigate",         "Navigation"),
        ("search_books",     "Book Search"),
        ("control_playback", "Playback Control"),
        ("ask_chatbot",      "Chatbot Query"),
        ("fill_chatbot",     "Chatbot Redirect"),
        ("open_book",        "Open Book"),
        ("save_book",        "Save Book"),
        ("speak_only",       "Speak Only"),
        ("logout",           "Logout"),
        ("failed",           "Failed"),
        ("unverified",       "Speaker Not Verified"),
    ]
    action_taken = models.CharField(
        max_length=20, choices=ACTION_CHOICES, blank=True, default=""
    )

    # Was speaker verified?
    speaker_verified  = models.BooleanField(null=True, blank=True)
    verification_score = models.FloatField(null=True, blank=True)

    # How long the full pipeline took (milliseconds)
    processing_time_ms = models.PositiveIntegerField(default=0)

    # Was this successful?
    success   = models.BooleanField(default=True)
    error_msg = models.TextField(blank=True, default="")

    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "voice_bot_logs"
        ordering = ["-timestamp"]
        indexes  = [
            models.Index(fields=["user", "timestamp"]),
            models.Index(fields=["detected_intent"]),
        ]

    def __str__(self):
        return (
            f"[{self.timestamp:%Y-%m-%d %H:%M}] "
            f"{self.user.username if self.user else 'unknown'} | "
            f"{self.detected_intent} on {self.page}"
        )
