from django.contrib import admin
from .models import VoiceBotLog


@admin.register(VoiceBotLog)
class VoiceBotLogAdmin(admin.ModelAdmin):
    list_display  = ["user", "page", "detected_intent", "intent_confidence",
                     "action_taken", "speaker_verified", "success", "processing_time_ms", "timestamp"]
    list_filter   = ["detected_intent", "action_taken", "speaker_verified", "success", "page"]
    search_fields = ["user__username", "transcript", "detected_intent"]
    ordering      = ["-timestamp"]
    readonly_fields = ["timestamp"]
