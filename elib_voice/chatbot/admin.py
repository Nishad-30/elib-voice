from django.contrib import admin
from .models import ChatSession, ChatMessage


class ChatMessageInline(admin.TabularInline):
    model       = ChatMessage
    extra       = 0
    fields      = ["role", "content", "timestamp"]
    readonly_fields = ["timestamp"]


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    inlines       = [ChatMessageInline]
    list_display  = ["user", "title", "book_context", "is_active", "message_count", "updated_at"]
    list_filter   = ["is_active"]
    search_fields = ["user__username", "title"]
    ordering      = ["-updated_at"]
    readonly_fields = ["created_at", "updated_at"]


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display  = ["session", "role", "content_preview", "timestamp"]
    list_filter   = ["role"]
    search_fields = ["session__user__username", "content"]
    ordering      = ["-timestamp"]

    def content_preview(self, obj):
        return obj.content[:80]
    content_preview.short_description = "Content"
