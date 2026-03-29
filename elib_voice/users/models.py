"""
users/models.py

Tables:
  - User            → custom user (extends AbstractUser)
  - UserProfile     → age, gender, genres (for recommendations)
  - UserDailyLogin  → tracks login dates (admin dashboard chart)
"""

from django.db import models
from django.contrib.auth.models import AbstractUser


# ── Genre choices (shared across apps) ───────────────────────
GENRE_CHOICES = [
    ("fiction",         "Fiction"),
    ("non_fiction",     "Non-Fiction"),
    ("mystery",         "Mystery"),
    ("romance",         "Romance"),
    ("sci_fi",          "Science Fiction"),
    ("fantasy",         "Fantasy"),
    ("biography",       "Biography"),
    ("history",         "History"),
    ("thriller",        "Thriller"),
    ("horror",          "Horror"),
    ("self_help",       "Self-Help"),
    ("psychology",      "Psychology"),
    ("technology",      "Technology"),
    ("programming",     "Programming"),
    ("philosophy",      "Philosophy"),
    ("poetry",          "Poetry"),
    ("children",        "Children"),
    ("young_adult",     "Young Adult"),
    ("graphic_novel",   "Graphic Novel"),
    ("other",           "Other"),
]

GENDER_CHOICES = [
    ("male",             "Male"),
    ("female",           "Female"),
    ("other",            "Other"),
    ("prefer_not_to_say","Prefer not to say"),
]


# ─────────────────────────────────────────────────────────────
class User(AbstractUser):
    """
    Custom user model.
    Replaces Django default User.
    Adds voiceprint storage for speaker recognition.
    """

    email = models.EmailField(unique=True)

    # Resemblyzer 256-dim float32 vector stored as raw bytes
    voiceprint_embedding = models.BinaryField(
        null=True, blank=True,
        help_text="256-dim float32 numpy array from Resemblyzer"
    )

    voiceprint_model = models.CharField(
        max_length=50,
        default="resemblyzer-v1",
        help_text="Model version used to generate the voiceprint embedding"
    )

    voice_enrolled = models.BooleanField(
        default=False,
        help_text="True once user has recorded voiceprint during signup"
    )

    profile_completed = models.BooleanField(
        default=False,
        help_text="False on first signup - triggers redirect to profile setup"
    )

    is_admin_user = models.BooleanField(
        default=False,
        help_text="True for library admins"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD  = "email"
    REQUIRED_FIELDS = ["username"]

    class Meta:
        db_table     = "users"
        verbose_name = "User"
        verbose_name_plural = "Users"

    def __str__(self):
        return f"{self.username} ({self.email})"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip() or self.username


# ─────────────────────────────────────────────────────────────
class UserProfile(models.Model):
    """
    Extended profile filled after first signup.
    Used by the recommendation engine.
    """

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="profile"
    )

    age    = models.PositiveSmallIntegerField(null=True, blank=True)
    gender = models.CharField(
        max_length=20, choices=GENDER_CHOICES, null=True, blank=True
    )

    # Comma-separated genre keys e.g. "fiction,mystery,thriller"
    preferred_genres = models.CharField(
        max_length=500, blank=True, default="",
        help_text="Comma-separated genre keys"
    )

    bio    = models.TextField(blank=True, default="")
    avatar = models.ImageField(upload_to="avatars/", null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "user_profiles"

    def __str__(self):
        return f"Profile: {self.user.username}"

    def get_genres_list(self):
        if not self.preferred_genres:
            return []
        return [g.strip() for g in self.preferred_genres.split(",") if g.strip()]

    def set_genres_list(self, genres: list):
        self.preferred_genres = ",".join(genres)


# ─────────────────────────────────────────────────────────────
class UserDailyLogin(models.Model):
    """
    Tracks each login event.
    Used by admin dashboard chart to show daily active users.
    """

    user       = models.ForeignKey(User, on_delete=models.CASCADE, related_name="login_logs")
    login_at   = models.DateTimeField(auto_now_add=True)
    login_date = models.DateField(auto_now_add=True)

    class Meta:
        db_table = "user_daily_logins"

    def __str__(self):
        return f"{self.user.username} logged in on {self.login_date}"
