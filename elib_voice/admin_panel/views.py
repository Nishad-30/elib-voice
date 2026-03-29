"""
admin_panel/views.py

All admin-facing API endpoints live here.
Split into four sections:
  1. Dashboard stats
  2. Book management   (add / edit / delete / toggle)
  3. Request management (approve / reject)
  4. User management

Every view checks is_admin_user or is_superuser before doing anything.
"""

import logging
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser

logger = logging.getLogger("admin_panel")


# ── Permission helper ─────────────────────────────────────────
def is_admin(user) -> bool:
    return user.is_authenticated and (user.is_admin_user or user.is_superuser)


def admin_required(view_func):
    """Decorator-style check used inside each view."""
    pass  # we inline the check — clearer for this project


# ═══════════════════════════════════════════════════════════════
# 1. DASHBOARD STATS
# ═══════════════════════════════════════════════════════════════

class DashboardStatsView(APIView):
    """
    Returns all numbers needed for the admin dashboard:
      - Total users / books / pending requests
      - Daily login chart data (last 30 days)
      - PDF processing status breakdown
      - Voice bot usage summary
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        from users.models import User, UserDailyLogin
        from books.models import Book, BookRequest
        from voice_bot.models import VoiceBotLog
        from django.db.models import Count
        from datetime import timedelta

        thirty_days_ago = timezone.now().date() - timedelta(days=30)

        # Daily logins chart
        daily_logins = list(
            UserDailyLogin.objects
            .filter(login_date__gte=thirty_days_ago)
            .values("login_date")
            .annotate(count=Count("id"))
            .order_by("login_date")
        )

        # PDF processing status counts
        pdf_status = dict(
            Book.objects.values_list("pdf_processing_status")
            .annotate(count=Count("id"))
        )

        # Voice bot summary (last 7 days)
        week_ago = timezone.now() - timedelta(days=7)
        vb_stats = VoiceBotLog.objects.filter(timestamp__gte=week_ago).aggregate(
            total     = Count("id"),
            commands  = Count("id", filter=__import__("django.db.models", fromlist=["Q"]).Q(action_taken__in=[
                "navigate","search_books","control_playback","save_book","open_book","logout"
            ])),
            chatbot   = Count("id", filter=__import__("django.db.models", fromlist=["Q"]).Q(action_taken="chatbot_inline")),
            failed    = Count("id", filter=__import__("django.db.models", fromlist=["Q"]).Q(success=False)),
        )

        return Response({
            "total_users":        User.objects.filter(is_admin_user=False).count(),
            "total_books":        Book.objects.filter(is_available=True).count(),
            "total_books_all":    Book.objects.count(),
            "pending_requests":   BookRequest.objects.filter(status="pending").count(),
            "daily_logins":       daily_logins,
            "pdf_status":         pdf_status,
            "voice_bot_week":     vb_stats,
        })


# ═══════════════════════════════════════════════════════════════
# 2. BOOK MANAGEMENT
# ═══════════════════════════════════════════════════════════════

class BookListView(APIView):
    """
    GET  /api/admin/books/       — list all books (admin version, includes hidden)
    POST /api/admin/books/       — add new book
    """
    permission_classes = [IsAuthenticated]
    parser_classes     = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        from books.models import Book
        from books.serializers import BookListSerializer

        books = Book.objects.all().select_related("genre").order_by("-created_at")
        return Response(BookListSerializer(books, many=True,
                        context={"request": request}).data)

    def post(self, request):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        from books.serializers import BookAdminSerializer
        serializer = BookAdminSerializer(data=request.data)

        if serializer.is_valid():
            book = serializer.save(added_by=request.user)
            logger.info(f"Admin {request.user.username} added: '{book.title}'")
            return Response({
                "message": f"'{book.title}' added. PDF processing started.",
                "book_id": book.id,
            }, status=201)

        return Response(serializer.errors, status=400)


class BookDetailView(APIView):
    """
    GET    /api/admin/books/<id>/  — get full book detail
    PATCH  /api/admin/books/<id>/  — edit book fields
    DELETE /api/admin/books/<id>/  — delete book permanently
    """
    permission_classes = [IsAuthenticated]
    parser_classes     = [MultiPartParser, FormParser, JSONParser]

    def _get_book(self, book_id):
        from books.models import Book
        try:
            return Book.objects.get(id=book_id)
        except Book.DoesNotExist:
            return None

    def get(self, request, book_id):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        book = self._get_book(book_id)
        if not book:
            return Response({"error": "Book not found."}, status=404)

        from books.serializers import BookAdminSerializer
        return Response(BookAdminSerializer(book, context={"request": request}).data)

    def patch(self, request, book_id):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        book = self._get_book(book_id)
        if not book:
            return Response({"error": "Book not found."}, status=404)

        from books.serializers import BookAdminSerializer
        old_pdf = book.pdf_file.name if book.pdf_file else None

        serializer = BookAdminSerializer(
            book, data=request.data, partial=True,
            context={"request": request}
        )
        if serializer.is_valid():
            updated = serializer.save()

            # If a new PDF was uploaded, re-run the pipeline
            new_pdf = updated.pdf_file.name if updated.pdf_file else None
            if new_pdf and new_pdf != old_pdf:
                try:
                    from books.tasks import process_new_book
                    process_new_book(updated.id)
                    logger.info(f"Re-processing PDF for '{updated.title}'")
                except Exception as e:
                    logger.error(f"Re-processing failed: {e}")

            return Response({
                "message": f"'{updated.title}' updated.",
                "book": BookAdminSerializer(updated, context={"request": request}).data,
            })

        return Response(serializer.errors, status=400)

    def delete(self, request, book_id):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        book = self._get_book(book_id)
        if not book:
            return Response({"error": "Book not found."}, status=404)

        title = book.title
        book.delete()
        logger.info(f"Admin {request.user.username} deleted: '{title}'")
        return Response({"message": f"'{title}' deleted permanently."})


class BookToggleView(APIView):
    """
    POST /api/admin/books/<id>/toggle/
    Toggles is_available — publish or hide a book from users.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, book_id):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        from books.models import Book
        try:
            book = Book.objects.get(id=book_id)
        except Book.DoesNotExist:
            return Response({"error": "Book not found."}, status=404)

        book.is_available = not book.is_available
        book.save(update_fields=["is_available"])

        status_word = "published" if book.is_available else "hidden"
        return Response({
            "is_available": book.is_available,
            "message":      f"'{book.title}' is now {status_word}.",
        })


class BookProcessView(APIView):
    """
    POST /api/admin/books/<id>/process/
    Manually re-triggers the PDF processing pipeline.
    Useful if a book failed on first upload.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, book_id):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        from books.models import Book
        try:
            book = Book.objects.get(id=book_id)
        except Book.DoesNotExist:
            return Response({"error": "Book not found."}, status=404)

        try:
            from books.tasks import process_new_book
            process_new_book(book_id)
            return Response({"message": f"Processing pipeline started for '{book.title}'."})
        except Exception as e:
            return Response({"error": str(e)}, status=500)


# ═══════════════════════════════════════════════════════════════
# 3. BOOK REQUEST MANAGEMENT
# ═══════════════════════════════════════════════════════════════

class RequestListView(APIView):
    """
    GET /api/admin/requests/           — all book requests
    GET /api/admin/requests/?status=pending  — filter by status
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        from books.models import BookRequest
        from books.serializers import BookRequestSerializer

        qs = BookRequest.objects.all().select_related("user", "reviewed_by").order_by("-requested_at")

        status_filter = request.query_params.get("status")
        if status_filter in ("pending", "approved", "rejected"):
            qs = qs.filter(status=status_filter)

        return Response(BookRequestSerializer(qs, many=True).data)


class RequestActionView(APIView):
    """
    PATCH /api/admin/requests/<id>/
    Approve or reject a book request, with optional admin note.
    """
    permission_classes = [IsAuthenticated]

    def patch(self, request, request_id):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        from books.models import BookRequest
        try:
            book_request = BookRequest.objects.get(id=request_id)
        except BookRequest.DoesNotExist:
            return Response({"error": "Request not found."}, status=404)

        new_status = request.data.get("status")
        if new_status not in ("approved", "rejected"):
            return Response({"error": "Status must be 'approved' or 'rejected'."}, status=400)

        book_request.status      = new_status
        book_request.admin_note  = request.data.get("admin_note", "")
        book_request.reviewed_by = request.user
        book_request.reviewed_at = timezone.now()
        book_request.save()

        logger.info(
            f"Admin {request.user.username} {new_status} "
            f"request for '{book_request.book_title}'"
        )
        return Response({"message": f"Request {new_status}."})


# ═══════════════════════════════════════════════════════════════
# 4. USER MANAGEMENT
# ═══════════════════════════════════════════════════════════════

class UserListView(APIView):
    """
    GET /api/admin/users/    — all non-admin users
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        from users.models import User
        from users.serializers import UserSerializer

        users = (
            User.objects
            .filter(is_admin_user=False)
            .select_related("profile")
            .order_by("-created_at")
        )
        return Response(UserSerializer(users, many=True).data)


class UserDetailView(APIView):
    """
    GET   /api/admin/users/<id>/         — get one user
    PATCH /api/admin/users/<id>/         — update user (e.g. deactivate)
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, user_id):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        from users.models import User
        from users.serializers import UserSerializer
        try:
            user = User.objects.select_related("profile").get(id=user_id)
        except User.DoesNotExist:
            return Response({"error": "User not found."}, status=404)

        return Response(UserSerializer(user).data)

    def patch(self, request, user_id):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        from users.models import User
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            return Response({"error": "User not found."}, status=404)

        # Only allow toggling is_active (for banning/unbanning)
        if "is_active" in request.data:
            user.is_active = request.data["is_active"]
            user.save(update_fields=["is_active"])
            action = "activated" if user.is_active else "deactivated"
            logger.info(f"Admin {request.user.username} {action} user {user.username}")
            return Response({"message": f"User {user.username} {action}."})

        return Response({"error": "Only is_active can be updated here."}, status=400)


# ═══════════════════════════════════════════════════════════════
# 5. VOICE BOT LOGS (admin analytics)
# ═══════════════════════════════════════════════════════════════

class VoiceBotLogsView(APIView):
    """
    GET /api/admin/voice-logs/    — recent voice bot logs for debugging
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not is_admin(request.user):
            return Response({"error": "Not authorised."}, status=403)

        from voice_bot.models import VoiceBotLog
        from django.db.models import Count

        logs = VoiceBotLog.objects.select_related("user").order_by("-timestamp")[:100]

        top_intents = list(
            VoiceBotLog.objects
            .values("detected_intent")
            .annotate(count=Count("id"))
            .order_by("-count")[:10]
        )

        return Response({
            "logs": [
                {
                    "id":              l.id,
                    "user":            l.user.username if l.user else "—",
                    "page":            l.page,
                    "transcript":      l.transcript,
                    "intent":          l.detected_intent,
                    "confidence":      l.intent_confidence,
                    "action":          l.action_taken,
                    "routed_to":       "chatbot" if l.action_taken == "chatbot_inline" else "command",
                    "speaker_verified":l.speaker_verified,
                    "success":         l.success,
                    "time_ms":         l.processing_time_ms,
                    "timestamp":       l.timestamp,
                }
                for l in logs
            ],
            "top_intents": top_intents,
        })
