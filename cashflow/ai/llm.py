"""Klien LLM: format OpenAI (NanoGPT, DeepInfra, dan sejenisnya) dan format Anthropic (Claude API).
Keduanya punya `chat(model, system, user, images) -> LLMResult` (gambar: isi file JPEG) dan melempar LLMError tanpa pernah menyebut API key."""
import base64
import time
from collections.abc import Sequence
from dataclasses import dataclass

import anthropic
import httpx

DETAIL_MAX = 200
TIMEOUT_S = 90  # membaca gambar lebih lama daripada teks
THINKING_TIMEOUT_S = 150  # model yang berpikir dulu butuh waktu lebih lama
ANTHROPIC_MAX_TOKENS = 16000  # termasuk token berpikir


class LLMError(Exception):
    """`detail`: pesan dari penyedia (tanpa API key), hanya untuk tes koneksi di halaman Setting."""

    def __init__(self, message: str, detail: str = ""):
        super().__init__(message)
        self.detail = detail


@dataclass
class LLMResult:
    text: str
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: int


def _error_text(data, api_key: str) -> str:
    """Pesan error penyedia dari badan respons JSON, API key disamarkan."""
    if not isinstance(data, dict):
        return ""
    err = data.get("error")
    msg = err.get("message") if isinstance(err, dict) else err or data.get("detail") or data.get("message")
    text = str(msg or "")
    return (text.replace(api_key, "***") if api_key else text)[:DETAIL_MAX]


def _timeout(thinking: str) -> float:
    return THINKING_TIMEOUT_S if thinking == "on" else TIMEOUT_S


def _b64(image: bytes) -> str:
    return base64.b64encode(image).decode("ascii")


class _Client:
    """`chat` hanya melempar LLMError; mengulang adalah keputusan pemanggil."""

    async def chat(self, model: str, system: str, user: str, images: Sequence[bytes] = ()) -> LLMResult:
        try:
            return await self._chat(model, system, user, images)
        except LLMError:
            raise
        except Exception as e:  # alamat aneh, jawaban bukan JSON, dsb.
            raise LLMError(f"Gagal menghubungi AI: {type(e).__name__}") from None


class LLMClient(_Client):
    """OpenAI-compatible chat client. The API key only goes into the Authorization header."""

    def __init__(self, base_url: str, api_key: str, http: httpx.AsyncClient | None = None, thinking: str = "auto"):
        self.base_url = base_url
        self._api_key = api_key
        self._http = http
        self.thinking = thinking
        self.timeout = _timeout(thinking)

    def __repr__(self) -> str:
        return f"LLMClient(base_url={self.base_url!r})"

    async def _chat(self, model: str, system: str, user: str, images: Sequence[bytes]) -> LLMResult:
        content = [{"type": "text", "text": user}] + [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{_b64(i)}"}} for i in images]
        payload = {
            "model": model,
            "temperature": 0.2,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": content if images else user}],
        }
        if self.thinking != "auto":
            payload["chat_template_kwargs"] = {"enable_thinking": self.thinking == "on"}
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        t0 = time.monotonic()
        try:
            if self._http is not None:
                resp = await self._http.post(self.base_url, json=payload, headers=headers, timeout=self.timeout)
            else:
                async with httpx.AsyncClient(timeout=self.timeout) as http:
                    resp = await http.post(self.base_url, json=payload, headers=headers)
        except httpx.HTTPError as e:
            raise LLMError(f"Gagal menghubungi AI: {type(e).__name__}") from None
        if resp.status_code != 200:
            try:
                detail = _error_text(resp.json(), self._api_key)
            except ValueError:
                detail = ""
            raise LLMError(f"AI HTTP {resp.status_code}", detail)
        try:
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
        except (ValueError, KeyError, IndexError, TypeError):
            raise LLMError("Jawaban server AI tidak sesuai format") from None
        if not isinstance(text, str):
            raise LLMError("Jawaban AI kosong")
        return LLMResult(text, usage.get("prompt_tokens"), usage.get("completion_tokens"),
                         int((time.monotonic() - t0) * 1000))


class AnthropicClient(_Client):
    """Claude API lewat SDK resmi. `temperature` tidak dikirim: model Claude terbaru menolaknya."""

    def __init__(self, base_url: str, api_key: str, http=None, thinking: str = "auto"):
        self.base_url = base_url
        self._api_key = api_key
        self._http = http
        self.thinking = thinking
        self.timeout = _timeout(thinking)

    def __repr__(self) -> str:
        return f"AnthropicClient(base_url={self.base_url!r})"

    async def _chat(self, model: str, system: str, user: str, images: Sequence[bytes]) -> LLMResult:
        extra = {} if self.thinking == "auto" else {
            "thinking": {"type": "adaptive" if self.thinking == "on" else "disabled"}}
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _b64(i)}}
                   for i in images] + [{"type": "text", "text": user}]
        t0 = time.monotonic()
        try:
            # tanpa retry SDK: pembaca struk sudah mengulang sendiri
            async with anthropic.AsyncAnthropic(api_key=self._api_key, base_url=self.base_url, max_retries=0,
                                                timeout=self.timeout, http_client=self._http) as client:
                msg = await client.messages.create(
                    model=model, max_tokens=ANTHROPIC_MAX_TOKENS, system=system,
                    messages=[{"role": "user", "content": content if images else user}], **extra)
        except anthropic.APIStatusError as e:
            raise LLMError(f"AI HTTP {e.status_code}", _error_text(e.body, self._api_key)) from None
        except anthropic.APITimeoutError:
            raise LLMError("Gagal menghubungi AI: Timeout") from None
        except anthropic.AnthropicError as e:
            raise LLMError(f"Gagal menghubungi AI: {type(e).__name__}") from None
        if msg.stop_reason != "end_turn":
            raise LLMError(f"Jawaban AI berhenti sebelum selesai: {msg.stop_reason}")
        text = "".join(b.text for b in msg.content if b.type == "text")
        if not text:
            raise LLMError("Jawaban AI kosong")
        u = msg.usage
        prompt = u.input_tokens + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0)
        return LLMResult(text, prompt, u.output_tokens, int((time.monotonic() - t0) * 1000))
