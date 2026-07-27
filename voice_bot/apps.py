from django.apps import AppConfig


class VoiceBotConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "voice_bot"
    verbose_name = "Voice Bot"

    def ready(self):
        """Preload Whisper model in background on server start (optional)."""
        pass
