"""
admin_panel/models.py

No dedicated models needed — this app uses models from other apps:
  - books.Book, books.BookRequest, books.Genre
  - users.User, users.UserProfile, users.UserDailyLogin
  - voice_bot.VoiceBotLog

The admin_panel app only contains:
  - Views  (API endpoints for the admin frontend)
  - URLs   (all mounted under /api/admin/)
  - Templates are in frontend/templates/admin_*.html
"""
