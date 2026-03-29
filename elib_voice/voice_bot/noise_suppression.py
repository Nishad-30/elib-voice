"""
voice_bot/noise_suppression.py

Noise suppression pipeline applied to audio BEFORE:
  1. Speaker verification (Resemblyzer)
  2. Speech-to-text (Whisper)

Why noise suppression:
  - Whisper's built-in VAD helps but doesn't reduce noise
  - Resemblyzer is sensitive to background noise (lowers cosine similarity)
  - Users speak from noisy environments: fans, traffic, music

Strategy (in priority order):
  1. noisereduce  — spectral gating, best quality, pure Python
  2. scipy        — simple high-pass filter, lightweight fallback
  3. Raw audio    — if nothing is installed, pass through unchanged

Install for best results:
  pip install noisereduce soundfile
"""

import os
import logging
import tempfile
import numpy as np

logger = logging.getLogger("voice_bot")


def suppress_noise(audio_path: str) -> str:
    """
    Applies noise suppression to a WAV file.
    Returns path to the cleaned WAV file (may be a new temp file).
    The caller is responsible for deleting it.

    Args:
        audio_path: Path to input WAV file (16kHz mono preferred)

    Returns:
        Path to noise-suppressed WAV file.
        Returns original path if suppression fails or is unavailable.
    """

    # Try noisereduce first (best quality)
    result = _try_noisereduce(audio_path)
    if result:
        return result

    # Fallback: scipy high-pass filter (removes low-frequency rumble)
    result = _try_scipy_filter(audio_path)
    if result:
        return result

    # Passthrough — audio goes to STT/verification as-is
    logger.debug("No noise suppression available — using raw audio")
    return audio_path


def _try_noisereduce(audio_path: str) -> str | None:
    """
    Uses noisereduce library for spectral gating noise reduction.
    Estimates noise profile from the first 0.5s of audio
    (assumed to be background noise before user starts speaking).
    """
    try:
        import noisereduce as nr
        import soundfile as sf

        data, sample_rate = sf.read(audio_path)

        # Convert stereo to mono if needed
        if data.ndim > 1:
            data = data.mean(axis=1)

        # Estimate noise from first 0.5 seconds
        noise_sample = data[:int(sample_rate * 0.5)]
        if len(noise_sample) < 100:
            noise_sample = data  # not enough — use whole clip as noise profile

        # Apply spectral gating
        cleaned = nr.reduce_noise(
            y            = data,
            sr           = sample_rate,
            y_noise      = noise_sample,
            stationary   = False,   # non-stationary noise (traffic, fans)
            prop_decrease = 0.75,   # 75% noise reduction strength
            n_fft        = 512,
            win_length   = 512,
            hop_length   = 128,
        )

        # Save cleaned audio to new temp file
        out_path = audio_path.replace(".wav", "_clean.wav")
        sf.write(out_path, cleaned, sample_rate, subtype="PCM_16")

        logger.debug(f"Noise suppressed via noisereduce: {audio_path} → {out_path}")
        return out_path

    except ImportError:
        return None
    except Exception as e:
        logger.warning(f"noisereduce failed: {e}")
        return None


def _try_scipy_filter(audio_path: str) -> str | None:
    """
    Lightweight fallback: high-pass Butterworth filter.
    Removes low-frequency rumble (AC hum, road noise below 100Hz).
    Not as effective as spectral gating but adds zero new dependencies.
    """
    try:
        from scipy.io import wavfile
        from scipy.signal import butter, filtfilt

        sample_rate, data = wavfile.read(audio_path)

        # Convert to float for filtering
        if data.dtype != np.float32:
            data = data.astype(np.float32) / np.iinfo(data.dtype).max

        # Convert stereo to mono
        if data.ndim > 1:
            data = data.mean(axis=1)

        # High-pass filter at 100Hz — removes rumble, keeps voice (300Hz+)
        cutoff  = 100.0
        nyquist = sample_rate / 2.0
        normal_cutoff = cutoff / nyquist
        b, a    = butter(4, normal_cutoff, btype="high", analog=False)
        cleaned = filtfilt(b, a, data)

        # Save cleaned audio
        cleaned_int = (cleaned * 32767).astype(np.int16)
        out_path    = audio_path.replace(".wav", "_hpf.wav")
        wavfile.write(out_path, sample_rate, cleaned_int)

        logger.debug(f"High-pass filter applied: {audio_path} → {out_path}")
        return out_path

    except ImportError:
        return None
    except Exception as e:
        logger.warning(f"scipy filter failed: {e}")
        return None


def get_suppression_status() -> dict:
    """
    Returns which noise suppression methods are available.
    Shown in the admin voice logs page.
    """
    status = {}

    try:
        import noisereduce
        import soundfile
        status["noisereduce"] = "available (best quality)"
    except ImportError:
        status["noisereduce"] = "not installed (pip install noisereduce soundfile)"

    try:
        import scipy
        status["scipy_hpf"] = "available (fallback)"
    except ImportError:
        status["scipy_hpf"] = "not installed"

    status["passthrough"] = "always available"
    return status
