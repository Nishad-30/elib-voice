"""
voice_bot/views.py

Full pipeline:
  1. Speaker verification  (Resemblyzer)
  2. Speech to text        (faster-whisper / openai-whisper / SpeechRecognition)
  3. Intent classification (TF-IDF + Logistic Regression)
  4. Smart routing         (site command vs chatbot conversation)
  5. Dispatch / RAG call
  6. TTS response          (gTTS)
"""

import os
import json
import time
import logging

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from .models import VoiceBotLog
from .audio_utils import save_audio_file, get_voice_encoder

logger = logging.getLogger("voice_bot")

PUBLIC_PAGES = {"mlp", "sup", "lp"}


# ════════════════════════════════════════════════════════════
# STT — auto-detects best available backend
# ════════════════════════════════════════════════════════════

_stt_model   = None
_stt_backend = None


def _load_stt():
    global _stt_model, _stt_backend
    if _stt_model is not None:
        return _stt_model, _stt_backend

    try:
        from faster_whisper import WhisperModel
        _stt_model   = WhisperModel("base", device="cpu", compute_type="int8")
        _stt_backend = "faster-whisper"
        logger.info("STT: faster-whisper (base, CPU int8)")
        return _stt_model, _stt_backend
    except ImportError:
        pass

    try:
        import whisper
        _stt_model   = whisper.load_model("base")
        _stt_backend = "openai-whisper"
        logger.info("STT: openai-whisper (base)")
        return _stt_model, _stt_backend
    except ImportError:
        pass

    try:
        import speech_recognition as sr
        _stt_model   = sr.Recognizer()
        _stt_backend = "speech_recognition"
        logger.info("STT: SpeechRecognition (Google Web API)")
        return _stt_model, _stt_backend
    except ImportError:
        pass

    logger.error("No STT backend. Install: pip install faster-whisper")
    return None, None


def _transcribe(audio_file) -> str:
    """Convert audio to text using best available STT backend."""
    model, backend = _load_stt()
    if not model:
        return ""

    # Save and optionally convert to WAV
    audio_path = save_audio_file(
        audio_file,
        preferred_suffix=".wav" if backend == "speech_recognition" else ".webm"
    )

    try:
        if backend == "faster-whisper":
            segments, _ = model.transcribe(
                audio_path, language="en", beam_size=5,
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=400, threshold=0.4)
            )
            return " ".join(s.text for s in segments).strip()

        elif backend == "openai-whisper":
            result = model.transcribe(audio_path, language="en",
                                      fp16=False, temperature=0.0)
            return result["text"].strip()

        elif backend == "speech_recognition":
            import speech_recognition as sr
            with sr.AudioFile(audio_path) as src:
                audio = model.record(src)
            try:
                return model.recognize_google(audio)
            except Exception:
                return ""

    except Exception as e:
        logger.error(f"Transcription error ({backend}): {e}")
        return ""
    finally:
        try:
            os.unlink(audio_path)
        except Exception:
            pass


# ════════════════════════════════════════════════════════════
# Speaker verification
# ════════════════════════════════════════════════════════════

def _verify_speaker(audio_file, user) -> tuple:
    """Returns (verified: bool, score: float)."""
    import numpy as np

    if not user.voice_enrolled or not user.voiceprint_embedding:
        return True, 1.0

    try:
        from resemblyzer import preprocess_wav
        import numpy.linalg as la

        encoder = get_voice_encoder()
        if encoder is None:
            logger.warning("VoiceEncoder singleton unavailable — skipping speaker verification.")
            return True, 1.0

        stored  = np.frombuffer(bytes(user.voiceprint_embedding), dtype=np.float32)

        # Convert to WAV for resemblyzer. Skip noise suppression for matching raw profiles.
        audio_path = save_audio_file(audio_file, preferred_suffix=".wav", apply_noise_suppression=False)

        try:
            wav = preprocess_wav(audio_path)
            
            # Sub-1sec commands (e.g. "hi") fallback -> Trust JWT auth token
            # if len(wav) < 16000 * 1:
            #     logger.debug("Audio under 1 second, bypass verification to rely on JWT token.")
            #     return True, 1.0

            emb = encoder.embed_utterance(wav)
            
            # Explicit dot product normalization to handle noisy variations
            dot_prod = np.dot(emb, stored)
            norm_e = la.norm(emb)
            norm_s = la.norm(stored)
            if norm_e > 0 and norm_s > 0:
                score = float(dot_prod / (norm_e * norm_s))
            else:
                score = 0.0

            verified = score >= 0.65
            return verified, round(score, 3)
        finally:
            try:
                os.unlink(audio_path)
            except Exception:
                pass

    except ImportError:
        logger.warning("Resemblyzer not installed — skipping speaker verification.")
        return True, 1.0
    except Exception as e:
        logger.error(f"Speaker verification error: {e}")
        # Secure fallback: silent failures should strictly reject
        return False, 0.0


# ════════════════════════════════════════════════════════════
# TTS
# ════════════════════════════════════════════════════════════

def _speak(text: str) -> str:
    try:
        from ai_models.tts_engine import text_to_speech
        return text_to_speech(text)
    except Exception as e:
        logger.error(f"TTS error: {e}")
        return ""


# ════════════════════════════════════════════════════════════
# Inline chatbot handler
# ════════════════════════════════════════════════════════════

def _handle_chatbot_inline(transcript: str, page_context: dict,
                            user_id: int) -> dict:
    """Calls RAG chatbot and returns speak_only result — no page navigation."""
    try:
        from chatbot.session_manager import (
            get_or_create_active_session, add_message,
            get_chat_history_for_llm, auto_generate_title,
            detect_and_set_book_context,
        )
        from chatbot.rag_pipeline import answer_question

        session  = get_or_create_active_session(user_id)
        is_first = not session.messages.exists()
        if is_first:
            auto_generate_title(session, transcript)
        detect_and_set_book_context(session, transcript)

        book_id = page_context.get("book_id") or session.book_context_id or None

        add_message(session, "user", transcript)
        history  = get_chat_history_for_llm(session, limit=10)
        llm_hist = history[:-1]

        answer, source_ids = answer_question(
            query=transcript, book_id=book_id, chat_history=llm_hist
        )
        add_message(session, "assistant", answer, source_chunks=source_ids)

        tts_text = answer[:400] + ("…" if len(answer) > 400 else "")
        return {
            "action":        "open_chatbot_inline",
            "speak_text":    tts_text,
            "full_response": answer,
            "session_id":    session.id,
            "routed_to":     "chatbot",
        }

    except Exception as e:
        logger.error(f"Inline chatbot error: {e}", exc_info=True)
        return {
            "action":     "speak_only",
            "speak_text": "I had trouble answering that. Please try the chatbot page.",
            "routed_to":  "chatbot",
        }


# ════════════════════════════════════════════════════════════
# MAIN VIEW
# ════════════════════════════════════════════════════════════

class ProcessVoiceView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        start_time      = time.time()
        audio_file      = request.FILES.get("audio")
        current_page    = request.data.get("current_page", "").strip()
        page_context    = json.loads(request.data.get("page_context", "{}"))
        continuous_mode = request.data.get("continuous_mode") == "true"
        user_id         = request.user.id

        if not audio_file:
            return Response({"error": "Audio file required."}, status=400)

        log_entry = VoiceBotLog(user=request.user, page=current_page)

        try:
            # Step 1: Speaker verification
            if current_page not in PUBLIC_PAGES:
                verified, score = _verify_speaker(audio_file, request.user)
                log_entry.speaker_verified   = verified
                log_entry.verification_score = score

                if not verified:
                    if continuous_mode:
                        return Response({"action": "ignored"})

                    tts_url = _speak("I couldn't verify your voice. Please try again.")
                    log_entry.action_taken = "unverified"
                    log_entry.success      = False
                    log_entry.save()
                    return Response({
                        "action":     "speak_only",
                        "audio_url":  tts_url,
                        "speak_text": "I couldn't verify your voice. Please try again.",
                        "transcript": "",
                    })
                # Reset file pointer for STT
                audio_file.seek(0)

            # Step 2: Transcription
            transcript = _transcribe(audio_file)
            log_entry.transcript = transcript
            logger.info(f"[VoiceBot] page={current_page} transcript='{transcript}'")

            if not transcript.strip():
                if continuous_mode:
                    return Response({"action": "ignored"})

                tts_url = _speak("I didn't catch that. Please try again.")
                log_entry.action_taken = "failed"
                log_entry.save()
                return Response({
                    "action":     "speak_only",
                    "audio_url":  tts_url,
                    "speak_text": "I didn't catch that. Please try again.",
                    "transcript": "",
                })

            # Step 3: Classify intent (rule-based → context → ML ensemble)
            from ai_models.intent_classifier import intent_classifier
            intent_result = intent_classifier.predict_full(transcript, current_page)

            if continuous_mode and intent_result["intent"] == "unknown":
                logger.info(f"[ProcessVoice] Ignored background chat in continuous mode: '{transcript}'")
                log_entry.action_taken = "ignored_continuous"
                log_entry.success = True
                log_entry.save()
                return Response({"action": "ignored"})

            # Step 4: Multi-step planning check
            from voice_bot.planner import build_plan, execute_plan
            entities = intent_result.get("entities", {})
            # Also try dispatcher entity extraction to catch quoted titles / chapters
            try:
                from voice_bot.dispatcher import extract_entities as dispatcher_extract
                extra = dispatcher_extract(transcript, intent_result["intent"])
                entities = {**extra, **entities}   # classifier entities take priority
            except Exception:
                pass

            plan = build_plan(
                intent_result["intent"], entities, current_page, page_context
            )

            if plan:
                logger.info(f"[Planner] {len(plan)}-step plan for: '{transcript}'")
                result = execute_plan(plan, page_context, user_id)
                log_entry.action_taken = "multi_step_plan"
                log_entry.extracted_entities = json.dumps(entities)
                speak_text = result.get("speak_text", "Done.")
                result["audio_url"]  = _speak(speak_text)
                result["transcript"] = transcript
                log_entry.processing_time_ms = int((time.time() - start_time) * 1000)
                log_entry.success = True
                log_entry.save()
                return Response(result)

            # Step 5: Route → command or chatbot (single-step)
            from voice_bot.router import route
            destination = route(transcript, intent_result, current_page)

            log_entry.detected_intent   = intent_result["intent"]
            log_entry.intent_confidence = intent_result["confidence"]

            # Step 5: Execute
            if destination == "chatbot":
                result = _handle_chatbot_inline(transcript, page_context, user_id)
                log_entry.action_taken = "chatbot_inline"
            else:
                from voice_bot.dispatcher import dispatch
                result = dispatch(transcript, current_page, page_context, user_id)
                log_entry.action_taken = result.get("action", "")

            log_entry.extracted_entities = json.dumps(result.get("entities", {}))

            # Step 6: TTS
            speak_text       = result.get("speak_text", "Done.")
            result["audio_url"]  = _speak(speak_text)
            result["transcript"] = transcript

            log_entry.processing_time_ms = int((time.time() - start_time) * 1000)
            log_entry.success            = True
            log_entry.save()

            return Response(result)

        except Exception as e:
            logger.error(f"Voice bot pipeline error: {e}", exc_info=True)
            tts_url = _speak("Something went wrong. Please try again.")
            log_entry.success   = False
            log_entry.error_msg = str(e)
            try:
                log_entry.save()
            except Exception:
                pass
            return Response({
                "action":     "speak_only",
                "audio_url":  tts_url,
                "speak_text": "Something went wrong. Please try again.",
                "transcript": "",
            })


# ════════════════════════════════════════════════════════════
# Stats view
# ════════════════════════════════════════════════════════════

class VoiceBotStatsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not request.user.is_admin_user and not request.user.is_superuser:
            return Response({"error": "Not authorised."}, status=403)

        from django.db.models import Count, Avg, Q
        from datetime import timedelta
        from django.utils import timezone

        week_ago = timezone.now() - timedelta(days=7)

        stats = VoiceBotLog.objects.filter(timestamp__gte=week_ago).aggregate(
            total     = Count("id"),
            successful= Count("id", filter=Q(success=True)),
            failed    = Count("id", filter=Q(success=False)),
            unverified= Count("id", filter=Q(action_taken="unverified")),
            commands  = Count("id", filter=Q(action_taken__in=[
                "navigate","search_books","control_playback",
                "save_book","open_book","logout","fill_chatbot"
            ])),
            chatbot   = Count("id", filter=Q(action_taken="chatbot_inline")),
            avg_ms    = Avg("processing_time_ms"),
        )

        top_intents = list(
            VoiceBotLog.objects
            .values("detected_intent")
            .annotate(count=Count("id"))
            .order_by("-count")[:10]
        )

        _, backend = _load_stt()

        # Noise suppression status
        try:
            from voice_bot.noise_suppression import get_suppression_status
            noise_status = get_suppression_status()
        except Exception:
            noise_status = {}

        return Response({
            "voice_bot_week":      stats,
            "top_intents":         top_intents,
            "stt_backend":         backend or "none",
            "noise_suppression":   noise_status,
        })
