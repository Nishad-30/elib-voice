"""
ai_models/recommendation_engine.py
Phase 3 — Book Recommendation System.

Strategy:
  < 5 books read  → Collaborative Filtering (similar users)
  >= 5 books read → Content-Based Filtering (cosine similarity on TF-IDF)
  New books       → use transform() on saved vectorizer — no retraining
"""

import os
import pickle
import logging
import numpy as np
import json

logger = logging.getLogger("recommendations")

VECTORIZER_PATH = os.path.join(os.path.dirname(__file__), "saved_models", "tfidf_vectorizer.pkl")
THRESHOLD_BOOKS_READ = 5


# ── Public API ────────────────────────────────────────────────

def get_recommendations(user_id: int, n: int = 12) -> list:
    """
    Returns list of book IDs recommended for the user.
    Checks cache first, computes fresh if invalid/missing.
    """
    from recommendations.models import RecommendationCache
    from books.models import Book

    # Try cache first
    try:
        cache = RecommendationCache.objects.get(user_id=user_id, is_valid=True)
        ids   = cache.get_book_ids()
        if ids:
            # Verify books still exist and are available
            available = set(Book.objects.filter(
                id__in=ids, is_available=True
            ).values_list("id", flat=True))
            valid_ids = [i for i in ids if i in available]
            if valid_ids:
                logger.debug(f"Serving cached recs for user {user_id}")
                return valid_ids[:n]
    except RecommendationCache.DoesNotExist:
        pass

    # Compute fresh
    ids, algorithm = _compute_recommendations(user_id, n)
    _save_to_cache(user_id, ids, algorithm)
    return ids[:n]


def on_new_book_added(book_id: int):
    """
    Called by books/tasks.py when admin adds a new book.
    Generates embedding for just this book — no full retrain.
    Invalidates all user caches so new book can appear.
    """
    _generate_book_embedding(book_id)
    from recommendations.models import RecommendationCache
    RecommendationCache.objects.all().update(is_valid=False)
    logger.info(f"Recommendation caches invalidated after new book {book_id}")


# ── Core computation ──────────────────────────────────────────

def _compute_recommendations(user_id: int, n: int) -> tuple:
    from books.models import ReadingHistory

    read_count = ReadingHistory.objects.filter(user_id=user_id).count()

    if read_count < THRESHOLD_BOOKS_READ:
        ids = _collaborative_filter(user_id, n)
        algo = "collaborative"
    else:
        ids = _content_based_filter(user_id, n)
        algo = "content_based"

    # Fallback to popularity if both fail
    if not ids:
        ids  = _popularity_fallback(user_id, n)
        algo = "popularity"

    return ids, algo


def _collaborative_filter(user_id: int, n: int) -> list:
    """
    Finds users with similar demographics + genre preferences,
    returns books they've read that the current user hasn't.
    """
    try:
        from users.models import User, UserProfile
        from books.models import ReadingHistory, Book

        user = User.objects.get(id=user_id)
        try:
            profile = user.profile
            user_genres = set(profile.get_genres_list())
            user_age    = profile.age or 25
            user_gender = profile.gender or ""
        except UserProfile.DoesNotExist:
            return _popularity_fallback(user_id, n)

        # Find users with overlapping genre preferences
        similar_user_ids = (
            UserProfile.objects
            .exclude(user_id=user_id)
            .filter(preferred_genres__iregex="|".join(user_genres) if user_genres else ".")
            .values_list("user_id", flat=True)[:50]
        )

        if not similar_user_ids:
            return _popularity_fallback(user_id, n)

        # Get books already read by current user
        already_read = set(
            ReadingHistory.objects.filter(user_id=user_id)
            .values_list("book_id", flat=True)
        )

        # Get books those similar users read, ranked by frequency
        from django.db.models import Count
        candidate_books = (
            ReadingHistory.objects
            .filter(user_id__in=similar_user_ids)
            .exclude(book_id__in=already_read)
            .values("book_id")
            .annotate(freq=Count("book_id"))
            .order_by("-freq")[:n]
        )

        ids = [row["book_id"] for row in candidate_books]
        logger.info(f"Collaborative filter → {len(ids)} recs for user {user_id}")
        return ids

    except Exception as e:
        logger.error(f"Collaborative filter failed for user {user_id}: {e}")
        return []


def _content_based_filter(user_id: int, n: int) -> list:
    """
    Builds a user taste vector from books they've read,
    finds most similar unread books via cosine similarity.
    """
    try:
        from books.models import ReadingHistory
        from recommendations.models import BookEmbedding

        # Books user has read
        read_book_ids = list(
            ReadingHistory.objects.filter(user_id=user_id)
            .values_list("book_id", flat=True)
        )

        if not read_book_ids:
            return _popularity_fallback(user_id, n)

        # Get embeddings of read books
        read_embeddings = BookEmbedding.objects.filter(book_id__in=read_book_ids)
        if not read_embeddings.exists():
            return _popularity_fallback(user_id, n)

        vectors = [np.frombuffer(bytes(e.embedding_vector), dtype=np.float32)
                   for e in read_embeddings]
        user_vector = np.mean(vectors, axis=0).reshape(1, -1)

        # Compare with all other book embeddings
        all_embeddings = BookEmbedding.objects.exclude(book_id__in=read_book_ids)
        if not all_embeddings.exists():
            return _popularity_fallback(user_id, n)

        from sklearn.metrics.pairwise import cosine_similarity

        scores = []
        for emb in all_embeddings:
            book_vec = np.frombuffer(bytes(emb.embedding_vector), dtype=np.float32).reshape(1, -1)
            sim      = cosine_similarity(user_vector, book_vec)[0][0]
            scores.append((emb.book_id, float(sim)))

        scores.sort(key=lambda x: -x[1])
        ids = [book_id for book_id, _ in scores[:n]]
        logger.info(f"Content-based filter → {len(ids)} recs for user {user_id}")
        return ids

    except Exception as e:
        logger.error(f"Content-based filter failed for user {user_id}: {e}")
        return []


def _popularity_fallback(user_id: int, n: int) -> list:
    """Returns top-rated available books the user hasn't read."""
    from books.models import Book, ReadingHistory

    already_read = set(
        ReadingHistory.objects.filter(user_id=user_id)
        .values_list("book_id", flat=True)
    )

    books = (
        Book.objects
        .filter(is_available=True)
        .exclude(id__in=already_read)
        .order_by("-average_rating", "-created_at")
        .values_list("id", flat=True)[:n]
    )
    logger.info(f"Popularity fallback → {len(list(books))} recs for user {user_id}")
    return list(books)


# ── Embedding generation ──────────────────────────────────────

def _generate_book_embedding(book_id: int):
    """
    Creates a TF-IDF embedding for one book.
    Uses saved vectorizer so no retraining is needed.
    """
    try:
        from books.models import Book
        from recommendations.models import BookEmbedding

        book = Book.objects.get(id=book_id)
        text = _book_to_text(book)

        vectorizer = _load_or_fit_vectorizer([text])
        vector     = vectorizer.transform([text]).toarray().astype(np.float32)[0]

        emb, _  = BookEmbedding.objects.get_or_create(book=book)
        emb.embedding_vector = vector.tobytes()
        emb.vector_dim       = len(vector)
        emb.save()

        logger.info(f"Embedding generated for book: {book.title} (dim={len(vector)})")

    except Exception as e:
        logger.error(f"Embedding generation failed for book {book_id}: {e}")


def _book_to_text(book) -> str:
    """Creates a single string from book metadata for vectorisation."""
    parts = [
        book.title or "",
        book.author or "",
        book.genre.name if book.genre else "",
        book.description or "",
        str(book.published_year or ""),
        " ".join([g.name for g in book.secondary_genres.all()]),
    ]
    return " ".join(parts).lower()


def _load_or_fit_vectorizer(texts: list = None):
    """
    Loads saved TF-IDF vectorizer.
    If not found, fits on all current books + saves.
    """
    if os.path.exists(VECTORIZER_PATH):
        with open(VECTORIZER_PATH, "rb") as f:
            return pickle.load(f)

    # First time — fit on all books
    logger.info("Fitting TF-IDF vectorizer on all books for the first time...")
    from books.models import Book

    all_books = Book.objects.filter(is_available=True)
    if not all_books.exists():
        from sklearn.feature_extraction.text import TfidfVectorizer
        vectorizer = TfidfVectorizer(ngram_range=(1, 2), max_features=5000)
        vectorizer.fit(texts or ["placeholder"])
    else:
        from sklearn.feature_extraction.text import TfidfVectorizer
        corpus     = [_book_to_text(b) for b in all_books]
        vectorizer = TfidfVectorizer(ngram_range=(1, 2), max_features=5000)
        vectorizer.fit(corpus)

    os.makedirs(os.path.dirname(VECTORIZER_PATH), exist_ok=True)
    with open(VECTORIZER_PATH, "wb") as f:
        pickle.dump(vectorizer, f)

    logger.info("TF-IDF vectorizer fitted and saved.")
    return vectorizer


def rebuild_all_embeddings():
    """
    Admin utility — call once to generate embeddings for all books.
    Run via: python manage.py shell → from ai_models.recommendation_engine import rebuild_all_embeddings; rebuild_all_embeddings()
    """
    from books.models import Book

    # Delete saved vectorizer to force refit
    if os.path.exists(VECTORIZER_PATH):
        os.remove(VECTORIZER_PATH)

    books = Book.objects.filter(is_available=True)
    logger.info(f"Rebuilding embeddings for {books.count()} books...")

    for book in books:
        _generate_book_embedding(book.id)

    logger.info("All embeddings rebuilt.")


def _save_to_cache(user_id: int, ids: list, algorithm: str):
    from recommendations.models import RecommendationCache
    from books.models import ReadingHistory

    read_count = ReadingHistory.objects.filter(user_id=user_id).count()
    cache, _   = RecommendationCache.objects.get_or_create(user_id=user_id)
    cache.set_book_ids(ids)
    cache.algorithm_used   = algorithm
    cache.books_read_count = read_count
    cache.is_valid         = True
    cache.save()
