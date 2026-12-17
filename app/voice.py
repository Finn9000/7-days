"""Mira's spoken voice through ElevenLabs text-to-speech (HTTP streaming). Optional and off by default.

Python game engine -> Mira's line (validated) -> emotion decision (face + delivery) -> this module -> browser.
ElevenLabs only turns an approved line into audio; it never decides anything in the game.

Security: the API key lives only in the server's environment (.env). It is never sent to the browser, never
logged, and the browser cannot choose the voice, the model, the settings or the text: /api/voice/speak only
names a line the server itself stored (see app/main.py).

Configuration (environment variables, see .env.example):
  ELEVENLABS_ENABLED=false        voice is off unless this is true AND a key and voice id are set
  ELEVENLABS_API_KEY=             server-side secret
  ELEVENLABS_VOICE_ID=            the voice chosen for Mira in the ElevenLabs voice library (never guessed)
  ELEVENLABS_MODEL_ID=            default eleven_multilingual_v2; checked against /v1/models for TTS support
  ELEVENLABS_OUTPUT_FORMAT=       default mp3_44100_128
  ELEVENLABS_SPEAKER_BOOST=true   sent only to models that support it
  ELEVENLABS_AUDIO_TAGS=false     expressive [tags] only for models that understand them (voice_presets.TAG_MODELS)
  VOICE_CACHE_DIR=                default .cache/voice (outside the public web folder; gitignored)
  VOICE_CACHE_MAX_MB=200          oldest files are removed past this size
"""
import hashlib
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import voice_presets as VP

log = logging.getLogger("seven_days.voice")
API = "https://api.elevenlabs.io"
DEFAULT_MODEL = "eleven_multilingual_v2"
DEFAULT_FORMAT = "mp3_44100_128"
FORMATS = {  # output_format -> content type (a safe subset of the documented formats)
    "mp3_22050_32": "audio/mpeg", "mp3_44100_64": "audio/mpeg", "mp3_44100_96": "audio/mpeg",
    "mp3_44100_128": "audio/mpeg", "mp3_44100_192": "audio/mpeg",
    "opus_48000_64": "audio/ogg", "opus_48000_128": "audio/ogg",
}
MAX_TEXT = 600            # Mira's lines are one to three sentences
RETRIES = 2               # extra attempts for temporary failures only
BACKOFF = (0.6, 1.8)
STICKY = {"auth": None, "invalid_voice": None, "invalid_model": None, "quota": 600}  # seconds; None = until restart
ROOT = Path(__file__).resolve().parent.parent

# Sample lines for the settings test button (server-side text; the browser only picks the preset name).
PREVIEW_LINES = {
    "neutral": "Good morning, darling. Did you sleep well?",
    "loving": "You're home. I was beginning to worry.",
    "suspicious": "Why were you in the basement?",
    "possessive": "You promised you wouldn't leave me.",
}


class VoiceError(Exception):
    def __init__(self, kind, status=None, detail=""):
        super().__init__(kind)
        self.kind, self.status, self.detail = kind, status, detail


def _flag(name, default=False):
    v = os.getenv(name)
    return default if v is None or v.strip() == "" else v.strip().lower() in ("1", "true", "yes", "on")


def config():
    """Current configuration, without the key itself."""
    fmt = os.getenv("ELEVENLABS_OUTPUT_FORMAT", "").strip() or DEFAULT_FORMAT
    return {
        "enabled": _flag("ELEVENLABS_ENABLED"),
        "has_key": bool(os.getenv("ELEVENLABS_API_KEY", "").strip()),
        "voice_id": os.getenv("ELEVENLABS_VOICE_ID", "").strip(),
        "model_id": os.getenv("ELEVENLABS_MODEL_ID", "").strip() or DEFAULT_MODEL,
        "output_format": fmt if fmt in FORMATS else DEFAULT_FORMAT,
        "speaker_boost": _flag("ELEVENLABS_SPEAKER_BOOST", True),
        "audio_tags": _flag("ELEVENLABS_AUDIO_TAGS"),
        "cache_dir": Path(os.getenv("VOICE_CACHE_DIR", "").strip() or ROOT / ".cache" / "voice"),
        "cache_max_bytes": int(float(os.getenv("VOICE_CACHE_MAX_MB", "200") or 200) * 1024 * 1024),
    }


def _key():
    return os.getenv("ELEVENLABS_API_KEY", "").strip()


def redact(text):
    """Remove the key (and anything key-shaped) from text that might be logged."""
    text = str(text)
    k = _key()
    if k:
        text = text.replace(k, "[redacted]")
    return re.sub(r"\bsk_[A-Za-z0-9]{8,}\b", "[redacted]", text)[:300]


# --------------------------------------------------------------------------- status
_blocked = {}  # kind -> time it was set (configuration errors are not retried)
_models = {"checked": None, "info": None}
_lock = threading.Lock()


def reset():
    """Forget sticky errors and the model check (tests; or after the developer changes .env and restarts)."""
    _blocked.clear()
    _models.update(checked=None, info=None)


def _sticky():
    now = time.time()
    for kind, since in list(_blocked.items()):
        ttl = STICKY.get(kind)
        if ttl is not None and now - since > ttl:
            del _blocked[kind]
    return next(iter(_blocked), None)


def status():
    """{"available": bool, "reason": str, "model_id", "output_format"}. No network call; never the key."""
    c = config()
    reason = ("disabled" if not c["enabled"] else "missing_key" if not c["has_key"] else
              "missing_voice" if not c["voice_id"] else _sticky() or "ok")
    return {"available": reason == "ok", "reason": reason, "model_id": c["model_id"] if c["enabled"] else None,
            "output_format": c["output_format"] if c["enabled"] else None}


# --------------------------------------------------------------------------- HTTP
def _request(method, path, body=None, timeout=20):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"xi-api-key": _key(), "Content-Type": "application/json",
                                          "Accept": "application/json" if body is None else "audio/*"})
    return urllib.request.urlopen(req, timeout=timeout)  # noqa: S310 (fixed https host)


def _classify(status_code, body):
    """Map a provider error to (kind, retry?)."""
    text = body.lower() if isinstance(body, str) else ""
    if status_code == 401 and ("quota" in text or "credit" in text):
        return "quota", False
    if status_code in (401, 403):
        return "auth", False
    if status_code == 402 or "quota_exceeded" in text or "insufficient" in text:
        return "quota", False
    if status_code == 404 or "voice_not_found" in text:
        return "invalid_voice", False
    if status_code in (400, 422):
        return ("invalid_model", False) if "model" in text else ("bad_request", False)
    if status_code == 429:
        return "rate_limited", True
    if status_code >= 500:
        return "provider_error", True
    return "provider_error", False


def model_info():
    """Capabilities of the configured model from GET /v1/models (checked once). Raises VoiceError if unusable."""
    c = config()
    with _lock:
        if _models["checked"] == c["model_id"]:
            return _models["info"]
    info = {"can_use_style": True, "can_use_speaker_boost": True, "max_chars": None, "checked": False}
    try:
        with _request("GET", "/v1/models", timeout=10) as r:
            models = json.loads(r.read().decode())
        m = next((m for m in models if m.get("model_id") == c["model_id"]), None)
        if not m or not m.get("can_do_text_to_speech", False):
            raise VoiceError("invalid_model", None, f"{c['model_id']} does not do text-to-speech for this account")
        info = {"can_use_style": bool(m.get("can_use_style", False)),
                "can_use_speaker_boost": bool(m.get("can_use_speaker_boost", False)),
                "max_chars": m.get("maximum_text_length_per_request"), "checked": True}
    except urllib.error.HTTPError as e:
        kind, _ = _classify(e.code, _read_error(e))
        if kind in ("auth", "quota"):
            raise VoiceError(kind, e.code)
        log.warning("voice: model check failed (HTTP %s); using defaults", e.code)
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        log.warning("voice: model check unavailable (%s); using defaults", type(e).__name__)
    with _lock:
        _models.update(checked=c["model_id"], info=info)
    return info


def _read_error(e):
    try:
        return e.read(2000).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return ""
    finally:
        e.close()


# --------------------------------------------------------------------------- text and settings
def speakable(text):
    """Her words only: stage directions in *asterisks* are dropped; nothing is added. Empty -> ''."""
    t = re.sub(r"\*[^*]{0,120}\*", " ", str(text or ""))
    t = re.sub(r"\s+", " ", t).strip()
    return t if re.search(r"[A-Za-z]", t) else ""


def request_body(text, preset, settings, info=None, cfg=None):
    """The exact JSON sent to ElevenLabs; only settings the model supports. Audio tags only where documented."""
    c, info = cfg or config(), info or {"can_use_style": True, "can_use_speaker_boost": True}
    vs = {"stability": settings["stability"], "similarity_boost": settings["similarity_boost"],
          "speed": settings["speed"]}
    if info.get("can_use_style"):
        vs["style"] = settings["style"]
    if info.get("can_use_speaker_boost"):
        vs["use_speaker_boost"] = c["speaker_boost"]
    tag = VP.PRESET_TAG.get(preset) if c["audio_tags"] and c["model_id"].startswith(VP.TAG_MODELS) else None
    if c["model_id"].startswith(VP.TAG_MODELS):  # v3 takes only a few stability values; snap to the nearest
        vs["stability"] = min((0.0, 0.5, 1.0), key=lambda s: abs(s - vs["stability"]))
    return {"text": f"{tag} {text}" if tag else text, "model_id": c["model_id"], "voice_settings": vs}


def cache_key(body, cfg=None):
    c = cfg or config()
    blob = json.dumps({"body": body, "voice": c["voice_id"], "format": c["output_format"]}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


# --------------------------------------------------------------------------- cache
def _cache_path(key, cfg):
    ext = "mp3" if FORMATS[cfg["output_format"]] == "audio/mpeg" else "ogg"
    return cfg["cache_dir"] / key[:2] / f"{key}.{ext}"


def _trim_cache(cfg):
    files = [p for p in cfg["cache_dir"].glob("*/*") if p.is_file() and not p.name.endswith(".part")]
    total = sum(p.stat().st_size for p in files)
    for p in sorted(files, key=lambda p: p.stat().st_mtime):
        if total <= cfg["cache_max_bytes"]:
            break
        total -= p.stat().st_size
        p.unlink(missing_ok=True)


def _looks_like_audio(first, content_type):
    if not content_type.startswith("audio/") and content_type != "application/octet-stream":
        return False
    if content_type == "audio/mpeg":
        return first[:3] == b"ID3" or (len(first) > 1 and first[0] == 0xFF and first[1] & 0xE0 == 0xE0)
    return len(first) > 0


_inflight = {}


def speak(text, preset, settings):
    """Audio for one approved line: (chunk iterator, content type, "hit"|"miss").

    Raises VoiceError(kind) before any audio is sent, so the caller can answer with a clean fallback."""
    st = status()
    if not st["available"]:
        raise VoiceError(st["reason"])
    text = speakable(text)
    if not text:
        raise VoiceError("empty")
    if len(text) > MAX_TEXT:
        raise VoiceError("too_long")
    cfg = config()
    try:
        info = model_info()
    except VoiceError as e:
        _blocked[e.kind] = time.time()
        log.warning("voice: %s", e.kind)
        raise
    if info.get("max_chars") and len(text) > info["max_chars"]:
        raise VoiceError("too_long")
    body = request_body(text, preset, settings, info, cfg)
    key = cache_key(body, cfg)
    path = _cache_path(key, cfg)
    ctype = FORMATS[cfg["output_format"]]
    with _lock:
        waiter = _inflight.get(key)
    if waiter:
        waiter.wait(30)  # the same line is already being generated: reuse it instead of paying twice
    if path.is_file():
        os.utime(path)
        return _file_chunks(path), ctype, "hit"
    with _lock:
        _inflight[key] = threading.Event()
    try:
        resp = _open_with_retries(cfg, body)
    except BaseException:
        _done(key)
        raise
    first = resp.read(2048)
    if not _looks_like_audio(first, (resp.headers.get("Content-Type") or "").split(";")[0].strip()):
        resp.close()
        _done(key)
        log.warning("voice: malformed audio from provider")
        raise VoiceError("malformed")
    return _stream_and_store(resp, first, path, key, cfg), ctype, "miss"


def _done(key):
    with _lock:
        ev = _inflight.pop(key, None)
    if ev:
        ev.set()


def _open_with_retries(cfg, body):
    path = f"/v1/text-to-speech/{urllib.request.quote(cfg['voice_id'], safe='')}/stream?output_format={cfg['output_format']}"
    for attempt in range(RETRIES + 1):
        try:
            return _request("POST", path, body, timeout=20)
        except urllib.error.HTTPError as e:
            detail = _read_error(e)
            kind, retry = _classify(e.code, detail)
            log.warning("voice: %s (HTTP %s) %s", kind, e.code, redact(detail))
            if kind in STICKY:
                _blocked[kind] = time.time()
            if not retry or attempt == RETRIES:
                raise VoiceError(kind, e.code)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            log.warning("voice: network (%s), attempt %d", type(e).__name__, attempt + 1)
            if attempt == RETRIES:
                raise VoiceError("network")
        time.sleep(BACKOFF[min(attempt, len(BACKOFF) - 1)])
    raise VoiceError("network")


def _file_chunks(path):
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            yield chunk


def _stream_and_store(resp, first, path, key, cfg):
    """Send audio as it arrives and keep a copy; an interrupted stream leaves no half file in the cache."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".part")
    complete = False
    try:
        with open(part, "wb") as out:
            out.write(first)
            yield first
            while chunk := resp.read(32768):
                out.write(chunk)
                yield chunk
        complete = True
    finally:
        resp.close()
        if complete:
            os.replace(part, path)
            _trim_cache(cfg)
        else:
            part.unlink(missing_ok=True)
        _done(key)
