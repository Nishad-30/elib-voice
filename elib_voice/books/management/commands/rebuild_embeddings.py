"""
Management command: python manage.py rebuild_embeddings
Rebuilds ALL book embeddings for recommendations from scratch.
Run this once after adding a large batch of books.
"""

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Rebuilds TF-IDF embeddings for all books (recommendations)"

    def handle(self, *args, **options):
        self.stdout.write("Rebuilding all book embeddings...")
        try:
            from ai_models.recommendation_engine import rebuild_all_embeddings
            rebuild_all_embeddings()
            self.stdout.write(self.style.SUCCESS("✓ All embeddings rebuilt successfully."))
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"✗ Failed: {e}"))
