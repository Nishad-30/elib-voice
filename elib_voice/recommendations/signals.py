"""
recommendations/signals.py
Invalidates recommendation cache when:
  1. User completes / starts reading a new book
  2. A new book is added to the library (handled in books/tasks.py)
"""

from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender="books.ReadingHistory")
def on_reading_history_change(sender, instance, **kwargs):
    """
    Whenever a user's reading history is updated,
    invalidate their recommendation cache so next visit recomputes.
    """
    try:
        from recommendations.models import RecommendationCache
        RecommendationCache.objects.filter(
            user=instance.user
        ).update(is_valid=False)
    except Exception:
        pass
