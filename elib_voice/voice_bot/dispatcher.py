"""
voice_bot/dispatcher.py
Intent classification + entity extraction + action dispatch.
No LLM used here — all local (scikit-learn + spaCy).
"""

import logging
from django.db.models import Q

logger = logging.getLogger("voice_bot")


# ── Intent Classifier ─────────────────────────────────────────
_classifier = None

def get_classifier():
    global _classifier
    if _classifier is None:
        from ai_models.intent_classifier import IntentClassifier
        _classifier = IntentClassifier()
    return _classifier


# ── Entity Extractor ──────────────────────────────────────────
def extract_entities(text: str, intent: str) -> dict:
    import re
    entities  = {}
    text_lower = text.lower()

    # Book title — quoted
    quoted = re.findall(r'["\'](.+?)["\']', text)
    if quoted:
        entities["book_title"] = quoted[0]

    # Page number
    page_match = re.search(r'page\s+(\d+)', text_lower)
    if page_match:
        entities["page_number"] = int(page_match.group(1))

    # Chapter
    ch_match = re.search(r'chapter\s+(\d+|\w+)', text_lower)
    if ch_match:
        entities["chapter"] = ch_match.group(1)

    # Search query — strip filler words
    if intent == "search_books":
        stop = ["find", "search for", "look for", "books about", "books on",
                "find me", "do you have", "any books about", "search"]
        q = text_lower
        for s in stop:
            q = q.replace(s, "").strip()
        entities["search_query"] = q or text

    # Chatbot query
    if intent == "ask_chatbot":
        stop = ["ask the chatbot", "ask chatbot", "tell me", "what is", "who is"]
        q = text_lower
        for s in stop:
            q = q.replace(s, "").strip()
        entities["chatbot_query"] = q or text

    # Book title extraction for commands like:
    # "start reading atomic habits book", "open the atomic habits book"
    if intent in {"playback_play", "open_book"} and "book_title" not in entities:
        match = re.search(
            r"(?:start|continue|resume|open|read)\s+(?:reading\s+)?(?:the\s+)?(.+?)(?:\s+book)?[.?!]*$",
            text_lower
        )
        if match:
            title = match.group(1).strip(" '\"")
            # Ignore bare command words that are not usable titles
            if title and title not in {"book", "this", "this book", "a book"}:
                entities["book_title"] = title

    return entities


# ── Main Dispatcher ───────────────────────────────────────────
def dispatch(transcript: str, current_page: str,
             page_context: dict, user_id: int) -> dict:

    clf    = get_classifier()
    result = clf.predict(transcript)
    intent = result["intent"]
    conf   = result["confidence"]

    if conf < 0.45:
        return {
            "action":     "speak_only",
            "intent":     "unknown",
            "confidence": conf,
            "speak_text": "I didn't quite catch that. Could you repeat?",
        }

    entities = extract_entities(transcript, intent)

    handlers = {
        "navigate_dashboard":      _nav_dashboard,
        "navigate_search":         _nav_search,
        "navigate_chatbot":        _nav_chatbot,
        "navigate_recommendations":_nav_recs,
        "navigate_book_request":   _nav_request,
        "search_books":            _search_books,
        "playback_play":           _pb_play,
        "playback_pause":          _pb_pause,
        "playback_next":           _pb_next,
        "playback_prev":           _pb_prev,
        "open_book":               _open_book,
        "book_details":            _book_details,
        "save_book":               _save_book,
        "ask_chatbot":             _ask_chatbot,
        "logout":                  _logout,
    }

    handler = handlers.get(intent)
    base    = {"intent": intent, "confidence": conf, "entities": entities}

    if handler:
        res = handler(entities, current_page, page_context, user_id)
        res.update(base)
        return res

    return {**base, "action": "speak_only",
            "speak_text": "I'm not sure how to help with that."}


# ── Handlers ──────────────────────────────────────────────────

def _nav_dashboard(e, page, ctx, uid):
    return {"action": "navigate", "target_url": "/dashboard/",
            "speak_text": "Taking you to your dashboard."}

def _nav_search(e, page, ctx, uid):
    return {"action": "navigate", "target_url": "/search/",
            "speak_text": "Opening the search page."}

def _nav_chatbot(e, page, ctx, uid):
    return {"action": "navigate", "target_url": "/chatbot/",
            "speak_text": "Opening the AI book assistant."}

def _nav_recs(e, page, ctx, uid):
    return {"action": "navigate", "target_url": "/recommendations/",
            "speak_text": "Opening your book recommendations."}

def _nav_request(e, page, ctx, uid):
    return {"action": "navigate", "target_url": "/request/",
            "speak_text": "Opening the book request page."}

def _search_books(e, page, ctx, uid):
    query = e.get("search_query", "").strip()
    if not query:
        return {"action": "speak_only", "speak_text": "What would you like to search for?"}

    from books.models import Book
    results = Book.objects.filter(
        Q(title__icontains=query) | Q(author__icontains=query) |
        Q(genre__name__icontains=query)
    ).filter(is_available=True)[:5]

    if results.exists():
        first = results.first()
        speak = (f"I found {results.count()} books for {query}. "
                 f"The top result is {first.title} by {first.author}.")
    else:
        speak = f"No books found for {query}. You can request it from the admin."

    return {"action": "search_books", "params": {"query": query}, "speak_text": speak}

def _pb_play(e, page, ctx, uid):
    if page != "abp":
        return {"action": "speak_only", "speak_text": "Please open a book first."}
    return {"action": "control_playback", "params": {"command": "play"},
            "speak_text": "Resuming the audiobook."}

def _pb_pause(e, page, ctx, uid):
    return {"action": "control_playback", "params": {"command": "pause"},
            "speak_text": "Pausing."}

def _pb_next(e, page, ctx, uid):
    return {"action": "control_playback", "params": {"command": "next"},
            "speak_text": "Going to the next page."}

def _pb_prev(e, page, ctx, uid):
    return {"action": "control_playback", "params": {"command": "previous"},
            "speak_text": "Going back a page."}

def _open_book(e, page, ctx, uid):
    book_id = ctx.get("book_id") or ctx.get("selected_book_id")
    if book_id:
        return {"action": "navigate", "target_url": f"/book/{book_id}/read/",
                "speak_text": "Opening the book for you."}
    return {"action": "speak_only", "speak_text": "Which book would you like to open?"}

def _book_details(e, page, ctx, uid):
    book_id = ctx.get("book_id")
    if not book_id:
        return {"action": "speak_only", "speak_text": "No book is currently selected."}
    try:
        from books.models import Book
        book  = Book.objects.get(id=book_id)
        speak = (f"{book.title} by {book.author}. "
                 f"Genre: {book.genre.name if book.genre else 'Unknown'}. "
                 f"Rating: {book.average_rating} out of 5. "
                 f"{book.description[:120]}.")
        return {"action": "speak_only", "speak_text": speak}
    except Exception:
        return {"action": "speak_only", "speak_text": "Couldn't find book details."}

def _save_book(e, page, ctx, uid):
    book_id = ctx.get("book_id")
    if book_id:
        return {"action": "save_book", "params": {"book_id": book_id},
                "speak_text": "Book saved to your library."}
    return {"action": "speak_only", "speak_text": "No book selected to save."}

def _ask_chatbot(e, page, ctx, uid):
    query = e.get("chatbot_query", "").strip()

    # On audiobook page → answer inline
    if page == "abp" and ctx.get("book_id"):
        try:
            from chatbot.rag_pipeline import answer_question
            answer, _ = answer_question(query, book_id=ctx["book_id"])
            return {"action": "speak_only", "speak_text": answer}
        except Exception as ex:
            logger.error(f"Inline chatbot failed: {ex}")

    # Otherwise redirect to chatbot page
    return {"action": "fill_chatbot", "params": {"query": query},
            "speak_text": "Let me take you to the book assistant for that."}

def _logout(e, page, ctx, uid):
    return {"action": "navigate", "target_url": "/logout/",
            "speak_text": "Logging you out. Goodbye!"}
