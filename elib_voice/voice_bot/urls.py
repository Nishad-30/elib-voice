from django.urls import path
from .views import ProcessVoiceView, VoiceBotStatsView

urlpatterns = [
    path("process/", ProcessVoiceView.as_view(),  name="voice-process"),
    path("stats/",   VoiceBotStatsView.as_view(), name="voice-stats"),
]
