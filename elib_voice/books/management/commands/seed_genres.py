"""
Management command: python manage.py seed_genres
Seeds the Genre table with all predefined genres.
Run once after first migrate.
"""

from django.core.management.base import BaseCommand
from django.utils.text import slugify
from books.models import Genre


GENRES = [
    ("Fiction",        "fiction"),
    ("Non-Fiction",    "non-fiction"),
    ("Mystery",        "mystery"),
    ("Romance",        "romance"),
    ("Science Fiction","science-fiction"),
    ("Fantasy",        "fantasy"),
    ("Biography",      "biography"),
    ("History",        "history"),
    ("Thriller",       "thriller"),
    ("Horror",         "horror"),
    ("Self-Help",      "self-help"),
    ("Psychology",     "psychology"),
    ("Technology",     "technology"),
    ("Programming",    "programming"),
    ("Philosophy",     "philosophy"),
    ("Poetry",         "poetry"),
    ("Children",       "children"),
    ("Young Adult",    "young-adult"),
    ("Graphic Novel",  "graphic-novel"),
    ("Other",          "other"),
]


class Command(BaseCommand):
    help = "Seeds the Genre table with all predefined genres"

    def handle(self, *args, **kwargs):
        created = 0
        skipped = 0

        for name, slug in GENRES:
            obj, was_created = Genre.objects.get_or_create(
                slug=slug,
                defaults={"name": name}
            )
            if was_created:
                created += 1
                self.stdout.write(self.style.SUCCESS(f"  ✓ Created: {name}"))
            else:
                skipped += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"\nDone! {created} genres created, {skipped} already existed."
            )
        )
