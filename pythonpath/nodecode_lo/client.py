"""Zero-dependency OpenAI-compatible HTTP client for Nodecode Cyber v1."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import __version__
from .config import NodecodeConfig

USER_AGENT = f"nodecode-libreoffice/{__version__}"
_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)


class NodecodeClientError(RuntimeError):
    """Raised when an API call to Nodecode fails."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


def _extract_error_message(body: bytes, fallback: str) -> str:
    try:
        parsed = json.loads(body.decode("utf-8", "replace"))
        if isinstance(parsed, dict):
            err = parsed.get("error")
            if isinstance(err, dict) and err.get("message"):
                return str(err["message"])
            if isinstance(err, str) and err:
                return err
            if parsed.get("detail"):
                return str(parsed["detail"])
    except ValueError:
        pass
    snippet = body.decode("utf-8", "replace").strip()
    return snippet[:240] if snippet else fallback


def strip_reasoning_tags(text: str) -> str:
    return _THINK_RE.sub("", text or "").strip()


def _extract_message_text(payload: Dict[str, Any]) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise NodecodeClientError("API response contained no choices.")
    first = choices[0] if isinstance(choices[0], dict) else {}
    msg = first.get("message") if isinstance(first.get("message"), dict) else {}
    content = msg.get("content")
    if isinstance(content, list):
        parts = [
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        ]
        content = "".join(parts)
    if not isinstance(content, str) or not content.strip():
        raise NodecodeClientError("API response contained empty message content.")
    cleaned = strip_reasoning_tags(content)
    if not cleaned:
        raise NodecodeClientError("API response contained no visible output.")
    return cleaned


class NodecodeClient:
    """Minimal stdlib client for OpenAI-compatible chat completions."""

    def __init__(
        self,
        config: NodecodeConfig,
        opener: Optional[Callable[..., Any]] = None,
    ):
        self.config = config.normalized()
        self._opener = opener or urllib.request.urlopen

    def _headers(self, require_key: bool = True) -> Dict[str, str]:
        headers = {
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        elif require_key:
            raise NodecodeClientError(
                "API key is not configured. Open Nodecode -> Settings or set NODECODE_API_KEY."
            )
        return headers

    def list_models(self) -> List[str]:
        url = f"{self.config.base_url}/models"
        req = urllib.request.Request(
            url,
            headers=self._headers(require_key=False),
            method="GET",
        )
        try:
            with self._opener(req, timeout=self.config.timeout_secs) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            try:
                err_body = exc.read()
            finally:
                exc.close()
            detail = _extract_error_message(err_body, f"HTTP {exc.code}")
            raise NodecodeClientError(f"GET /models failed ({exc.code}): {detail}", exc.code) from exc
        except urllib.error.URLError as exc:
            raise NodecodeClientError(f"Network error reaching {url}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise NodecodeClientError(f"Timed out after {self.config.timeout_secs}s reaching {url}") from exc

        try:
            parsed = json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise NodecodeClientError("Invalid JSON received from /models endpoint.") from exc
        rows = parsed.get("data") if isinstance(parsed, dict) else None
        if not isinstance(rows, list):
            return []
        return [str(item["id"]) for item in rows if isinstance(item, dict) and item.get("id")]

    def test_connection(self) -> Tuple[bool, str]:
        try:
            models = self.list_models()
        except NodecodeClientError as exc:
            return False, str(exc)
        if not models:
            return True, f"Connected to {self.config.base_url} (0 models listed)."
        has_target = self.config.model in models
        preview = ", ".join(models[:5])
        if has_target:
            return True, f"Connected to {self.config.base_url}. Model '{self.config.model}' ready ({len(models)} available: {preview})."
        return True, f"Connected to {self.config.base_url}. Available models ({len(models)}): {preview}."

    def chat_completion(self, messages: List[Dict[str, str]]) -> str:
        url = f"{self.config.base_url}/chat/completions"
        headers = self._headers(require_key=True)
        headers["Content-Type"] = "application/json"
        body = json.dumps(
            {
                "model": self.config.model,
                "messages": messages,
                "max_tokens": self.config.max_tokens,
                "temperature": self.config.temperature,
                "stream": False,
            }
        ).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with self._opener(req, timeout=self.config.timeout_secs) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            try:
                err_body = exc.read()
            finally:
                exc.close()
            detail = _extract_error_message(err_body, f"HTTP {exc.code}")
            if exc.code == 401:
                raise NodecodeClientError(
                    "Authentication failed (401). Check your Nodecode API key in Settings.",
                    401,
                ) from exc
            if exc.code == 429:
                raise NodecodeClientError(f"Rate limited (429): {detail}", 429) from exc
            raise NodecodeClientError(f"API request failed ({exc.code}): {detail}", exc.code) from exc
        except urllib.error.URLError as exc:
            raise NodecodeClientError(f"Network error reaching {url}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise NodecodeClientError(f"Request timed out after {self.config.timeout_secs}s.") from exc

        try:
            payload = json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise NodecodeClientError("API returned invalid JSON.") from exc
        return _extract_message_text(payload)
