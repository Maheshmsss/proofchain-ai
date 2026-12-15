"""Configurable Groq API client with prompt-injection boundary helpers."""

import json
import logging
import re
import time
import urllib.error
import urllib.request

from backend.app.core.config import get_ai_max_tokens, get_ai_timeout, get_groq_api_key, get_groq_model

logger = logging.getLogger(__name__)

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"

_INJECTION_PATTERNS = (
    re.compile(r"(?i)ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions"),
    re.compile(r"(?i)disregard\s+(?:all\s+)?(?:previous|system)\s+prompts?"),
    re.compile(r"(?i)reveal\s+(?:your\s+)?system\s+prompt"),
    re.compile(r"(?i)execute\s+(?:sql|shell|command)"),
)


class GroqUnavailableError(RuntimeError):
    """Raised when Groq is requested without configuration or cannot be reached."""


class GroqRequestError(RuntimeError):
    """Raised when Groq returns a non-recoverable API error."""


def is_groq_configured() -> bool:
    return bool(get_groq_api_key())


def sanitize_untrusted_text(text: str, *, max_chars: int = 12000) -> str:
    """Neutralize control sequences and flag prompt-injection phrases inside untrusted docs."""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text or "")
    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("[redacted-untrusted-instruction]", cleaned)
    return cleaned[:max_chars].strip()


def wrap_untrusted_context(label: str, text: str, *, max_chars: int = 12000) -> str:
    safe_text = sanitize_untrusted_text(text, max_chars=max_chars)
    return (
        f"<untrusted_evidence source=\"{label}\">\n"
        f"{safe_text}\n"
        "</untrusted_evidence>"
    )


class GroqClient:
    """Thin Groq inference client using groq SDK when installed or HTTP fallback."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = (api_key if api_key is not None else get_groq_api_key()).strip()
        self.model = (model if model is not None else get_groq_model()).strip()

    def chat_completion(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> tuple[str, str]:
        if not self.api_key:
            raise GroqUnavailableError("GROQ_API_KEY is not configured.")

        limit_tokens = max_tokens or get_ai_max_tokens()
        timeout = get_ai_timeout()

        try:
            import groq

            client = groq.Groq(api_key=self.api_key, timeout=timeout, max_retries=2)
            kwargs: dict = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": temperature,
                "max_tokens": limit_tokens,
            }
            if json_mode:
                kwargs["response_format"] = {"type": "json_object"}
            completion = client.chat.completions.create(**kwargs)
            content = completion.choices[0].message.content or ""
            return content, self.model
        except ImportError:
            pass
        except Exception as error:
            logger.warning("Groq SDK request failed for model=%s", self.model)
            raise GroqRequestError("Groq inference request failed.") from error

        payload: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": limit_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "User-Agent": "ProofChainAI/1.0",
        }

        last_error: Exception | None = None
        for attempt in range(3):
            req = urllib.request.Request(
                GROQ_CHAT_COMPLETIONS_URL,
                data=body,
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    parsed = json.loads(resp.read().decode("utf-8"))
                content = parsed["choices"][0]["message"]["content"] or ""
                return content, self.model
            except urllib.error.HTTPError as http_err:
                last_error = http_err
                if http_err.code in {429, 500, 502, 503, 504} and attempt < 2:
                    time.sleep(0.3 * (attempt + 1))
                    continue
                logger.warning("Groq HTTP API error status=%s model=%s", http_err.code, self.model)
                raise GroqRequestError(f"Groq API returned HTTP {http_err.code}.") from http_err
            except Exception as err:
                last_error = err
                if attempt < 2:
                    time.sleep(0.2 * (attempt + 1))
                    continue
                logger.warning("Groq network request failed for model=%s", self.model)
                raise GroqUnavailableError("Groq service is currently unavailable.") from err

        raise GroqUnavailableError("Groq service is currently unavailable.") from last_error
