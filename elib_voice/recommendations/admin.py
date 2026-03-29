from django.contrib import admin
from .models import BookEmbedding, UserBookInteraction, RecommendationCache


@admin.register(BookEmbedding)
class BookEmbeddingAdmin(admin.ModelAdmin):
    list_display  = ["book", "vector_dim", "last_updated"]
    search_fields = ["book__title"]
    readonly_fields = ["vector_dim", "created_at", "last_updated"]


@admin.register(UserBookInteraction)
class UserBookInteractionAdmin(admin.ModelAdmin):
    list_display  = ["user", "book", "interaction_type", "implicit_score", "timestamp"]
    list_filter   = ["interaction_type"]
    search_fields = ["user__username", "book__title"]
    ordering      = ["-timestamp"]


@admin.register(RecommendationCache)
class RecommendationCacheAdmin(admin.ModelAdmin):
    list_display  = ["user", "algorithm_used", "books_read_count", "is_valid", "computed_at"]
    list_filter   = ["algorithm_used", "is_valid"]
    search_fields = ["user__username"]
