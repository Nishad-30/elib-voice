"""chatbot/session_manager.py — all session lifecycle logic."""

from django.utils import timezone
from datetime import timedelta
from .models import ChatSession, ChatMessage


def get_or_create_active_session(user_id: int) -> ChatSession:
    session = ChatSession.objects.filter(user_id=user_id, is_active=True).first()
    if not session:
        session = ChatSession.objects.create(user_id=user_id, title="New Chat")
    return session


def create_new_session(user_id: int) -> ChatSession:
    ChatSession.objects.filter(user_id=user_id, is_active=True).update(is_active=False)
    return ChatSession.objects.create(user_id=user_id, title="New Chat")


def add_message(session: ChatSession, role: str, content: str,
                source_chunks: str = "") -> ChatMessage:
    return ChatMessage.objects.create(
        session=session, role=role,
        content=content, source_chunks=source_chunks
    )


def get_chat_history_for_llm(session: ChatSession, limit: int = 10) -> list:
    """Returns last N messages formatted for OpenRouter API."""
    messages = list(session.messages.order_by("-timestamp")[:limit])
    messages.reverse()
    return [{"role": m.role, "content": m.content} for m in messages]


def auto_generate_title(session: ChatSession, first_message: str):
    if session.title != "New Chat":
        return
    title = first_message.strip().rstrip("?.,!")[:60].capitalize()
    session.title = title or "New Chat"
    session.save(update_fields=["title"])


def detect_and_set_book_context(session: ChatSession, message: str):
    if session.book_context_id:
        return
    from books.models import Book
    msg_lower = message.lower()
    for book in Book.objects.values("id", "title").filter(is_available=True):
        if book["title"].lower() in msg_lower:
            session.book_context_id = book["id"]
            session.save(update_fields=["book_context_id"])
            break


def get_all_sessions_grouped(user_id: int) -> dict:
    now         = timezone.now()
    today       = now.replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday   = today - timedelta(days=1)
    week_ago    = today - timedelta(days=7)

    sessions = ChatSession.objects.filter(user_id=user_id).order_by("-updated_at")

    grouped = {"today": [], "yesterday": [], "previous_7_days": [], "older": []}
    for s in sessions:
        if s.updated_at >= today:
            grouped["today"].append(s)
        elif s.updated_at >= yesterday:
            grouped["yesterday"].append(s)
        elif s.updated_at >= week_ago:
            grouped["previous_7_days"].append(s)
        else:
            grouped["older"].append(s)
    return grouped
