"""
Management command: python manage.py recreate_pinecone_index

Deletes and recreates the Pinecone index with the correct dimension (384)
to match the all-MiniLM-L6-v2 sentence transformer.

Run this when you see:
  "Vector dimension 384 does not match the dimension of the index 1024"

After running, re-process all books:
  python manage.py process_books --force
"""

from django.core.management.base import BaseCommand
from django.conf import settings


class Command(BaseCommand):
    help = "Recreates the Pinecone index with correct 384-dim for all-MiniLM-L6-v2"

    def add_arguments(self, parser):
        parser.add_argument(
            "--confirm",
            action="store_true",
            help="Required flag to confirm deletion of existing index",
        )

    def handle(self, *args, **options):
        if not options["confirm"]:
            self.stdout.write(
                self.style.WARNING(
                    "\nThis will DELETE your existing Pinecone index and all its vectors.\n"
                    "All book embeddings will be lost and must be re-processed.\n\n"
                    "Run with --confirm to proceed:\n"
                    "  python manage.py recreate_pinecone_index --confirm\n\n"
                    "After this, run:\n"
                    "  python manage.py process_books --force\n"
                )
            )
            return

        try:
            from pinecone import Pinecone, ServerlessSpec
        except ImportError:
            self.stdout.write(self.style.ERROR(
                "pinecone-client not installed. Run: pip install pinecone-client"
            ))
            return

        api_key    = settings.PINECONE_API_KEY
        index_name = settings.PINECONE_INDEX_NAME
        region     = getattr(settings, "PINECONE_ENV", "us-east-1")

        if not api_key:
            self.stdout.write(self.style.ERROR(
                "PINECONE_API_KEY not set in .env"
            ))
            return

        pc = Pinecone(api_key=api_key)

        # Step 1: Delete existing index if it exists
        existing = [i.name for i in pc.list_indexes()]
        if index_name in existing:
            self.stdout.write(f"Deleting index '{index_name}'...")
            pc.delete_index(index_name)
            self.stdout.write(self.style.SUCCESS(f"  ✓ Deleted '{index_name}'"))
        else:
            self.stdout.write(f"Index '{index_name}' does not exist yet — creating fresh.")

        # Step 2: Create new index with correct dimension
        CORRECT_DIM = 384   # all-MiniLM-L6-v2

        self.stdout.write(
            f"Creating index '{index_name}' "
            f"(dim={CORRECT_DIM}, metric=cosine, region={region})..."
        )

        pc.create_index(
            name      = index_name,
            dimension = CORRECT_DIM,
            metric    = "cosine",
            spec      = ServerlessSpec(
                cloud  = "aws",
                region = region,
            )
        )

        # Wait for index to be ready
        import time
        self.stdout.write("  Waiting for index to be ready...")
        for _ in range(30):
            try:
                info = pc.describe_index(index_name)
                if info.status.get("ready", False):
                    break
            except Exception:
                pass
            time.sleep(2)

        self.stdout.write(self.style.SUCCESS(
            f"  ✓ Index '{index_name}' created (dim={CORRECT_DIM}, metric=cosine)\n"
        ))

        # Step 3: Reset embeddings_stored flag on all books
        from books.models import Book
        count = Book.objects.update(embeddings_stored=False)
        self.stdout.write(self.style.SUCCESS(
            f"  ✓ Reset embeddings_stored=False on {count} books\n"
        ))

        self.stdout.write(
            self.style.SUCCESS("Done! Now run:\n") +
            "  python manage.py process_books --force\n"
        )
