"""
books/models.py

Tables:
  - Genre          → book genres (master list)
  - Book           → core book metadata + file paths
  - BookPage       → extracted text per page (from PDF)
  - ReadingHistory → user's reading progress per book
  - SavedBook      → user's saved/wishlist books
  - BookRequest    → user requests a book not in library
  - BookRating     → user ratings for books
"""

from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator


# ─────────────────────────────────────────────────────────────
class Genre(models.Model):
    """Master genre list. Admin manages this."""

    name        = models.CharField(max_length=100, unique=True)
    slug        = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True, default="")
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "genres"
        ordering = ["name"]

    def __str__(self):
        return self.name


# ─────────────────────────────────────────────────────────────
class Book(models.Model):
    """
    Core book model.
    Admin uploads PDF + cover image.
    PDF is processed by the ingestion pipeline into BookPage rows.
    """

    title       = models.CharField(max_length=500, db_index=True)
    author      = models.CharField(max_length=300, db_index=True)
    description = models.TextField(blank=True, default="")

    genre = models.ForeignKey(
        Genre,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="books"
    )

    # Secondary genres (e.g. a sci-fi thriller)
    secondary_genres = models.ManyToManyField(
        Genre,
        blank=True,
        related_name="secondary_books"
    )

    cover_image = models.ImageField(
        upload_to="covers/",
        null=True, blank=True,
        help_text="Book cover image"
    )

    pdf_file = models.FileField(
        upload_to="books/",
        null=True, blank=True,
        help_text="Original PDF uploaded by admin"
    )

    # Populated after PDF processing
    total_pages   = models.PositiveIntegerField(default=0)
    total_chapters = models.PositiveIntegerField(default=0)

    # Average rating (updated on each new rating)
    average_rating = models.FloatField(default=0.0)
    rating_count   = models.PositiveIntegerField(default=0)

    # Year of publication
    published_year = models.PositiveSmallIntegerField(null=True, blank=True)

    # Language
    language = models.CharField(max_length=50, default="English")

    # ISBN (optional)
    isbn = models.CharField(max_length=20, blank=True, default="")

    # Processing status
    PDF_STATUS_CHOICES = [
        ("pending",    "Pending"),
        ("processing", "Processing"),
        ("done",       "Done"),
        ("failed",     "Failed"),
    ]
    pdf_processing_status = models.CharField(
        max_length=15,
        choices=PDF_STATUS_CHOICES,
        default="pending"
    )

    # Pinecone embedding status
    embeddings_stored = models.BooleanField(
        default=False,
        help_text="True once book pages are embedded into Pinecone"
    )

    is_available = models.BooleanField(
        default=True,
        help_text="False = hidden from users (e.g. processing not done)"
    )

    is_featured = models.BooleanField(default=False)
    is_trending = models.BooleanField(default=False)

    added_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="books_added"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "books"
        ordering = ["-created_at"]
        indexes  = [
            models.Index(fields=["title"]),
            models.Index(fields=["author"]),
            models.Index(fields=["is_available"]),
        ]

    def __str__(self):
        return f"{self.title} — {self.author}"

    def update_average_rating(self):
        """Recalculates average rating from all BookRating rows."""
        from django.db.models import Avg
        result = self.ratings.aggregate(avg=Avg("rating"))
        self.average_rating = round(result["avg"] or 0.0, 1)
        self.rating_count   = self.ratings.count()
        self.save(update_fields=["average_rating", "rating_count"])


# ─────────────────────────────────────────────────────────────
class BookPage(models.Model):
    """
    One row per page of a book.
    Created by the PDF ingestion pipeline (pdf_processor.py).
    Stores cleaned text + optional TTS audio cache path.
    """

    book        = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="pages")
    page_number = models.PositiveIntegerField()

    # Chapter title extracted from PDF (if detectable)
    chapter_title  = models.CharField(max_length=300, blank=True, default="")
    chapter_number = models.PositiveSmallIntegerField(null=True, blank=True)

    # Cleaned text content of the page
    raw_text = models.TextField()

    # Path to pre-generated TTS audio file (lazy-generated on first access)
    audio_cache_path = models.CharField(max_length=500, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table  = "book_pages"
        ordering  = ["book", "page_number"]
        unique_together = ["book", "page_number"]

    def __str__(self):
        return f"{self.book.title} — Page {self.page_number}"

    @property
    def has_audio(self):
        return bool(self.audio_cache_path)


# ─────────────────────────────────────────────────────────────
class ReadingHistory(models.Model):
    """
    Tracks a user's reading progress for each book.
    One row per (user, book) pair.
    Updated every time user opens or reads that book.
    """

    user = models.ForeignKey(
        "users.User", on_delete=models.CASCADE, related_name="reading_history"
    )
    book = models.ForeignKey(
        Book, on_delete=models.CASCADE, related_name="reading_history"
    )

    # Last page the user was on
    current_page   = models.PositiveIntegerField(default=1)
    current_chapter = models.PositiveSmallIntegerField(default=1)

    # Progress percentage (0-100)
    progress_percent = models.FloatField(default=0.0)

    completed      = models.BooleanField(default=False)
    last_read_at   = models.DateTimeField(auto_now=True)
    started_at     = models.DateTimeField(auto_now_add=True)
    completed_at   = models.DateTimeField(null=True, blank=True)

    # Total time spent reading (in seconds)
    total_read_time_seconds = models.PositiveIntegerField(default=0)

    class Meta:
        db_table        = "reading_history"
        unique_together = ["user", "book"]
        ordering        = ["-last_read_at"]

    def __str__(self):
        return f"{self.user.username} reading {self.book.title} ({self.progress_percent:.0f}%)"

    def update_progress(self, current_page: int, total_pages: int):
        self.current_page     = current_page
        self.progress_percent = round((current_page / total_pages) * 100, 1)
        if self.progress_percent >= 100:
            from django.utils import timezone
            self.completed    = True
            self.completed_at = timezone.now()
        self.save()


# ─────────────────────────────────────────────────────────────
class SavedBook(models.Model):
    """
    User's saved/wishlist books.
    User clicks "Save" on any book — appears in their library.
    """

    user     = models.ForeignKey(
        "users.User", on_delete=models.CASCADE, related_name="saved_books"
    )
    book     = models.ForeignKey(
        Book, on_delete=models.CASCADE, related_name="saved_by"
    )
    saved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table        = "saved_books"
        unique_together = ["user", "book"]
        ordering        = ["-saved_at"]

    def __str__(self):
        return f"{self.user.username} saved {self.book.title}"


# ─────────────────────────────────────────────────────────────
class BookRequest(models.Model):
    """
    User requests a book that's not in the library.
    Admin sees these on their dashboard and can approve/reject.
    """

    STATUS_CHOICES = [
        ("pending",  "Pending"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
    ]

    user   = models.ForeignKey(
        "users.User", on_delete=models.CASCADE, related_name="book_requests"
    )

    book_title  = models.CharField(max_length=500)
    author      = models.CharField(max_length=300, blank=True, default="")
    notes       = models.TextField(blank=True, default="")
    link        = models.URLField(blank=True, default="", help_text="Optional reference link")

    status      = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")

    # Admin's note when approving/rejecting
    admin_note  = models.TextField(blank=True, default="")
    reviewed_by = models.ForeignKey(
        "users.User",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="reviewed_requests"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    requested_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "book_requests"
        ordering = ["-requested_at"]

    def __str__(self):
        return f"{self.user.username} requested '{self.book_title}' [{self.status}]"


# ─────────────────────────────────────────────────────────────
class BookRating(models.Model):
    """
    User's star rating for a book (1-5).
    One rating per (user, book) pair.
    After save/update, Book.update_average_rating() is called via signal.
    """

    user   = models.ForeignKey(
        "users.User", on_delete=models.CASCADE, related_name="book_ratings"
    )
    book   = models.ForeignKey(
        Book, on_delete=models.CASCADE, related_name="ratings"
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    review    = models.TextField(blank=True, default="")
    rated_at  = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table        = "book_ratings"
        unique_together = ["user", "book"]

    def __str__(self):
        return f"{self.user.username} rated {self.book.title}: {self.rating}/5"
