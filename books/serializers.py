"""books/serializers.py"""

from rest_framework import serializers
from .models import Genre, Book, BookPage, ReadingHistory, SavedBook, BookRequest, BookRating


class GenreSerializer(serializers.ModelSerializer):
    class Meta:
        model  = Genre
        fields = ["id", "name", "slug"]


class BookPageSerializer(serializers.ModelSerializer):
    audio_url = serializers.SerializerMethodField()

    class Meta:
        model  = BookPage
        fields = [
            "id", "page_number", "chapter_title", "chapter_number",
            "raw_text", "audio_cache_path", "audio_url", "has_audio"
        ]

    def get_audio_url(self, obj):
        """Build an absolute URL for the audio file so the browser can load it correctly."""
        if not obj.audio_cache_path:
            return None
        request = self.context.get("request")
        path = obj.audio_cache_path
        # If it's already a full URL, return as is
        if path.startswith("http://") or path.startswith("https://"):
            return path
        # Convert relative media path to absolute URL
        if request:
            return request.build_absolute_uri(path)
        return path



class BookListSerializer(serializers.ModelSerializer):
    """Lightweight — search results, recommendations, dashboard cards."""
    genre_name            = serializers.CharField(source="genre.name", read_only=True, default="")
    genre_slug            = serializers.CharField(source="genre.slug", read_only=True, default="")
    secondary_genre_names = serializers.SerializerMethodField()
    cover_image           = serializers.SerializerMethodField()

    class Meta:
        model  = Book
        fields = [
            "id", "title", "author", "genre_name", "genre_slug",
            "secondary_genre_names", "cover_image",
            "average_rating", "rating_count", "total_pages",
            "published_year", "language", "is_featured", "is_trending"
        ]

    def get_secondary_genre_names(self, obj):
        """Return list of all secondary genre names for client-side filtering."""
        return list(obj.secondary_genres.values_list("name", flat=True))

    def get_cover_image(self, obj):
        if not obj.cover_image:
            return None
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.cover_image.url)
        return obj.cover_image.url


class BookDetailSerializer(serializers.ModelSerializer):
    """Full detail — Book Details page (UBDP)."""
    genre            = GenreSerializer(read_only=True)
    secondary_genres = GenreSerializer(many=True, read_only=True)
    cover_image      = serializers.SerializerMethodField()

    class Meta:
        model  = Book
        fields = [
            "id", "title", "author", "description",
            "genre", "secondary_genres", "cover_image",
            "average_rating", "rating_count",
            "total_pages", "total_chapters",
            "published_year", "language", "isbn",
            "is_available", "is_featured", "is_trending", "created_at"
        ]

    def get_cover_image(self, obj):
        if not obj.cover_image:
            return None
        request = self.context.get("request")
        if request:
            return request.build_absolute_uri(obj.cover_image.url)
        return obj.cover_image.url


class BookAdminSerializer(serializers.ModelSerializer):
    """Admin add/edit book (ABAP page). Includes extra read fields for the table."""
    genre_name  = serializers.CharField(source="genre.name", read_only=True, default="")
    pdf_processing_status = serializers.CharField(read_only=True)
    total_pages           = serializers.IntegerField(read_only=True)
    average_rating        = serializers.FloatField(read_only=True)
    embeddings_stored     = serializers.BooleanField(read_only=True)

    class Meta:
        model  = Book
        fields = [
            "id", "title", "author", "description",
            "genre", "genre_name", "secondary_genres",
            "cover_image", "pdf_file",
            "published_year", "language", "isbn",
            "is_available", "is_featured", "is_trending",
            "pdf_processing_status", "total_pages",
            "average_rating", "embeddings_stored",
        ]


class ReadingHistorySerializer(serializers.ModelSerializer):
    book = BookListSerializer(read_only=True)

    class Meta:
        model  = ReadingHistory
        fields = [
            "id", "book", "current_page", "current_chapter",
            "progress_percent", "completed",
            "last_read_at", "started_at", "total_read_time_seconds"
        ]


class SavedBookSerializer(serializers.ModelSerializer):
    book = BookListSerializer(read_only=True)

    class Meta:
        model  = SavedBook
        fields = ["id", "book", "saved_at"]


class BookRequestSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model  = BookRequest
        fields = [
            "id", "book_title", "author", "notes", "link",
            "status", "admin_note", "user_name", "requested_at"
        ]
        read_only_fields = ["status", "admin_note", "user_name", "requested_at"]


class BookRatingSerializer(serializers.ModelSerializer):
    class Meta:
        model  = BookRating
        fields = ["id", "book", "rating", "review", "rated_at"]
        read_only_fields = ["rated_at"]
