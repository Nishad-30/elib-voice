from django.contrib import admin
from .models import Genre, Book, BookPage, ReadingHistory, SavedBook, BookRequest, BookRating


@admin.register(Genre)
class GenreAdmin(admin.ModelAdmin):
    list_display  = ["name", "slug"]
    prepopulated_fields = {"slug": ("name",)}


class BookPageInline(admin.TabularInline):
    model  = BookPage
    extra  = 0
    fields = ["page_number", "chapter_title", "chapter_number", "has_audio"]
    readonly_fields = ["has_audio"]

    def has_audio(self, obj):
        return bool(obj.audio_cache_path)
    has_audio.boolean = True


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    inlines       = [BookPageInline]
    list_display  = ["title", "author", "genre", "average_rating", "total_pages",
                     "pdf_processing_status", "is_available", "created_at"]
    list_filter   = ["genre", "pdf_processing_status", "is_available", "is_featured", "is_trending"]
    search_fields = ["title", "author", "isbn"]
    filter_horizontal = ["secondary_genres"]
    ordering      = ["-created_at"]
    readonly_fields = ["average_rating", "rating_count", "total_pages",
                       "pdf_processing_status", "embeddings_stored"]

    fieldsets = [
        ("Book Info",   {"fields": ["title", "author", "description", "genre",
                                     "secondary_genres", "published_year", "language", "isbn"]}),
        ("Files",       {"fields": ["cover_image", "pdf_file"]}),
        ("Stats",       {"fields": ["average_rating", "rating_count", "total_pages",
                                     "total_chapters"]}),
        ("Status",      {"fields": ["pdf_processing_status", "embeddings_stored",
                                     "is_available", "is_featured", "is_trending"]}),
        ("Admin",       {"fields": ["added_by"]}),
    ]


@admin.register(BookRequest)
class BookRequestAdmin(admin.ModelAdmin):
    list_display  = ["book_title", "author", "user", "status", "requested_at"]
    list_filter   = ["status"]
    search_fields = ["book_title", "author", "user__username"]
    ordering      = ["-requested_at"]
    readonly_fields = ["user", "requested_at"]

    actions = ["approve_requests", "reject_requests"]

    def approve_requests(self, request, queryset):
        from django.utils import timezone
        queryset.update(status="approved", reviewed_by=request.user, reviewed_at=timezone.now())
    approve_requests.short_description = "Approve selected requests"

    def reject_requests(self, request, queryset):
        from django.utils import timezone
        queryset.update(status="rejected", reviewed_by=request.user, reviewed_at=timezone.now())
    reject_requests.short_description = "Reject selected requests"


@admin.register(ReadingHistory)
class ReadingHistoryAdmin(admin.ModelAdmin):
    list_display  = ["user", "book", "current_page", "progress_percent", "completed", "last_read_at"]
    list_filter   = ["completed"]
    search_fields = ["user__username", "book__title"]


@admin.register(BookRating)
class BookRatingAdmin(admin.ModelAdmin):
    list_display  = ["user", "book", "rating", "rated_at"]
    list_filter   = ["rating"]
    search_fields = ["user__username", "book__title"]
