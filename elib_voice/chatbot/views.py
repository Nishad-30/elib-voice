"""chatbot/views.py — all chatbot API endpoints."""

import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status

from .models import ChatSession, ChatMessage
from .serializers import ChatSessionSerializer, ChatSessionDetailSerializer, ChatMessageSerializer
from .session_manager import (
    get_or_create_active_session, create_new_session,
    add_message, get_chat_history_for_llm,
    auto_generate_title, detect_and_set_book_context,
    get_all_sessions_grouped
)
from .rag_pipeline import answer_question

logger = logging.getLogger("chatbot")


class AskChatbotView(APIView):
    """Main endpoint — user sends message, gets RAG answer."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user_message = request.data.get("message", "").strip()
        session_id   = request.data.get("session_id")
        book_id      = request.data.get("book_id")   # optional, overrides auto-detect

        if not user_message:
            return Response({"error": "Message cannot be empty."}, status=400)

        # ── Get session ───────────────────────────────────────
        if session_id:
            try:
                session = ChatSession.objects.get(id=session_id, user=request.user)
            except ChatSession.DoesNotExist:
                session = get_or_create_active_session(request.user.id)
        else:
            session = get_or_create_active_session(request.user.id)

        # ── Auto-title + book context ─────────────────────────
        is_first = not session.messages.exists()
        if is_first:
            auto_generate_title(session, user_message)

        if not book_id:
            detect_and_set_book_context(session, user_message)

        effective_book_id = book_id or (session.book_context_id)

        # ── Per-user rate limit: 100 messages per day ─────────
        from django.utils import timezone
        today_start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
        daily_count = ChatMessage.objects.filter(
            session__user=request.user, role="user",
            timestamp__gte=today_start
        ).count()
        if daily_count >= 100:
            return Response({
                "error":         "Daily limit reached (100 messages/day).",
                "limit_reached": True,
            }, status=429)

        # ── Save user message ─────────────────────────────────
        add_message(session, "user", user_message)

        # ── Get history for LLM (exclude the message just added) ─
        history = get_chat_history_for_llm(session, limit=10)
        llm_history = history[:-1]   # exclude the just-added user msg

        # ── RAG call ──────────────────────────────────────────
        try:
            ai_answer, source_ids = answer_question(
                query=user_message,
                book_id=effective_book_id,
                chat_history=llm_history
            )
        except Exception as e:
            logger.error(f"RAG pipeline error: {e}")
            ai_answer  = "I encountered an error. Please try again."
            source_ids = ""

        # ── Save assistant response ───────────────────────────
        add_message(session, "assistant", ai_answer, source_chunks=source_ids)

        return Response({
            "session_id":    session.id,
            "session_title": session.title,
            "response":      ai_answer,
            "book_context":  session.book_context.title if session.book_context else None,
        })


class NewChatView(APIView):
    """Creates a fresh chat session."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        session = create_new_session(request.user.id)
        return Response({
            "session_id": session.id,
            "title":      session.title,
            "message":    "New chat started."
        }, status=201)


class ChatHistoryListView(APIView):
    """Returns all sessions grouped by date for the sidebar."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        grouped = get_all_sessions_grouped(request.user.id)
        serialized = {}
        for key, sessions in grouped.items():
            serialized[key] = ChatSessionSerializer(sessions, many=True).data
        return Response(serialized)


class LoadSessionView(APIView):
    """Loads all messages in a specific session."""
    permission_classes = [IsAuthenticated]

    def get(self, request, session_id):
        try:
            session = ChatSession.objects.get(id=session_id, user=request.user)
        except ChatSession.DoesNotExist:
            return Response({"error": "Session not found."}, status=404)

        return Response(ChatSessionDetailSerializer(session).data)


class DeleteSessionView(APIView):
    permission_classes = [IsAuthenticated]

    def delete(self, request, session_id):
        try:
            session = ChatSession.objects.get(id=session_id, user=request.user)
            session.delete()
            return Response({"message": "Chat deleted."})
        except ChatSession.DoesNotExist:
            return Response({"error": "Session not found."}, status=404)


class RenameSessionView(APIView):
    """Rename a chat session title. PATCH /api/chatbot/session/<id>/rename/"""
    permission_classes = [IsAuthenticated]

    def patch(self, request, session_id):
        try:
            session = ChatSession.objects.get(id=session_id, user=request.user)
        except ChatSession.DoesNotExist:
            return Response({"error": "Session not found."}, status=404)

        new_title = request.data.get("title", "").strip()
        if not new_title:
            return Response({"error": "Title cannot be empty."}, status=400)
        if len(new_title) > 200:
            return Response({"error": "Title too long (max 200 chars)."}, status=400)

        session.title = new_title
        session.save(update_fields=["title"])
        return Response({"session_id": session.id, "title": session.title})


class ActiveSessionView(APIView):
    """Returns the current active session (or creates one)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        session = get_or_create_active_session(request.user.id)
        return Response({
            "session_id":    session.id,
            "title":         session.title,
            "book_context":  session.book_context.title if session.book_context else None,
            "message_count": session.message_count,
        })
