from rest_framework import serializers
from .models import ChatSession, ChatMessage


class ChatMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ChatMessage
        fields = ["id", "role", "content", "timestamp"]


class ChatSessionSerializer(serializers.ModelSerializer):
    last_message    = serializers.SerializerMethodField()
    message_count   = serializers.IntegerField(read_only=True)
    book_context_title = serializers.CharField(
        source="book_context.title", read_only=True, default=None
    )

    class Meta:
        model  = ChatSession
        fields = ["id", "title", "book_context_title", "is_active",
                  "message_count", "last_message", "created_at", "updated_at"]

    def get_last_message(self, obj):
        msg = obj.last_message
        if msg:
            return {"role": msg.role, "content": msg.content[:100], "timestamp": msg.timestamp}
        return None


class ChatSessionDetailSerializer(serializers.ModelSerializer):
    messages = ChatMessageSerializer(many=True, read_only=True)
    book_context_title = serializers.CharField(
        source="book_context.title", read_only=True, default=None
    )

    class Meta:
        model  = ChatSession
        fields = ["id", "title", "book_context_title", "is_active",
                  "messages", "created_at", "updated_at"]
