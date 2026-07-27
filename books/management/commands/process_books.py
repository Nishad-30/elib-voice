"""
Management command: python manage.py process_books
Re-runs the full pipeline (PDF extract + embed) for all books.
Useful if a book was added before AI models were installed.

Options:
  --book_id  <id>   Process only a specific book
  --force           Re-process even if already done
"""

from django.core.management.base import BaseCommand
from books.models import Book


class Command(BaseCommand):
    help = "Runs PDF processing + embedding pipeline for books"

    def add_arguments(self, parser):
        parser.add_argument("--book_id", type=int, default=None,
                            help="Process a single book by ID")
        parser.add_argument("--force", action="store_true",
                            help="Re-process even if status is done")

    def handle(self, *args, **options):
        book_id = options.get("book_id")
        force   = options.get("force")

        if book_id:
            books = Book.objects.filter(id=book_id)
        elif force:
            books = Book.objects.filter(is_available=True)
        else:
            books = Book.objects.filter(
                pdf_processing_status__in=["pending", "failed"]
            )

        if not books.exists():
            self.stdout.write(self.style.WARNING("No books found to process."))
            return

        self.stdout.write(f"Processing {books.count()} book(s)...\n")

        for book in books:
            self.stdout.write(f"  → {book.title}...")
            try:
                from books.tasks import process_new_book
                process_new_book(book.id)
                self.stdout.write(self.style.SUCCESS(f"     ✓ Done"))
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"     ✗ Failed: {e}"))

        self.stdout.write(self.style.SUCCESS("\nAll done!"))
