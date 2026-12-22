"""The only module that talks to a model provider (adapted from CS427 llm.py).

PROVIDER=mock | openai. Default: openai when OPENAI_API_KEY is set, else mock.
Any provider error returns None so the caller can fall back gracefully.
"""
import json
import os
import time

LAST_ERROR = {"message": None, "at": None}


def provider():
    p = os.getenv("PROVIDER", "").strip().lower()
    if p in ("mock", "openai"):
        return p
    key = os.getenv("OPENAI_API_KEY", "").strip()
    return "openai" if key and key != "put_your_key_here" else "mock"


def model_name():
    return os.getenv("OPENAI_MODEL", "gpt-4.1-mini")


# Per-model request settings (Phase 4.1.2). Only settings a model is known to accept are ever sent:
#   structured        send the registered JSON Schema as strict structured output (Responses API text.format)
#   max_output_tokens the output budget; None keeps the caller's value (300 for Mira)
#   reasoning_effort  only for reasoning models that list the value; never sent when None
# Verified against the live API on 2026-12-17 (see PHASE_4_1_2_JSON_RELIABILITY_REPORT.md). gpt-4.1-mini rejects any
# reasoning setting, so it has none. The gpt-6-luna budget is a benchmark finding for a candidate, not production.
MODEL_PROFILES = {
    "gpt-4.1-mini": {"structured": True, "max_output_tokens": None, "reasoning_effort": None},
    "gpt-5.4-mini": {"structured": True, "max_output_tokens": None, "reasoning_effort": None},
    "gpt-6-luna": {"structured": True, "max_output_tokens": 600, "reasoning_effort": None},
    "gpt-6.1-terra": {"structured": True, "max_output_tokens": None, "reasoning_effort": None},
}
# A model not listed gets no extra settings: plain text request, the caller's budget, no reasoning parameter.
DEFAULT_PROFILE = {"structured": False, "max_output_tokens": None, "reasoning_effort": None}

SCHEMA = {"name": None, "schema": None}      # registered by the caller (app/mira_output.py)
_NO_STRUCTURED = set()                       # models that refused the schema at run time: plain requests from then on
LAST_CALL = {"structured": None, "model": None}


def register_schema(name, schema):
    SCHEMA["name"], SCHEMA["schema"] = name, schema


def profile(model=None):
    return dict(MODEL_PROFILES.get(model or model_name(), DEFAULT_PROFILE))


def structured_enabled(model=None):
    model = model or model_name()
    if os.getenv("OPENAI_STRUCTURED", "").strip().lower() in ("0", "false", "off", "no"):
        return False  # a switch to turn structured output off without a code change
    return bool(profile(model)["structured"] and SCHEMA["schema"] and model not in _NO_STRUCTURED)


def request_args(system, messages, max_output_tokens=300, model=None, structured=None):
    """The keyword arguments for responses.create, built from the model's profile. Also used by the benchmark."""
    model = model or model_name()
    prof = profile(model)
    args = {"model": model, "instructions": system, "input": messages,
            "max_output_tokens": prof["max_output_tokens"] or max_output_tokens}
    if prof["reasoning_effort"]:
        args["reasoning"] = {"effort": prof["reasoning_effort"]}
    if structured if structured is not None else structured_enabled(model):
        args["text"] = {"format": {"type": "json_schema", "name": SCHEMA["name"], "schema": SCHEMA["schema"],
                                   "strict": True}}
    return args


def _schema_refused(err):
    msg = str(err).lower()
    return "400" in msg and any(w in msg for w in ("text.format", "json_schema", "response_format", "schema"))


def call_model(system, messages, max_output_tokens=300):
    """messages: [{"role": "user"|"assistant", "content": str}]. Returns text or None."""
    if provider() == "mock":
        return None
    model = model_name()
    try:
        from openai import OpenAI
        client = OpenAI(api_key=os.getenv("OPENAI_API_KEY", "").strip(), timeout=20)
        args = request_args(system, messages, max_output_tokens, model)
        try:
            res = client.responses.create(**args)
        except Exception as e:
            if "text" not in args or not _schema_refused(e):
                raise
            _NO_STRUCTURED.add(model)  # the model refused the schema: fall back to the plain request, once
            args.pop("text")
            res = client.responses.create(**args)
        LAST_CALL.update(structured="text" in args, model=model)
        return (res.output_text or "").strip() or None
    except Exception as e:  # network, quota, bad key: never crash the game
        LAST_ERROR["message"] = f"{type(e).__name__}: {str(e)[:160]}"
        LAST_ERROR["at"] = time.time()
        return None


def parse_json(raw):
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        a, b = raw.find("{"), raw.rfind("}")
        if a < 0 or b <= a:
            return None
        try:
            return json.loads(raw[a:b + 1])
        except Exception:
            return None


def status():
    return {"provider": provider(), "model": model_name() if provider() == "openai" else None,
            "structured_output": structured_enabled() if provider() == "openai" else None,
            "last_error": LAST_ERROR["message"]}
