"""
users/views.py
All authentication and user profile endpoints.
"""

import os
import tempfile
import numpy as np
import logging

from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError

from .models import User, UserProfile, UserDailyLogin
from .serializers import (
    UserSerializer, SignupSerializer,
    CompleteProfileSerializer, UserProfileSerializer
)

logger = logging.getLogger("users")


def get_tokens_for_user(user):
    """Returns JWT access + refresh tokens for a user."""
    refresh = RefreshToken.for_user(user)
    return {
        "refresh": str(refresh),
        "access":  str(refresh.access_token),
    }


# ── Signup ────────────────────────────────────────────────────
class SignupView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = SignupSerializer(data=request.data)
        if serializer.is_valid():
            user   = serializer.save()
            tokens = get_tokens_for_user(user)
            return Response({
                "message": "Account created. Please enroll your voiceprint.",
                "user":    UserSerializer(user).data,
                "tokens":  tokens,
            }, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# ── Voiceprint Enrollment ─────────────────────────────────────
class EnrollVoiceView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        audio_file = request.FILES.get("audio")
        if not audio_file:
            return Response({"error": "Audio file required."}, status=400)

        try:
            from resemblyzer import preprocess_wav
            from voice_bot.audio_utils import save_audio_file, get_voice_encoder
            
            encoder = get_voice_encoder()
            if encoder is None:
                return Response({"error": "Voice encoding system is offline."}, status=500)

            tmp_path = save_audio_file(audio_file, preferred_suffix=".wav", apply_noise_suppression=False)

            try:
                wav       = preprocess_wav(tmp_path)
                embedding = encoder.embed_utterance(wav)
            finally:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

            user = request.user
            user.voiceprint_embedding = embedding.astype(np.float32).tobytes()
            user.voice_enrolled       = True
            user.save(update_fields=["voiceprint_embedding", "voice_enrolled"])

            return Response({"message": "Voiceprint enrolled successfully."})

        except ImportError:
            # Resemblyzer not installed yet — save placeholder
            user = request.user
            user.voice_enrolled = True
            user.save(update_fields=["voice_enrolled"])
            return Response({"message": "Voice enrolled (Resemblyzer not installed — placeholder)."})

        except Exception as e:
            logger.error(f"Voice enrollment failed for {request.user.username}: {e}")
            return Response({"error": "Voice enrollment failed."}, status=500)


# ── Login ─────────────────────────────────────────────────────
class LoginView(APIView):
    """Email + password login. Voice verification is separate."""
    permission_classes = [AllowAny]

    def post(self, request):
        email    = request.data.get("email", "").strip().lower()
        password = request.data.get("password", "")

        if not email or not password:
            return Response({"error": "Email and password required."}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return Response({"error": "Invalid credentials."}, status=401)

        if not user.check_password(password):
            return Response({"error": "Invalid credentials."}, status=401)

        if not user.is_active:
            return Response({"error": "Account is deactivated."}, status=403)

        # Log daily login
        UserDailyLogin.objects.create(user=user)

        tokens = get_tokens_for_user(user)
        return Response({
            "message":           "Login successful.",
            "user":              UserSerializer(user).data,
            "tokens":            tokens,
            "profile_completed": user.profile_completed,
            "voice_enrolled":    user.voice_enrolled,
            "is_admin_user":     user.is_admin_user,
        })


# ── Voice Login ───────────────────────────────────────────────
class VoiceLoginView(APIView):
    """Verifies voice on the Login page (LP)."""
    permission_classes = [AllowAny]

    def post(self, request):
        audio_file = request.FILES.get("audio")
        email      = request.data.get("email", "").strip().lower()

        if not audio_file or not email:
            return Response({"error": "Audio and email required."}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return Response({"error": "User not found."}, status=404)

        if not user.voice_enrolled:
            return Response({"error": "Voiceprint not enrolled. Please sign up first."}, status=400)

        # Guard: placeholder enrolment (Resemblyzer was missing at signup time)
        raw_bytes = bytes(user.voiceprint_embedding) if user.voiceprint_embedding else None
        if not raw_bytes or len(raw_bytes) < 256:
            return Response({
                "error": "No voiceprint stored. Please re-enroll your voice from your profile.",
                "needs_reenroll": True,
            }, status=400)

        try:
            from resemblyzer import preprocess_wav
            import numpy.linalg as la
            from voice_bot.audio_utils import save_audio_file, get_voice_encoder

            encoder          = get_voice_encoder()
            if encoder is None:
                return Response({"error": "Voice encoding system is offline."}, status=500)
                
            stored_embedding = np.frombuffer(raw_bytes, dtype=np.float32)

            tmp_path = save_audio_file(audio_file, preferred_suffix=".wav", apply_noise_suppression=False)

            try:
                wav = preprocess_wav(tmp_path)
                
                # Check for minimum audio boundary logic directly at the sign-in perimeter
                if len(wav) < 16000 * 1:
                    return Response({
                        "error": "Audio must be at least 1 second long for secure login. Please try again."
                    }, status=400)

                new_embedding = encoder.embed_utterance(wav)
            finally:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

            dot_prod = np.dot(new_embedding, stored_embedding)
            norm_e = la.norm(new_embedding)
            norm_s = la.norm(stored_embedding)
            if norm_e > 0 and norm_s > 0:
                score = float(dot_prod / (norm_e * norm_s))
            else:
                score = 0.0

            # 0.65 threshold (compensates for distance/noise variations on consumer mics)
            verified = score >= 0.65
            logger.info(f"Voice login: user={user.email} score={score:.3f} verified={verified}")

            if verified:
                UserDailyLogin.objects.create(user=user)
                tokens = get_tokens_for_user(user)
                return Response({
                    "verified": True,
                    "score":    round(score, 3),
                    "user":     UserSerializer(user).data,
                    "tokens":   tokens,
                })

            return Response({
                "verified": False,
                "score":    round(score, 3),
                "message":  f"Voice not recognised (score {score:.2f}). Please try again or use password."
            }, status=401)

        except ImportError:
            # Dev fallback — Resemblyzer not installed, auto-verify
            logger.warning("Resemblyzer not installed — auto-verifying voice login")
            UserDailyLogin.objects.create(user=user)
            tokens = get_tokens_for_user(user)
            return Response({"verified": True, "score": 1.0,
                             "user": UserSerializer(user).data, "tokens": tokens})

        except Exception as e:
            logger.error(f"Voice login failed for {user.email}: {e}", exc_info=True)
            return Response({"error": "Voice verification failed. Please try password login."}, status=500)


# ── Complete Profile ──────────────────────────────────────────
class CompleteProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        serializer = CompleteProfileSerializer(profile, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response({"message": "Profile completed.", "profile": serializer.data})
        return Response(serializer.errors, status=400)


# ── Get Current User ──────────────────────────────────────────
class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=400)


# ── Logout ────────────────────────────────────────────────────
class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            refresh_token = request.data.get("refresh")
            if refresh_token:
                token = RefreshToken(refresh_token)
                token.blacklist()
            return Response({"message": "Logged out successfully."})
        except TokenError:
            return Response({"error": "Invalid token."}, status=400)


# ── Admin Signup ──────────────────────────────────────────────
class AdminSignupView(APIView):
    """Only existing admins can create new admin accounts (ASP page)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not request.user.is_admin_user and not request.user.is_superuser:
            return Response({"error": "Not authorised."}, status=403)

        serializer = SignupSerializer(data=request.data)
        if serializer.is_valid():
            user              = serializer.save()
            user.is_admin_user = True
            user.profile_completed = True
            user.save(update_fields=["is_admin_user", "profile_completed"])
            return Response({"message": "Admin account created.",
                             "user": UserSerializer(user).data}, status=201)
        return Response(serializer.errors, status=400)
