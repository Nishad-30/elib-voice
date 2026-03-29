"""
voice_bot/router.py

Smart Router — decides whether a transcript is:
  A) A SITE COMMAND  → handled by the dispatcher (navigate, search, play, etc.)
  B) A CHATBOT QUERY → sent to the RAG chatbot

How it works:
  1. Run the intent classifier first
  2. If the top intent is "ask_chatbot" AND confidence is high → chatbot
  3. If the top intent is anything else (navigate, search, playback…) → command
  4. If confidence is LOW for everything → use keyword + heuristics to decide
  5. If on the chatbot page and not clearly a command → treat as chatbot

The goal: users should be able to just speak naturally.
  "Go to dashboard"           → COMMAND   (navigate_dashboard)
  "Who is Harry Potter?"      → CHATBOT
  "Find books about science"  → COMMAND   (search_books)
  "What happens in chapter 3?"→ CHATBOT
  "Pause"                     → COMMAND   (playback_pause)
  "Summarise this book"       → CHATBOT   (if on audiobook page)
"""

import re
import logging

logger = logging.getLogger("voice_bot")

# ── Hard command keywords (always → command dispatcher) ──────
# These patterns almost never appear in natural conversation
COMMAND_PATTERNS = [
    r'\b(go to|take me to|open|navigate to)\b',
    r'\b(dashboard|search page|chatbot page|recommendations)\b',
    r'\b(play|pause|stop|resume|next page|previous page|skip|rewind)\b',
    r'\b(start|continue|resume)\s+reading\b',
    r'\b(read|open)\b.*\bbook\b',
    r'\b(log out|sign out|logout)\b',
    r'\b(save this book|add to my library)\b',
    r'\b(request a book|find me a book)\b',
    r'\bsearch (for|books)\b',
]

# ── Hard chatbot keywords (always → chatbot) ──────────────────
CHATBOT_PATTERNS = [
    r'\b(who is|what is|what are|what was|what were)\b',
    r'\b(tell me about|explain|describe|summarise|summarize)\b',
    r'\b(what happens|what happened)\b',
    r'\b(theme|themes|plot|character|characters|author|setting|genre)\b',
    r'\b(compare|difference between|similar to)\b',
    r'\b(chapter|page|part)\b.*\b(about|happen|explain)\b',
    r'\b(why did|how did|when did)\b',
    r'\b(meaning of|symbol|metaphor)\b',
    r'\bask\b.*\b(chatbot|assistant|ai)\b',
]

# ── Intents that are always commands (never chatbot) ──────────
COMMAND_INTENTS = {
    "navigate_dashboard",
    "navigate_search",
    "navigate_chatbot",
    "navigate_recommendations",
    "navigate_book_request",
    "playback_play",
    "playback_pause",
    "playback_next",
    "playback_prev",
    "open_book",
    "save_book",
    "logout",
}

# ── Minimum confidence to trust classifier ────────────────────
CLASSIFIER_CONFIDENCE_THRESHOLD = 0.55


def route(transcript: str, intent_result: dict, current_page: str) -> str:
    """
    Returns "command" or "chatbot".

    Args:
        transcript:    Raw user speech as text
        intent_result: {"intent": "...", "confidence": 0.xx}
        current_page:  Page ID the user is on (e.g. "udp", "abp", "aca")
    """
    intent     = intent_result.get("intent", "")
    confidence = intent_result.get("confidence", 0.0)
    text       = transcript.lower().strip()

    # ── Rule 1: High-confidence command intent → always command ─
    if intent in COMMAND_INTENTS and confidence >= CLASSIFIER_CONFIDENCE_THRESHOLD:
        logger.debug(f"Router: COMMAND (intent={intent}, conf={confidence:.2f})")
        return "command"

    # ── Rule 2: High-confidence chatbot intent → chatbot ─────
    if intent == "ask_chatbot" and confidence >= CLASSIFIER_CONFIDENCE_THRESHOLD:
        logger.debug(f"Router: CHATBOT (intent=ask_chatbot, conf={confidence:.2f})")
        return "chatbot"

    # ── Rule 3: Hard command keyword match ────────────────────
    for pattern in COMMAND_PATTERNS:
        if re.search(pattern, text):
            logger.debug(f"Router: COMMAND (keyword pattern: {pattern})")
            return "command"

    # ── Rule 4: Hard chatbot keyword match ────────────────────
    for pattern in CHATBOT_PATTERNS:
        if re.search(pattern, text):
            logger.debug(f"Router: CHATBOT (keyword pattern: {pattern})")
            return "chatbot"

    # ── Rule 5: If user is already on chatbot page →
    #    anything not clearly a command = chatbot conversation
    if current_page == "aca":
        logger.debug("Router: CHATBOT (on chatbot page, no command pattern matched)")
        return "chatbot"

    # ── Rule 6: If user is reading a book and says something question-like
    if current_page == "abp" and _is_question(text):
        logger.debug("Router: CHATBOT (on audiobook page, question detected)")
        return "chatbot"

    # ── Rule 7: Short utterances (1-2 words) → almost always commands
    words = text.split()
    if len(words) <= 3:
        logger.debug(f"Router: COMMAND (short utterance: {len(words)} words)")
        return "command"

    # ── Rule 8: Low confidence everywhere → default to command
    #    (better to try a command and say "I didn't understand"
    #     than accidentally send personal conversation to chatbot)
    logger.debug(f"Router: COMMAND (fallback, intent={intent}, conf={confidence:.2f})")
    return "command"


def _is_question(text: str) -> bool:
    """Heuristic — does this look like a question?"""
    text = text.strip()
    question_starters = (
        "who", "what", "where", "when", "why", "how",
        "is", "are", "was", "were", "does", "did", "can",
        "could", "would", "should", "tell me", "explain"
    )
    if text.endswith("?"):
        return True
    first_word = text.split()[0] if text else ""
    return first_word in question_starters
