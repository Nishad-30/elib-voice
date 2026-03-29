"""
recommendations/models.py

Tables:
  - BookEmbedding         → TF-IDF / semantic embedding per book (for content-based filtering)
  - UserBookInteraction   → every time user views/reads/rates a book
  - RecommendationCache   → cached recommendations per user (avoid recomputing every time)
"""

from django.db import models


# ─────────────────────────────────────────────────────────────
class BookEmbedding(models.Model):
    """
    Stores the TF-IDF content embedding for each book.
    Generated once when the book is added.
    New books use transform() on existing fitted vectorizer — no retraining.

    The embedding captures:
      title + author + genre + description
    Used for cosine similarity in content-based filtering.
    """

    book = models.OneToOneField(
        "books.Book",
        on_delete=models.CASCADE,
        related_name="embedding"
    )

    # Serialised numpy array (scipy sparse → dense → bytes)
    embedding_vector = models.BinaryField(
        help_text="Serialized numpy float32 array of TF-IDF embedding"
    )

    # Dimension of the vector (for validation)
    vector_dim = models.PositiveIntegerField(default=0)

    created_at   = models.DateTimeField(auto_now_add=True)
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "book_embeddings"

    def __str__(self):
        return f"Embedding: {self.book.title} (dim={self.vector_dim})"


# ─────────────────────────────────────────────────────────────
class UserBookInteraction(models.Model):
    """
    Every meaningful interaction a user has with a book.
    Used by both collaborative filtering (who interacts with what)
    and content-based filtering (user's taste profile).

    Multiple interactions per (user, book) are allowed
    e.g. user views the same book 3 times → 3 rows
    """

    INTERACTION_TYPES = [
        ("viewed",    "Viewed Details"),      # opened book details page
        ("started",   "Started Reading"),     # opened audiobook player
        ("read",      "Read (In Progress)"),  # actively reading
        ("completed", "Completed"),           # finished the book
        ("saved",     "Saved to Library"),    # clicked save button
        ("rated",     "Rated"),               # gave a star rating
        ("searched",  "Searched"),            # book appeared in search results user acted on
    ]

    user = models.ForeignKey(
        "users.User",
        on_delete=models.CASCADE,
        related_name="book_interactions"
    )
    book = models.ForeignKey(
        "books.Book",
        on_delete=models.CASCADE,
        related_name="user_interactions"
    )

    interaction_type = models.CharField(max_length=15, choices=INTERACTION_TYPES)

    # Implicit rating derived from interaction strength
    # viewed=1, started=2, read=3, completed=5, rated=actual_rating
    implicit_score = models.FloatField(default=1.0)

    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_book_interactions"
        ordering = ["-timestamp"]
        indexes  = [
            models.Index(fields=["user", "book"]),
            models.Index(fields=["user", "interaction_type"]),
        ]

    def __str__(self):
        return f"{self.user.username} {self.interaction_type} '{self.book.title}'"


# ─────────────────────────────────────────────────────────────
class RecommendationCache(models.Model):
    """
    Cached recommendation results per user.
    Avoids recomputing cosine similarities on every page load.
    Invalidated when:
      - User reads a new book
      - Admin adds a new book
      - Cache is older than 24 hours
    """

    user = models.OneToOneField(
        "users.User",
        on_delete=models.CASCADE,
        related_name="recommendation_cache"
    )

    # JSON list of book IDs in ranked order
    # e.g. "[42, 17, 8, 55, 3, ...]"
    recommended_book_ids = models.TextField(
        default="[]",
        help_text="JSON list of book IDs ordered by recommendation score"
    )

    # Which algorithm was used
    ALGORITHM_CHOICES = [
        ("collaborative",   "Collaborative Filtering"),
        ("content_based",   "Content-Based Filtering"),
        ("hybrid",          "Hybrid"),
        ("popularity",      "Popularity-Based (fallback)"),
    ]
    algorithm_used = models.CharField(
        max_length=20,
        choices=ALGORITHM_CHOICES,
        default="popularity"
    )

    # How many books the user had read when this was computed
    books_read_count = models.PositiveIntegerField(default=0)

    computed_at  = models.DateTimeField(auto_now=True)
    is_valid     = models.BooleanField(default=True)

    class Meta:
        db_table = "recommendation_cache"

    def __str__(self):
        return f"Recs for {self.user.username} [{self.algorithm_used}]"

    def get_book_ids(self) -> list:
        import json
        try:
            return json.loads(self.recommended_book_ids)
        except Exception:
            return []

    def set_book_ids(self, ids: list):
        import json
        self.recommended_book_ids = json.dumps(ids)
