from django.urls import path
from .views import (
    AskChatbotView, NewChatView, ChatHistoryListView,
    LoadSessionView, DeleteSessionView, ActiveSessionView,
    RenameSessionView,
)

urlpatterns = [
    path("ask/",                             AskChatbotView.as_view(),     name="chatbot-ask"),
    path("new/",                             NewChatView.as_view(),        name="chatbot-new"),
    path("history/",                         ChatHistoryListView.as_view(),name="chatbot-history"),
    path("active/",                          ActiveSessionView.as_view(),  name="chatbot-active"),
    path("session/<int:session_id>/",        LoadSessionView.as_view(),    name="chatbot-session"),
    path("session/<int:session_id>/delete/", DeleteSessionView.as_view(),  name="chatbot-delete"),
    path("session/<int:session_id>/rename/", RenameSessionView.as_view(),  name="chatbot-rename"),
]
