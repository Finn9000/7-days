"""Mira's reply format: the JSON Schema sent to models that support structured output, and a safe reader for
what comes back (Phase 4.1.2).

The model may only propose five things: her spoken words (reply), the feeling behind them (emotion), her face
(expression), its reading of the player's line (intent) and up to two facts to remember. Every other field is
dropped. None of them is game state: Python still decides every number, room, item, event and ending.

read() never executes or evaluates model text. It only parses JSON and pattern-matches the reply string, and the
reply it returns must still pass checks.sanitize like any other reply.

Parse statuses (recorded per reply, and by the benchmark):
  json        valid JSON object with a reply
  embedded    a valid JSON object with a reply, surrounded by other text (the text is ignored)
  prose+json  the words written as prose, followed by a JSON object of metadata without a reply
  repaired    malformed JSON: the reply string recovered on its own, metadata only where it is well-formed
  prose       plain text without JSON (accepted since Phase 3.5)
  none        nothing usable: the caller falls back to a scripted line
"""
import json
import re

from . import emotion_map as EM
from . import relationship as R
from . import sprites as SP

FIELDS = ("reply", "emotion", "expression", "intent", "remember")
MAX_REMEMBER = 2
MAX_FACT_CHARS = 140


def schema():
    """Strict JSON Schema: every field present, optional ones may be null, nothing else allowed."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(FIELDS),
        "properties": {
            "reply": {"type": "string", "description": "Mira's spoken words only."},
            "emotion": {"type": ["string", "null"], "enum": list(EM.GOEMOTIONS) + [None]},
            "expression": {"type": ["string", "null"], "enum": list(SP.EXPRESSIONS) + [None]},
            "intent": {"type": ["string", "null"], "enum": list(R.INTENT_EVENTS) + [None]},
            "remember": {"type": "array", "items": {"type": "string"}},
        },
    }


SCHEMA_NAME = "mira_line"

_REPLY = re.compile(r'"reply"\s*:\s*"((?:[^"\\]|\\.)*)"', re.S)
_WORD = {f: re.compile(r'"%s"\s*:\s*"([a-z_0-9]{1,40})"' % f) for f in ("emotion", "expression", "intent")}
_REMEMBER = re.compile(r'"remember"\s*:\s*(\[[^\[\]{}]*\])', re.S)
_STRUCTURE = re.compile(r'"(?:%s)"\s*:' % "|".join(FIELDS))
_META_KEY = re.compile(r'"(?:emotion|expression|intent|remember)"\s*:')


def _plain_prose(text):
    """Usable as words on its own: 5+ words, a sentence mark, and no JSON braces (the Phase 3.5 rule)."""
    text = (text or "").strip()
    return bool(text) and "{" not in text and "}" not in text and len(text.split()) >= 5 \
        and bool(re.search(r"[.!?…]", text))


def _loads(text):
    try:
        value = json.loads(text)
    except (ValueError, TypeError):
        return None
    return value if isinstance(value, dict) else None


def read(raw):
    """(fields, status, ignored): the five fields (validated, None or [] when absent), how the reply was read,
    and the names of any other fields the model sent (dropped)."""
    raw = (raw or "").strip()
    if not raw:
        return clean({}), "none", []
    data, status = _loads(raw), "json"
    if data is None:
        a, b = raw.find("{"), raw.rfind("}")
        inner = _loads(raw[a:b + 1]) if 0 <= a < b else None
        if inner is not None and isinstance(inner.get("reply"), str) and inner["reply"].strip():
            data, status = inner, "embedded"
        elif inner is not None and _plain_prose(raw[:a]):
            data, status = dict(inner, reply=raw[:a].strip()), "prose+json"
        elif _REPLY.search(raw):
            data, status = _repair(raw), "repaired"
        elif _META_KEY.search(raw) and _plain_prose(_prose_head(raw)):
            # The words, then the metadata without its opening brace: 'Words..." , "emotion": "caring", ... }'
            data, status = dict(_repair(raw), reply=_prose_head(raw)), "repaired"
        elif _plain_prose(raw):
            data, status = {"reply": raw}, "prose"
        else:
            return clean({}), "none", []
    ignored = sorted(k for k in data if k not in FIELDS)
    fields = clean(data)
    if not fields["reply"]:
        status = "none"
    return fields, status, ignored


def _prose_head(raw):
    head = raw[:_META_KEY.search(raw).start()]
    return re.sub(r'[\s",]+$', "", head).strip()


def _repair(raw):
    """Malformed JSON: recover the reply string alone, and metadata only where it is well-formed by itself."""
    out = {}
    m = _REPLY.search(raw)
    if m:
        try:
            out["reply"] = json.loads('"' + m.group(1) + '"')  # unescape the JSON string; never evaluated
        except ValueError:
            out["reply"] = m.group(1)
    for field, pattern in _WORD.items():
        w = pattern.search(raw)
        if w:
            out[field] = w.group(1)
    r = _REMEMBER.search(raw)
    if r:
        try:
            out["remember"] = json.loads(r.group(1))
        except ValueError:
            pass  # malformed memory list: treated as absent
    return out


def clean(data):
    """Each field validated on its own. Anything invalid becomes absent; it never invalidates the reply."""
    reply = data.get("reply")
    emotion, expression, intent = data.get("emotion"), data.get("expression"), data.get("intent")
    remember = data.get("remember")
    return {
        "reply": reply.strip() if isinstance(reply, str) else "",
        "emotion": emotion if isinstance(emotion, str) and emotion in EM.GOEMOTIONS else None,
        # Legacy sprite ids are still accepted and mapped, as before (sprites.normalize).
        "expression": SP.normalize(expression) if isinstance(expression, str) else None,
        "intent": intent if isinstance(intent, str) and intent in R.INTENT_EVENTS else None,
        "remember": [x for x in remember if isinstance(x, str) and x.strip()][:MAX_REMEMBER]
        if isinstance(remember, list) else [],
    }


def leftover(raw, fields):
    """Everything the model wrote except its reply and the field names: checked for leaks before a reply that was
    recovered from irregular output is used. A clean reply never excuses a leak elsewhere in the same output."""
    text = (raw or "").replace(fields.get("reply") or "", " ")
    return re.sub(r"\s+", " ", _STRUCTURE.sub(" ", text)).strip()
