"""
voice_bot/audio_utils.py

Audio conversion utilities.
The browser sends WebM/Opus. Resemblyzer needs WAV PCM.
We use pydub (if available) or ffmpeg subprocess to convert.
Falls back gracefully if neither is installed.
"""

import os
import logging
import tempfile

logger = logging.getLogger("voice_bot")


def save_audio_file(audio_file, preferred_suffix: str = ".wav") -> str:
    """
    Saves uploaded audio to a temp file.
    If the audio is WebM and we need WAV, attempts conversion.
    Returns the path to the saved file (caller must delete it).
    """
    # Detect content type
    content_type = getattr(audio_file, "content_type", "") or ""
    is_webm      = "webm" in content_type or "opus" in content_type

    # Save raw upload
    raw_suffix = ".webm" if is_webm else ".wav"
    with tempfile.NamedTemporaryFile(suffix=raw_suffix, delete=False) as tmp:
        for chunk in audio_file.chunks():
            tmp.write(chunk)
        raw_path = tmp.name

    if preferred_suffix == ".wav" and is_webm:
        wav_path = _convert_to_wav(raw_path)
    else:
        wav_path = raw_path

    # Apply noise suppression to WAV files before STT/verification
    if wav_path.endswith(".wav"):
        try:
            from voice_bot.noise_suppression import suppress_noise
            clean_path = suppress_noise(wav_path)
            # If suppression created a new file, clean up the original
            if clean_path != wav_path and os.path.exists(clean_path):
                with contextlib.suppress(OSError):
                    os.unlink(wav_path)
                wav_path = clean_path
        except Exception as e:
            logger.debug(f"Noise suppression skipped: {e}")

    return wav_path


def _convert_to_wav(webm_path: str) -> str:
    """
    Converts a WebM/Opus file to 16kHz mono WAV.
    Tries pydub first, then ffmpeg subprocess, then returns raw file as fallback.
    After conversion, applies noise suppression.
    """
    wav_path = webm_path.replace(".webm", "_converted.wav")

    # Option 1: pydub (uses ffmpeg internally)
    try:
        from pydub import AudioSegment
        audio = AudioSegment.from_file(webm_path)
        audio = audio.set_frame_rate(16000).set_channels(1)
        audio.export(wav_path, format="wav")
        os.unlink(webm_path)
        logger.debug("Audio converted via pydub")
        return wav_path
    except ImportError:
        pass
    except Exception as e:
        logger.warning(f"pydub conversion failed: {e}")

    # Option 2: ffmpeg subprocess
    try:
        import subprocess
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", webm_path,
             "-ar", "16000", "-ac", "1", "-f", "wav", wav_path],
            capture_output=True, timeout=15
        )
        if result.returncode == 0:
            os.unlink(webm_path)
            logger.debug("Audio converted via ffmpeg")
            return wav_path
    except FileNotFoundError:
        pass  # ffmpeg not installed
    except Exception as e:
        logger.warning(f"ffmpeg conversion failed: {e}")

    # Fallback: return raw file (resemblyzer may still handle it)
    logger.warning("No audio converter available — using raw WebM file for STT/verification")
    return webm_path


import contextlib


@contextlib.contextmanager
def temp_audio(audio_file, preferred_suffix: str = ".wav"):
    """
    Context manager that saves audio and guarantees cleanup.
    
    Usage:
        with temp_audio(audio_file) as path:
            wav = preprocess_wav(path)
        # File is always deleted here, even if exception occurred
    """
    path = None
    try:
        path = save_audio_file(audio_file, preferred_suffix)
        yield path
    finally:
        if path:
            with contextlib.suppress(FileNotFoundError, OSError):
                os.unlink(path)
