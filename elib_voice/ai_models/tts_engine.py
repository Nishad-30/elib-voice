"""ai_models/tts_engine.py — gTTS text-to-speech with file caching."""

import os
import hashlib
import logging
from django.conf import settings

logger = logging.getLogger("voice_bot")

def text_to_speech(text: str) -> str:
    """Converts text to MP3, caches by MD5 hash. Returns media URL."""
    if not text or not text.strip():
        return ""

    tts_cache_dir = os.path.join(settings.MEDIA_ROOT, "tts_cache")
    os.makedirs(tts_cache_dir, exist_ok=True)

    text_hash  = hashlib.md5(text.encode("utf-8")).hexdigest()
    file_name  = f"{text_hash}.mp3"
    file_path  = os.path.join(tts_cache_dir, file_name)
    media_url  = f"{settings.MEDIA_URL}tts_cache/{file_name}"

    if os.path.exists(file_path):
        return media_url   # serve from cache

    try:
        from gtts import gTTS
        tts = gTTS(text=text, lang="en", tld="com", slow=False)
        tts.save(file_path)
        logger.debug(f"TTS generated: {file_name}")
        return media_url
    except ImportError:
        logger.warning("gTTS not installed — no audio generated.")
        return ""
    except Exception as e:
        logger.error(f"TTS failed for text '{text[:40]}...': {e}")
        return ""


def generate_page_audio(book_page) -> str:
    """Generates TTS audio for a BookPage and returns the file path (not URL)."""
    if book_page.audio_cache_path:
        return book_page.audio_cache_path

    text = book_page.raw_text
    if not text.strip():
        return ""

    file_name  = f"book{book_page.book_id}_p{book_page.page_number}.mp3"
    audio_dir  = os.path.join(settings.MEDIA_ROOT, "audio")
    os.makedirs(audio_dir, exist_ok=True)
    file_path  = os.path.join(audio_dir, file_name)

    if not os.path.exists(file_path):
        try:
            from gtts import gTTS
            gTTS(text=text[:3000], lang="en").save(file_path)
        except Exception as e:
            logger.error(f"Page audio generation failed: {e}")
            return ""

    return f"{settings.MEDIA_URL}audio/{file_name}"


if __name__ == "__main__":
    import sys
    # Add the project directory to sys.path so we can import settings
    project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if project_dir not in sys.path:
        sys.path.append(project_dir)

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "elib_voice.settings")
    import django
    django.setup()

    print("Testing TTS generation...")
    test_text = "Hello! This is a test of the text to speech engine."
    print(f"Generating audio for: '{test_text}'")
    url = text_to_speech(test_text)
    print(f"Generated URL: {url}")
