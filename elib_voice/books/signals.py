"""
books/signals.py

Fires automatically after:
  - A Book is saved → triggers PDF processing + embedding generation
  - A BookRating is saved → updates book average rating
"""

from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender="books.Book")
def on_book_created(sender, instance, created, **kwargs):
    """
    When admin adds a new book:
    1. Queue PDF processing (extract pages → BookPage rows)
    2. Generate recommendation embedding
    3. Store pages in Pinecone for chatbot
    """
    if created and instance.pdf_file:
        # Import here to avoid circular imports
        from books.tasks import process_new_book
        # process_new_book is called directly for now
        # (can be moved to Celery task queue later)
        try:
            process_new_book(instance.id)
        except Exception as e:
            import logging
            logger = logging.getLogger("books")
            logger.error(f"Failed to process book {instance.id}: {e}")


@receiver(post_save, sender="books.BookRating")
def on_rating_saved(sender, instance, **kwargs):
    """Recalculate book's average rating whenever a rating is added/updated."""
    instance.book.update_average_rating()


@receiver(post_save, sender="books.ReadingHistory")
def on_reading_completed(sender, instance, **kwargs):
    """
    When a user completes a book, log a 'completed' interaction
    with a high implicit score so the rec engine weighs it heavily.
    """
    if instance.completed:
        try:
            from recommendations.models import UserBookInteraction
            # Only create if not already logged
            if not UserBookInteraction.objects.filter(
                user=instance.user,
                book=instance.book,
                interaction_type="completed"
            ).exists():
                UserBookInteraction.objects.create(
                    user=instance.user,
                    book=instance.book,
                    interaction_type="completed",
                    implicit_score=5.0
                )
        except Exception:
            pass
