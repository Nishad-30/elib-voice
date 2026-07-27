"""
voice_bot/planner.py

Multi-Step Planning Layer.

Converts a single user intent into a sequence of atomic actions
when the request cannot be satisfied in one step.

Example:
  "Play Harry Potter" from the dashboard
  → [search_books("Harry Potter"), open_book($result[0].id), play()]

Single-step commands return an empty list — the existing dispatcher
handles them as before.
"""

import logging
from dataclasses import dataclass, field

logger = logging.getLogger("voice_bot")


@dataclass
class PlanStep:
    action:      str
    params:      dict = field(default_factory=dict)
    depends_on:  str | None = None    # key from previous step's result
    speak_after: str | None = None    # TTS text after this step


def build_plan(intent: str, entities: dict,
               current_page: str, page_context: dict) -> list:
    """
    Returns a list of PlanStep for multi-step commands.
    Returns [] for single-step commands (handled by dispatcher).
    """

    book_title   = entities.get("book_title", "").strip()
    search_query = entities.get("search_query", "").strip()

    # ── "Play <book title>" from anywhere except audiobook page ──
    if intent == "playback_play" and book_title:
        if current_page != "abp":
            logger.info(f"Planner: multi-step PLAY for '{book_title}'")
            return [
                PlanStep(
                    action      = "search_books",
                    params      = {"query": book_title},
                    speak_after = None,
                ),
                PlanStep(
                    action      = "open_book",
                    params      = {"book_id": "$search_books.books[0].id"},
                    depends_on  = "search_books",
                    speak_after = None,
                ),
                PlanStep(
                    action      = "control_playback",
                    params      = {"command": "play"},
                    depends_on  = "open_book",
                    speak_after = f"Playing {book_title} now.",
                ),
            ]

    # ── "Open <book title>" or "Book Details" from anywhere ──
    if intent in ("open_book", "book_details") and book_title:
        logger.info(f"Planner: multi-step OPEN for '{book_title}'")
        return [
            PlanStep(
                action      = "search_books",
                params      = {"query": book_title},
                speak_after = None,
            ),
            PlanStep(
                action      = "open_book",
                params      = {"book_id": "$search_books.books[0].id"},
                depends_on  = "search_books",
                speak_after = f"Opening {book_title}.",
            ),
        ]

    # ── "Find books about X" when NOT on search page ─────────────
    if intent == "search_books" and search_query and current_page != "usp":
        logger.info(f"Planner: multi-step SEARCH for '{search_query}'")
        return [
            PlanStep(
                action      = "navigate",
                params      = {"target_url": "/search/"},
                speak_after = None,
            ),
            PlanStep(
                action      = "search_books",
                params      = {"query": search_query},
                depends_on  = "navigate",
                speak_after = f"Showing results for {search_query}.",
            ),
        ]

    # ── "Open <book title> and ask the chatbot about it" ─────────
    if intent == "navigate_chatbot" and book_title:
        logger.info(f"Planner: multi-step CHATBOT for book '{book_title}'")
        return [
            PlanStep(
                action      = "search_books",
                params      = {"query": book_title},
                speak_after = None,
            ),
            PlanStep(
                action      = "fill_chatbot",
                params      = {
                    "query":   f"Tell me about {book_title}",
                    "book_id": "$search_books.books[0].id",
                },
                depends_on  = "search_books",
                speak_after = f"Opening the chatbot to discuss {book_title}.",
            ),
        ]

    # Single-step — return empty, dispatcher handles it
    return []


def execute_plan(plan: list, page_context: dict, user_id: int) -> dict:
    """
    Executes a multi-step plan sequentially.
    Each step can reference the output of a previous step via "$step.path".
    Returns the final action dict for the frontend.
    """
    results  = {}
    speak    = None

    for step in plan:
        params = _resolve_params(step.params, results)

        if step.action == "search_books":
            books = _do_search(params.get("query", ""))
            results["search_books"] = {"books": books}
            logger.debug(f"Planner executed search: found {len(books)} books")

        elif step.action == "navigate":
            results["navigate"] = {"target_url": params.get("target_url", "/")}

        elif step.action == "open_book":
            book_id = params.get("book_id")
            results["open_book"] = {"book_id": book_id}

        elif step.action == "control_playback":
            results["control_playback"] = {"command": params.get("command", "play")}

        elif step.action == "fill_chatbot":
            results["fill_chatbot"] = {
                "query":   params.get("query", ""),
                "book_id": params.get("book_id"),
            }

        if step.speak_after:
            speak = step.speak_after

    return _build_response(plan, results, speak)


def _resolve_params(params: dict, results: dict) -> dict:
    """Resolves $step.path references from previous step results."""
    resolved = {}
    for k, v in params.items():
        if isinstance(v, str) and v.startswith("$"):
            resolved[k] = _resolve_path(v[1:], results)
        else:
            resolved[k] = v
    return resolved


def _resolve_path(path: str, results: dict):
    """
    Resolves a dotted path like "search_books.books[0].id"
    from the results dictionary.
    """
    try:
        parts = path.replace("[", ".").replace("]", "").split(".")
        obj   = results
        for part in parts:
            if part.isdigit():
                obj = obj[int(part)]
            else:
                obj = obj[part]
        return obj
    except (KeyError, IndexError, TypeError):
        logger.warning(f"Could not resolve path: {path}")
        return None


def _do_search(query: str) -> list:
    """Performs a DB search and returns list of book dicts."""
    from books.models import Book
    from django.db.models import Q

    if not query:
        return []

    books = Book.objects.filter(
        Q(title__icontains=query) |
        Q(author__icontains=query) |
        Q(genre__name__icontains=query),
        is_available=True
    ).select_related("genre")[:5]

    return [{"id": b.id, "title": b.title, "author": b.author} for b in books]


def _build_response(plan: list, results: dict, speak: str) -> dict:
    """Builds the final action dict from plan execution results."""

    # Find the last meaningful action
    last_action = plan[-1].action if plan else "speak_only"

    if last_action == "control_playback":
        book_id  = results.get("open_book", {}).get("book_id")
        if book_id:
            return {
                "action":     "navigate",
                "target_url": f"/book/{book_id}/read/?autoplay=1",
                "params":     {"command": "play"},
                "speak_text": speak or "Opening and playing the book.",
            }
        return {"action": "speak_only", "speak_text": "I couldn't find that book in the library."}

    if last_action == "open_book":
        book_id = results.get("open_book", {}).get("book_id")
        if book_id:
            return {
                "action":     "navigate",
                "target_url": f"/book/{book_id}/",
                "speak_text": speak or "Opening the book.",
            }
        return {"action": "speak_only", "speak_text": "I couldn't find that book in the library."}

    if last_action == "search_books":
        query = plan[-1].params.get("query", "")
        return {
            "action":     "search_books",
            "params":     {"query": query},
            "speak_text": speak or f"Showing results for {query}.",
        }

    if last_action == "fill_chatbot":
        data = results.get("fill_chatbot", {})
        return {
            "action":  "fill_chatbot",
            "params":  {"query": data.get("query", "")},
            "speak_text": speak or "Opening the chatbot.",
        }

    if last_action == "navigate":
        data = results.get("navigate", {})
        return {
            "action":     "navigate",
            "target_url": data.get("target_url", "/"),
            "speak_text": speak or "Navigating.",
        }

    return {"action": "speak_only", "speak_text": speak or "Done."}
