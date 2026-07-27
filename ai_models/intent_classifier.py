"""
ai_models/intent_classifier.py — Enhanced TF-IDF intent classifier.

Improvements over v1 (no API keys required):
  1. Text preprocessing    — contractions, punctuation strip, space collapse
  2. Data augmentation     — synonym swaps to multiply examples automatically
  3. Char n-gram features  — FeatureUnion of word + char TF-IDF (handles typos)
  4. Ensemble classifier   — VotingClassifier(LR + SVM + Naive Bayes)
  5. Probability calibration — CalibratedClassifierCV for reliable confidence scores
  6. Unknown-intent detection — abstain when max confidence < threshold
  7. Structured failure logging — low-conf predictions logged for retraining
  8. Rule-based pre-filter — exact keyword shortcuts bypass ML for rock-solid commands
  9. Entity extraction     — pulls book titles / genre / page numbers from the transcript
 10. Context-aware prediction — current page shifts interpretation of ambiguous commands
"""

import os
import re
import pickle
import logging
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.naive_bayes import ComplementNB
from sklearn.ensemble import VotingClassifier
from sklearn.calibration import CalibratedClassifierCV
from sklearn.preprocessing import Normalizer

logger = logging.getLogger("voice_bot")

MODEL_PATH = os.path.join(
    os.path.dirname(__file__), "saved_models", "intent_classifier.pkl"
)

# ─── Low-confidence threshold ────────────────────────────────────────────────
# Predictions below this score return intent="unknown" instead of a wrong label.
# Tune down if too many valid commands are being rejected.
CONFIDENCE_THRESHOLD = 0.45

# ─── Training data ───────────────────────────────────────────────────────────
TRAINING_DATA = [
    # Navigation — dashboard
    ("go to dashboard",                  "navigate_dashboard"),
    ("take me home",                     "navigate_dashboard"),
    ("open my dashboard",                "navigate_dashboard"),
    ("go home",                          "navigate_dashboard"),
    ("back to home",                     "navigate_dashboard"),
    ("show me my dashboard",             "navigate_dashboard"),
    ("return to home screen",            "navigate_dashboard"),
    ("open the dashboard",               "navigate_dashboard"),
    ("open dashboard",                   "navigate_dashboard"),
    ("show dashboard",                   "navigate_dashboard"),
    ("take me to my dashboard",          "navigate_dashboard"),
    ("bring up dashboard",               "navigate_dashboard"),
    # Navigation — search
    ("go to search",                     "navigate_search"),
    ("open search",                      "navigate_search"),
    ("take me to search page",           "navigate_search"),
    ("show search",                      "navigate_search"),
    ("navigate to search",               "navigate_search"),
    # Navigation — chatbot
    ("go to chatbot",                    "navigate_chatbot"),
    ("open chatbot",                     "navigate_chatbot"),
    ("open the chatbot",                 "navigate_chatbot"),
    ("take me to chatbot",               "navigate_chatbot"),
    ("open the assistant",               "navigate_chatbot"),
    ("take me to the book assistant",    "navigate_chatbot"),
    ("launch chatbot",                   "navigate_chatbot"),
    ("show me the chatbot",              "navigate_chatbot"),
    ("go to the ai assistant",           "navigate_chatbot"),
    ("open ai assistant",                "navigate_chatbot"),
    # Navigation — recommendations
    ("show recommendations",             "navigate_recommendations"),
    ("go to my recommendations",         "navigate_recommendations"),
    ("open recommendations",             "navigate_recommendations"),
    ("show me recommended books",        "navigate_recommendations"),
    ("what books do you recommend",      "navigate_recommendations"),
    # Navigation — book request
    ("open book request",                "navigate_book_request"),
    ("i want to request a book",         "navigate_book_request"),
    ("request a new book",               "navigate_book_request"),
    ("go to book request page",          "navigate_book_request"),
    # Search
    ("find books about",                 "search_books"),
    ("search for",                       "search_books"),
    ("look for books on",                "search_books"),
    ("find me a book on",                "search_books"),
    ("search machine learning",          "search_books"),
    ("do you have any books about",      "search_books"),
    ("find harry potter",                "search_books"),
    ("search for science fiction",       "search_books"),
    ("look up books by tolkien",         "search_books"),
    ("find novels about space",          "search_books"),
    ("search mystery books",             "search_books"),
    ("look for horror novels",           "search_books"),
    # Playback
    ("play",                             "playback_play"),
    ("start reading",                    "playback_play"),
    ("resume",                           "playback_play"),
    ("continue reading",                 "playback_play"),
    ("unpause",                          "playback_play"),
    ("start playback",                   "playback_play"),
    ("pause",                            "playback_pause"),
    ("stop",                             "playback_pause"),
    ("stop reading",                     "playback_pause"),
    ("hold on",                          "playback_pause"),
    ("next page",                        "playback_next"),
    ("go to next page",                  "playback_next"),
    ("skip forward",                     "playback_next"),
    ("flip the page",                    "playback_next"),
    ("move to next page",                "playback_next"),
    ("previous page",                    "playback_prev"),
    ("go back a page",                   "playback_prev"),
    ("rewind",                           "playback_prev"),
    ("go to previous page",              "playback_prev"),
    ("last page",                        "playback_prev"),
    # Book actions
    ("open this book",                   "open_book"),
    ("read this book",                   "open_book"),
    ("start reading this book",          "open_book"),
    ("open the book",                    "open_book"),
    ("tell me about this book",          "book_details"),
    ("what is this book about",          "book_details"),
    ("describe this book",               "book_details"),
    ("give me details about this book",  "book_details"),
    ("save this book",                   "save_book"),
    ("add to my library",                "save_book"),
    ("bookmark this book",               "save_book"),
    ("add this to my saved books",       "save_book"),
    # Chatbot / ask
    ("ask the chatbot",                  "ask_chatbot"),
    ("who is the main character",        "ask_chatbot"),
    ("what happens in chapter",          "ask_chatbot"),
    ("summarize this book",              "ask_chatbot"),
    ("tell me about the author",         "ask_chatbot"),
    ("explain the plot",                 "ask_chatbot"),
    ("what is the theme",                "ask_chatbot"),
    ("who wrote this",                   "ask_chatbot"),
    ("what genre is this",               "ask_chatbot"),
    ("summarise the story",              "ask_chatbot"),
    ("explain this chapter",             "ask_chatbot"),
    ("what does this passage mean",      "ask_chatbot"),
    # Logout
    ("log out",                          "logout"),
    ("sign out",                         "logout"),
    ("log me out",                       "logout"),
    ("exit",                             "logout"),
    ("sign me out",                      "logout"),
    ("i want to log out",                "logout"),
]

# ─── Synonym map for augmentation ────────────────────────────────────────────
# Words that can be swapped to produce extra training variants.
_SYNONYMS: dict[str, list[str]] = {
    "find":      ["search", "look for", "locate"],
    "go":        ["navigate", "take me", "open"],
    "show":      ["display", "open", "bring up"],
    "book":      ["novel", "title", "text"],
    "chatbot":   ["assistant", "ai", "bot"],
    "summarize": ["summarise", "recap", "give me a summary of"],
    "explain":   ["describe", "tell me about", "walk me through"],
    "start":     ["begin", "launch", "kick off"],
    "pause":     ["stop", "hold", "freeze"],
    "resume":    ["continue", "unpause", "carry on"],
}

# ─── Contraction expansion map ────────────────────────────────────────────────
_CONTRACTIONS: dict[str, str] = {
    r"i'm":    "i am",
    r"i've":   "i have",
    r"i'll":   "i will",
    r"i'd":    "i would",
    r"don't":  "do not",
    r"can't":  "cannot",
    r"won't":  "will not",
    r"it's":   "it is",
    r"let's":  "let us",
    r"what's": "what is",
    r"who's":  "who is",
    r"there's":"there is",
    r"that's": "that is",
}


# ─── Rule-based pre-filter ────────────────────────────────────────────────────
# These intents are so unambiguous that we never need ML for them.
# Checked BEFORE the model; returns immediately on match.
_RULE_BASED: list[tuple[str, str]] = [
    # Logout
    ("log out",        "logout"),
    ("sign out",       "logout"),
    ("log me out",     "logout"),
    # Playback
    ("next page",      "playback_next"),
    ("previous page",  "playback_prev"),
    ("go back a page", "playback_prev"),
    ("skip forward",   "playback_next"),
    ("pause",          "playback_pause"),
    ("stop",           "playback_pause"),
    ("stop reading",   "playback_pause"),
    ("stop playing",   "playback_pause"),
    ("unpause",        "playback_play"),
    ("resume",         "playback_play"),
    ("rewind",         "playback_prev"),
    ("start reading",  "playback_play"),
    ("open the book",  "open_book"),
    ("read the book",  "open_book"),
    ("tell me about",  "book_details"),
    ("show me",        "book_details"),
    ("how many",       "chatbot_query"),
    ("what is",        "chatbot_query"),
    ("who is",         "chatbot_query"),
    ("who wrote",      "chatbot_query"),
    ("why did",        "chatbot_query"),
    ("what happens",   "chatbot_query"),
    ("explain",        "chatbot_query"),
    # Navigation — catch common variants that ML sometimes misses
    ("open the dashboard",  "navigate_dashboard"),
    ("open dashboard",      "navigate_dashboard"),
    ("show dashboard",      "navigate_dashboard"),
    ("go to dashboard",     "navigate_dashboard"),
    ("open chatbot",        "navigate_chatbot"),
    ("open the chatbot",    "navigate_chatbot"),
    ("go to chatbot",       "navigate_chatbot"),
    ("open search",         "navigate_search"),
    ("go to search",        "navigate_search"),
    ("open recommendations","navigate_recommendations"),
    ("show recommendations","navigate_recommendations"),
    # Broad fallbacks for books (must be at the end to not override specific pages)
    ("open ", "open_book"),
    ("read ", "open_book"),
    ("play ", "playback_play"),
]

# ─── Entity extraction ────────────────────────────────────────────────────────
_GENRE_TERMS = {
    "fiction", "non-fiction", "nonfiction", "mystery", "thriller", "romance",
    "fantasy", "science fiction", "sci-fi", "biography", "history", "horror",
    "self-help", "philosophy", "psychology", "comedy", "adventure",
}

def extract_entities(text: str) -> dict:
    """
    Pull structured entities out of a raw voice transcript.

    Returns a dict with any subset of:
        page_number : int   — "go to page 12" → 12
        genre       : str   — "find fantasy books" → "fantasy"
        search_query: str   — residual after stripping command words

    Usage in voice_bot/views.py:
        result   = intent_classifier.predict_full(transcript, current_page)
        entities = result["entities"]
        if entities.get("page_number"):
            jump_to_page(entities["page_number"])
    """
    lower = text.lower()
    entities: dict = {}

    # Page number: "go to page 12" / "page twelve" (digit only for now)
    page_match = re.search(r"\bpage\s+(\d+)\b", lower)
    if page_match:
        entities["page_number"] = int(page_match.group(1))

    # Genre
    for genre in _GENRE_TERMS:
        if genre in lower:
            entities["genre"] = genre
            break

    search_query = re.sub(
        r"^(find|search for|search|look for|look up|do you have any books about"
        r"|find me a book on|find books about|find novels about)\s*",
        "", lower
    ).strip()
    # Only store if something meaningful is left and it isn't a bare command word
    if search_query and search_query not in {"books", "a book", "book"}:
        entities["search_query"] = search_query

    # Book title: strip leading verbs if present, when quotes aren't used by STT
    book_title_raw = re.sub(
        r"^(read|open|start reading|play|start playing|tell me about|summarize|summarise)\s+(the book\s+)?",
        "", lower
    ).strip()
    
    if book_title_raw and book_title_raw != lower and book_title_raw not in {"book", "this book", "it"}:
        book_title_raw = re.sub(r'[^\w\s]+$', '', book_title_raw).strip() # strip trailing punctuation
        entities["book_title"] = book_title_raw

    return entities


# ─── Context-aware page rules ─────────────────────────────────────────────────
_PAGE_CONTEXT_RULES: list[tuple[str, str, str]] = [
    # (page_name_substring, keyword, forced_intent)
    ("abp",  "play",     "playback_play"),    # audiobook page
    ("abp",  "pause",    "playback_pause"),
    ("abp",  "stop",     "playback_pause"),
    ("abp",  "next",     "playback_next"),
    ("abp",  "previous", "playback_prev"),
    ("abp",  "back",     "playback_prev"),
    ("aca",  "ask",      "ask_chatbot"),       # chatbot page
    ("aca",  "what",     "ask_chatbot"),
    ("aca",  "who",      "ask_chatbot"),
    ("aca",  "explain",  "ask_chatbot"),
    ("aca",  "how",      "ask_chatbot"),
    ("usp",  "search",   "search_books"),      # search page
    ("usp",  "find",     "search_books"),
]


def _preprocess(text: str) -> str:
    """
    Normalise a raw voice transcript before feeding it to the model.
    Steps: lowercase → contraction expansion → punctuation strip → collapse spaces.
    """
    text = text.lower().strip()
    for pattern, replacement in _CONTRACTIONS.items():
        text = re.sub(pattern, replacement, text)
    text = re.sub(r"[^\w\s]", " ", text)   # strip punctuation
    text = re.sub(r"\s+", " ", text).strip()
    return text


# ─── Data augmentation ───────────────────────────────────────────────────────

def _augment(data: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """
    Double the dataset by applying light synonym swaps.
    Only one substitution per example to avoid semantic drift.
    """
    augmented = list(data)
    for text, label in data:
        for word, synonyms in _SYNONYMS.items():
            if word in text:
                for synonym in synonyms[:2]:   # at most 2 variants per word
                    new_text = text.replace(word, synonym, 1)
                    if new_text != text:
                        augmented.append((_preprocess(new_text), label))
                break  # one substitution per example
    return augmented


# ─── Feature pipeline ────────────────────────────────────────────────────────

def _build_features() -> FeatureUnion:
    """
    Combine word-level and character-level TF-IDF.
    Char n-grams make the model robust to spoken-word typos.
    """
    word_tfidf = TfidfVectorizer(
        analyzer="word",
        ngram_range=(1, 3),
        lowercase=True,
        sublinear_tf=True,
        min_df=1,
    )
    char_tfidf = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        lowercase=True,
        sublinear_tf=True,
        min_df=1,
    )
    return FeatureUnion([
        ("word", word_tfidf),
        ("char", char_tfidf),
    ])


# ─── Classifier ──────────────────────────────────────────────────────────────

def _build_classifier() -> CalibratedClassifierCV:
    """
    Voting ensemble: LR + LinearSVC + ComplementNB.
    Wrapped in CalibratedClassifierCV for reliable predict_proba.
    """
    lr  = LogisticRegression(max_iter=1000, C=5.0, solver="lbfgs",
                             multi_class="multinomial")
    svc = CalibratedClassifierCV(LinearSVC(max_iter=2000, C=1.0), cv=3)
    nb  = ComplementNB(alpha=0.3)

    ensemble = VotingClassifier(
        estimators=[("lr", lr), ("svc", svc), ("nb", nb)],
        voting="soft",
        weights=[3, 2, 1],
    )
    return CalibratedClassifierCV(ensemble, cv=3, method="sigmoid")


# ─── Main class ──────────────────────────────────────────────────────────────

class IntentClassifier:
    """
    Drop-in replacement for the original IntentClassifier.
    Same public API: predict(text) → {"intent": str, "confidence": float}
    Extended API:   predict_full(text, current_page) → richer dict with entities
    """

    def __init__(self):
        self.model: Pipeline | None = None
        self._load_or_train()

    # ── Persistence ───────────────────────────────────────────────────────────

    def _load_or_train(self) -> None:
        if os.path.exists(MODEL_PATH):
            try:
                with open(MODEL_PATH, "rb") as f:
                    self.model = pickle.load(f)
                logger.info("Intent classifier loaded from disk.")
                return
            except Exception as exc:
                logger.warning("Could not load saved model (%s); retraining.", exc)
        self._train()

    def _train(self) -> None:
        augmented = _augment(TRAINING_DATA)
        texts  = [_preprocess(t) for t, _ in augmented]
        labels = [l for _, l in augmented]

        self.model = Pipeline([
            ("features", _build_features()),
            ("norm",     Normalizer()),
            ("clf",      _build_classifier()),
        ])
        self.model.fit(texts, labels)

        os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
        with open(MODEL_PATH, "wb") as f:
            pickle.dump(self.model, f)
        logger.info(
            "Intent classifier trained on %d examples (%d raw + %d augmented) and saved.",
            len(texts), len(TRAINING_DATA), len(texts) - len(TRAINING_DATA),
        )

    def retrain(self) -> None:
        """Call after adding examples to TRAINING_DATA."""
        self._train()

    # ── Inference ─────────────────────────────────────────────────────────────

    def predict(self, text: str) -> dict:
        """
        Core ML prediction. Returns {"intent": str, "confidence": float}.
        If confidence < CONFIDENCE_THRESHOLD returns intent="unknown".
        """
        clean      = _preprocess(text)
        intent     = self.model.predict([clean])[0]
        confidence = float(max(self.model.predict_proba([clean])[0]))

        if confidence < CONFIDENCE_THRESHOLD:
            logger.info(
                "Low-confidence prediction | raw=%r clean=%r "
                "predicted=%r conf=%.3f → returning 'unknown'",
                text, clean, intent, confidence,
            )
            return {"intent": "unknown", "confidence": round(confidence, 3)}

        return {"intent": intent, "confidence": round(confidence, 3)}

    def predict_full(self, text: str, current_page: str = "") -> dict:
        """
        Full pipeline: rule-based pre-filter → context rules → ML model → entities.

        Args:
            text         : Raw voice transcript from STT.
            current_page : Template name (e.g. "abp", "aca", "usp") from the frontend.

        Returns:
            intent       : str   — final intent label (or "unknown")
            confidence   : float — model confidence (1.0 for rule/context hits)
            source       : str   — "rule" | "context" | "model"
            entities     : dict  — extracted entities (page_number, genre, etc.)
        """
        lower    = text.lower().strip()
        entities = extract_entities(text)

        # ── Layer 1: rule-based exact match ───────────────────────────────────
        for phrase, forced_intent in _RULE_BASED:
            if phrase in lower:
                logger.debug("Rule-based hit: %r → %s", phrase, forced_intent)
                return {
                    "intent":     forced_intent,
                    "confidence": 1.0,
                    "source":     "rule",
                    "entities":   entities,
                }

        # ── Layer 2: page-context rules ───────────────────────────────────────
        if current_page:
            for page_substr, keyword, forced_intent in _PAGE_CONTEXT_RULES:
                if page_substr in current_page and keyword in lower:
                    logger.debug(
                        "Context hit: page=%r keyword=%r → %s",
                        current_page, keyword, forced_intent,
                    )
                    return {
                        "intent":     forced_intent,
                        "confidence": 0.95,
                        "source":     "context",
                        "entities":   entities,
                    }

        # ── Layer 3: ML model ─────────────────────────────────────────────────
        ml_result = self.predict(text)
        return {**ml_result, "source": "model", "entities": entities}

    # ── Evaluation helper ─────────────────────────────────────────────────────

    def evaluate(self, test_data: list[tuple[str, str]] | None = None) -> dict:
        """
        Quick accuracy report. Defaults to 5-fold CV on TRAINING_DATA.
        Pass your own [(text, label), ...] for a held-out evaluation.
        """
        from sklearn.metrics import classification_report, accuracy_score
        from sklearn.model_selection import cross_val_score
        import numpy as np

        data   = test_data or TRAINING_DATA
        texts  = [_preprocess(t) for t, _ in data]
        labels = [l for _, l in data]

        if test_data:
            preds    = self.model.predict(texts)
            accuracy = accuracy_score(labels, preds)
            report   = classification_report(labels, preds, zero_division=0)
        else:
            raw_texts  = [_preprocess(t) for t, _ in TRAINING_DATA]
            raw_labels = [l for _, l in TRAINING_DATA]
            scores   = cross_val_score(self.model, raw_texts, raw_labels, cv=5)
            accuracy = float(np.mean(scores))
            preds    = self.model.predict(raw_texts)
            report   = classification_report(raw_labels, preds, zero_division=0)

        return {
            "accuracy":              round(accuracy, 4),
            "classification_report": report,
            "num_classes":           len(set(labels)),
            "num_examples":          len(labels),
        }


# ── Singleton ────────────────────────────────────────────────────────────────
# Imported by voice_bot/views.py as:
#   from ai_models.intent_classifier import intent_classifier
intent_classifier = IntentClassifier()
