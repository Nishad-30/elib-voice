"""
Management command: python manage.py create_admin
Creates a superuser admin account for E-lib Voice.
Easier than Django's createsuperuser for this project.

Usage:
  python manage.py create_admin --email admin@elib.com --username admin --password secret
"""

from django.core.management.base import BaseCommand
from users.models import User, UserProfile


class Command(BaseCommand):
    help = "Creates an E-lib Voice admin user"

    def add_arguments(self, parser):
        parser.add_argument("--email",    type=str, required=True)
        parser.add_argument("--username", type=str, required=True)
        parser.add_argument("--password", type=str, required=True)
        parser.add_argument("--first_name", type=str, default="Admin")
        parser.add_argument("--last_name",  type=str, default="User")

    def handle(self, *args, **options):
        email    = options["email"]
        username = options["username"]
        password = options["password"]

        if User.objects.filter(email=email).exists():
            self.stdout.write(self.style.WARNING(f"User with email {email} already exists."))
            return

        user = User.objects.create_superuser(
            username   = username,
            email      = email,
            password   = password,
            first_name = options["first_name"],
            last_name  = options["last_name"],
        )
        user.is_admin_user     = True
        user.profile_completed = True
        user.save(update_fields=["is_admin_user", "profile_completed"])

        UserProfile.objects.get_or_create(user=user)

        self.stdout.write(
            self.style.SUCCESS(
                f"✓ Admin created: {username} ({email})\n"
                f"  Login at /login/ or /django-admin/"
            )
        )
