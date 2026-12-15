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


def call_model(system, messages, max_output_tokens=300):
    """messages: [{"role": "user"|"assistant", "content": str}]. Returns text or None."""
    if provider() == "mock":
        return None
    try:
        from openai import OpenAI
        client = OpenAI(api_key=os.getenv("OPENAI_API_KEY", "").strip(), timeout=20)
        res = client.responses.create(model=model_name(), instructions=system, input=messages,
                                      max_output_tokens=max_output_tokens)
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
            "last_error": LAST_ERROR["message"]}
