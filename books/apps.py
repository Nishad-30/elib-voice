from django.apps import AppConfig

class BooksConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "books"
    verbose_name = "Books"

    def ready(self):
        import books.signals  # noqa: F401 - registers signals
