"""Gemini REST client for text, speech and ephemeral live tokens."""
import base64
import http.client
import io
import json
import re
import urllib.error
import urllib.request
import wave
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from flask import current_app

BASE_URL = "https://generativelanguage.googleapis.com/"
TIMEOUT = 40
VOICE_NAME = "Kore"
DEFAULT_TEXT_MODEL = "gemini-3.1-flash-lite"
DEFAULT_SPEECH_MODEL = "gemini-3.8-flash-lite-tts"
DEFAULT_LIVE_MODEL = "gemini-3.8-live"
PCM_RATE = 24000
PCM_CHANNELS = 1
PCM_WIDTH = 2
_RATE_RE = re.compile(r"rate=(\d+)", re.IGNORECASE)


class Unavailable(Exception):
    """Raised when Gemini cannot be used. Never holds keys, requests or replies."""

    def __init__(self, reason, message=None):
        self.reason = reason
        super().__init__(message or f"gemini unavailable: {reason}")


@dataclass
class Reply:
    content: dict
    text: str
    calls: list
    usage: dict


@dataclass
class Speech:
    wav: bytes
    seconds: float
    usage: dict


def _api_key():
    key = (current_app.config.get("GEMINI_API_KEY") or "").strip()
    if not key:
        raise Unavailable("off")
    return key


def _model(config_key, default):
    return (current_app.config.get(config_key) or default).strip()


def _post(path, body):
    """The only function that touches the network; tests replace it.

    Retries once on HTTP 503 or a dropped connection.
    """
    key = _api_key()
    url = BASE_URL.rstrip("/") + "/" + path.lstrip("/")
    payload = json.dumps(body).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": key,
    }
    for attempt in range(2):
        req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            code = exc.code
            if code == 503 and attempt == 0:
                continue
            if code in (429, 503):
                raise Unavailable("busy") from None
            raise Unavailable("refused") from None
        except (urllib.error.URLError, http.client.HTTPException, OSError):
            if attempt == 0:
                continue
            raise Unavailable("network") from None
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise Unavailable("refused") from None
        if not isinstance(data, dict):
            raise Unavailable("refused")
        return data
    raise Unavailable("network")


def generate(system, contents, tools=None):
    """Send a generateContent request on the text model."""
    model = _model("GEMINI_TEXT_MODEL", DEFAULT_TEXT_MODEL)
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": list(contents),
    }
    if tools:
        body["tools"] = [{"functionDeclarations": list(tools)}]
    data = _post(f"v1beta/models/{model}:generateContent", body)
    candidates = data.get("candidates") or []
    if not candidates or not isinstance(candidates[0], dict):
        raise Unavailable("refused")
    content = candidates[0].get("content")
    if not isinstance(content, dict):
        raise Unavailable("refused")
    parts = content.get("parts") or []
    text_parts = []
    calls = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        if isinstance(part.get("text"), str) and not part.get("thought"):
            text_parts.append(part["text"])
        if isinstance(part.get("functionCall"), dict):
            fc = part["functionCall"]
            args = fc.get("args")
            calls.append({
                "id": fc.get("id", ""),
                "name": fc.get("name", ""),
                "args": args if isinstance(args, dict) else {},
            })
    usage = data.get("usageMetadata")
    return Reply(
        content=content,
        text="".join(text_parts),
        calls=calls,
        usage=usage if isinstance(usage, dict) else {},
    )


def tool_reply(call, result):
    """Build a functionResponse part matching a functionCall returned by generate()."""
    return {
        "functionResponse": {
            "name": call["name"],
            "id": call.get("id", ""),
            "response": result if isinstance(result, dict) else {"result": result},
        }
    }


def _pcm_to_wav(pcm, rate=PCM_RATE):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(PCM_CHANNELS)
        wf.setsampwidth(PCM_WIDTH)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    seconds = len(pcm) / float(rate * PCM_CHANNELS * PCM_WIDTH)
    return buf.getvalue(), seconds


def _wav_seconds(wav_bytes):
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            rate = wf.getframerate()
            if rate <= 0:
                return 0.0
            return wf.getnframes() / float(rate)
    except (wave.Error, EOFError):
        return 0.0


def speak(text):
    """Synthesize speech as WAV bytes on the speech model."""
    model = _model("GEMINI_SPEECH_MODEL", DEFAULT_SPEECH_MODEL)
    body = {
        "contents": [{"role": "user", "parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": VOICE_NAME},
                }
            },
        },
    }
    data = _post(f"v1beta/models/{model}:generateContent", body)
    candidates = data.get("candidates") or []
    if not candidates or not isinstance(candidates[0], dict):
        raise Unavailable("refused")
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    inline = None
    for part in parts:
        if isinstance(part, dict) and isinstance(part.get("inlineData"), dict):
            inline = part["inlineData"]
            break
    if not inline or not inline.get("data"):
        raise Unavailable("refused")
    try:
        raw = base64.b64decode(inline["data"])
    except (ValueError, TypeError):
        raise Unavailable("refused") from None
    mime = (inline.get("mimeType") or "").lower()
    if mime.startswith(("audio/wav", "audio/x-wav")) or raw[:4] == b"RIFF":
        wav_bytes = raw
        seconds = _wav_seconds(raw)
    else:
        match = _RATE_RE.search(mime)
        rate = int(match.group(1)) if match else PCM_RATE
        wav_bytes, seconds = _pcm_to_wav(raw, rate=rate)
    usage = data.get("usageMetadata")
    return Speech(
        wav=wav_bytes,
        seconds=seconds,
        usage=usage if isinstance(usage, dict) else {},
    )


def _rfc3339(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def live_token(system, tools, seconds, handle=None):
    """Create a single-use ephemeral token for Gemini Live using real UTC time."""
    model = _model("GEMINI_LIVE_MODEL", DEFAULT_LIVE_MODEL)
    model_name = model if model.startswith("models/") else f"models/{model}"
    span = max(1, int(seconds))
    now = datetime.now(timezone.utc)
    expire_time = _rfc3339(now + timedelta(seconds=span))
    new_session_expire_time = _rfc3339(now + timedelta(seconds=min(span, 60)))
    setup = {
        "model": model_name,
        "generationConfig": {"responseModalities": ["AUDIO"]},
        "systemInstruction": {"parts": [{"text": system}]},
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
        "sessionResumption": {"handle": handle} if handle else {},
    }
    if tools:
        setup["tools"] = [{"functionDeclarations": list(tools)}]
    body = {
        "uses": 1,
        "expireTime": expire_time,
        "newSessionExpireTime": new_session_expire_time,
        "bidiGenerateContentSetup": setup,
    }
    data = _post("v1alpha/auth_tokens", body)
    token = data.get("name")
    if not token or not isinstance(token, str):
        raise Unavailable("refused")
    return {"token": token, "model": model_name, "expires": expire_time}
