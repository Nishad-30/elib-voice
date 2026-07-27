"""
ai_models/openrouter_client.py
Thread-safe API key rotation for OpenRouter.
Used ONLY by chatbot/rag_pipeline.py.
"""

import time
import threading
import logging
import requests
from itertools import cycle
from django.conf import settings

logger = logging.getLogger("openrouter")


class OpenRouterKeyManager:
    def __init__(self, api_keys: list):
        if not api_keys:
            logger.warning("No OpenRouter API keys configured.")
            api_keys = ["placeholder"]

        self._keys  = api_keys
        self._lock  = threading.Lock()
        self._cycle = cycle(api_keys)
        self._stats = {
            key: {"requests": 0, "failures": 0,
                  "rate_limited_until": 0, "exhausted": False}
            for key in api_keys
        }

    def get_key(self) -> str:
        with self._lock:
            now = time.time()
            for _ in range(len(self._keys)):
                key = next(self._cycle)
                s   = self._stats[key]
                if s["exhausted"]:
                    continue
                if s["rate_limited_until"] > now:
                    continue
                s["requests"] += 1
                return key
            # All limited — return soonest available
            return min(self._keys, key=lambda k: self._stats[k]["rate_limited_until"])

    def report_rate_limit(self, key: str, retry_after: int = 60):
        with self._lock:
            self._stats[key]["failures"] += 1
            self._stats[key]["rate_limited_until"] = time.time() + retry_after
            logger.warning(f"Key ...{key[-6:]} rate limited for {retry_after}s")

    def report_exhausted(self, key: str):
        with self._lock:
            self._stats[key]["exhausted"] = True
            logger.error(f"Key ...{key[-6:]} marked exhausted.")

    def report_success(self, key: str):
        with self._lock:
            self._stats[key]["failures"] = 0

    def get_stats(self) -> dict:
        with self._lock:
            return {f"key_{i+1}(...{k[-6:]})": v
                    for i, (k, v) in enumerate(self._stats.items())}


class OpenRouterClient:
    def __init__(self):
        self.key_manager = OpenRouterKeyManager(settings.OPENROUTER_API_KEYS)
        self.base_url    = settings.OPENROUTER_BASE_URL
        self.model       = settings.OPENROUTER_MODEL
        self.session     = requests.Session()

    def chat(self, messages: list, model: str = None,
             max_tokens: int = 1000, temperature: float = 0.0,
             max_retries: int = 3) -> str:

        model = model or self.model

        for attempt in range(max_retries):
            api_key = self.key_manager.get_key()
            try:
                resp = self.session.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type":  "application/json",
                        "HTTP-Referer":  "https://elib-voice.com",
                        "X-Title":       "E-lib Voice",
                    },
                    json={
                        "model":       model,
                        "messages":    messages,
                        "max_tokens":  max_tokens,
                        "temperature": temperature,
                    },
                    timeout=90,   # free models can be slow; was 30s
                )

                if resp.status_code == 200:
                    self.key_manager.report_success(api_key)
                    return resp.json()["choices"][0]["message"]["content"]

                elif resp.status_code == 429:
                    retry_after = int(resp.headers.get("Retry-After", 60))
                    self.key_manager.report_rate_limit(api_key, retry_after)
                    continue

                elif resp.status_code in (401, 402):
                    self.key_manager.report_exhausted(api_key)
                    continue

                else:
                    logger.error(f"OpenRouter {resp.status_code}: {resp.text[:200]}")
                    continue

            except requests.Timeout:
                logger.error(f"Timeout on attempt {attempt + 1}")
                continue
            except requests.ConnectionError as e:
                logger.error(f"Connection error: {e}")
                time.sleep(2)
                continue

        # All retries failed — try fallback models
        for fallback in settings.OPENROUTER_FALLBACK_MODELS:
            if fallback != model:
                try:
                    logger.info(f"Trying fallback model: {fallback}")
                    return self.chat(messages, model=fallback,
                                     max_tokens=max_tokens, max_retries=1)
                except Exception:
                    continue

        raise Exception("All OpenRouter attempts and fallback models failed.")


# Singleton — imported by chatbot/rag_pipeline.py only
openrouter_client = OpenRouterClient()
