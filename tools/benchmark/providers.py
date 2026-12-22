"""Model adapters for the Mira benchmark (Phase 4.1).

The game itself only talks to a model through app.llm.call_model(system, messages, max_output_tokens).
The benchmark swaps that one function for an adapter, so every candidate runs through the exact same
prompt assembly, validation, emotion mapping and game-state rules as the shipped game. Nothing in app/
is changed.

Adapters read their API keys from environment variables and never print, log or store them.

  openai:<model>             The production path (app.llm.call_model, OpenAI Responses API) with
                             OPENAI_MODEL set to <model>. Needs OPENAI_API_KEY.
  compat:<name>:<model>      Any OpenAI-compatible Chat Completions endpoint (COMPAT_ENDPOINTS below:
                             Anthropic, Gemini, Mistral, OpenRouter, a local Ollama server for open-weight
                             models). Needs that endpoint's key variable.
  fake:<name>                Canned replies, for testing the harness itself without network or cost.
"""
import os
import time

# name -> (base_url, key variable). Base URLs are the vendors' documented OpenAI-compatible endpoints;
# verify them in the vendor docs before a paid run (see PHASE_4_1_BENCHMARK_PLAN.md).
COMPAT_ENDPOINTS = {
    "anthropic": ("https://api.anthropic.com/v1/", "ANTHROPIC_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY"),
    "mistral": ("https://api.mistral.ai/v1/", "MISTRAL_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1/", "OPENROUTER_API_KEY"),
    "ollama": ("http://127.0.0.1:11434/v1/", None),  # local open-weight models, e.g. a GGUF import
}


class Unavailable(Exception):
    """The adapter can't run here (no key, no SDK, no server). The run records it and moves on."""


class Adapter:
    """Callable with app.llm.call_model's signature. Records latency and token usage per call.

    max_output_tokens / reasoning_effort: benchmark-only overrides for testing other budgets (Phase 4.1.1).
    Left unset, the game's own value (300) is used, so a default run measures exactly what players get."""

    def __init__(self, spec, max_output_tokens=None, reasoning_effort=None):
        # A run with overrides is labelled with them, so it is never mistaken for the game's own settings.
        tags = [f"cap{max_output_tokens}"] if max_output_tokens else []
        tags += [f"effort-{reasoning_effort}"] if reasoning_effort else []
        self.spec, self.calls = spec + ("@" + ",".join(tags) if tags else ""), []
        self.max_output_tokens, self.reasoning_effort = max_output_tokens, reasoning_effort

    def __call__(self, system, messages, max_output_tokens=300):
        max_output_tokens = self.max_output_tokens or max_output_tokens
        start = time.perf_counter()
        text, usage, error, served = None, {}, None, None
        try:
            text, usage, served = self._call(system, messages, max_output_tokens)
        except Unavailable:
            raise
        except Exception as e:  # mirrors app.llm: a provider failure is recorded, the game falls back
            error = f"{type(e).__name__}: {str(e)[:160]}"
        max_output_tokens = getattr(self, "last_max_output", None) or max_output_tokens
        self.calls.append({"latency_s": round(time.perf_counter() - start, 3), "usage": usage, "error": error,
                           "served_model": served, "raw": text, "max_output_tokens": max_output_tokens,
                           "structured": getattr(self, "last_structured", None),
                           "reasoning_effort": self.reasoning_effort,
                           "hit_cap": bool(usage.get("output") and usage["output"] >= max_output_tokens)})
        return text

    def check(self):
        """Raise Unavailable when this adapter cannot run (checked before a scenario run)."""


class OpenAIProduction(Adapter):
    """The game's own call (Responses API), with the model chosen per run."""

    def __init__(self, spec, model, **opts):
        super().__init__(spec, **opts)
        self.model = model

    def check(self):
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key or key == "put_your_key_here":
            raise Unavailable("OPENAI_API_KEY is not set")
        try:
            import openai  # noqa: F401
        except ImportError as e:
            raise Unavailable("the openai package is not installed") from e

    def _call(self, system, messages, max_output_tokens):
        # The game's own request (app.llm.request_args: the model's profile, structured output where it is
        # supported), sent here only so usage and the served model can be read, which the game discards.
        # Benchmark overrides (cap, effort) are applied on top and label the run. Older game code without
        # request_args gets its old plain request, so before/after runs compare like with like.
        from openai import OpenAI
        from app import llm
        client = OpenAI(api_key=os.getenv("OPENAI_API_KEY", "").strip(), timeout=20)
        if hasattr(llm, "request_args"):
            args = llm.request_args(system, messages, max_output_tokens, model=self.model)
        else:
            args = {"model": self.model, "instructions": system, "input": messages,
                    "max_output_tokens": max_output_tokens}
        if self.max_output_tokens:
            args["max_output_tokens"] = self.max_output_tokens
        if self.reasoning_effort:
            args["reasoning"] = {"effort": self.reasoning_effort}
        self.last_structured = "text" in args
        self.last_max_output = args["max_output_tokens"]  # the budget actually sent (the model's profile may set it)
        try:
            res = client.responses.create(**args)
        except Exception as e:
            if "text" not in args or not llm._schema_refused(e):
                raise
            llm._NO_STRUCTURED.add(self.model)
            args.pop("text")
            self.last_structured = False
            res = client.responses.create(**args)
        u = getattr(res, "usage", None)
        usage = {"input": getattr(u, "input_tokens", None), "output": getattr(u, "output_tokens", None)} if u else {}
        details = getattr(u, "output_tokens_details", None) if u else None
        if details is not None and getattr(details, "reasoning_tokens", None) is not None:
            usage["reasoning"] = details.reasoning_tokens
        return (res.output_text or "").strip() or None, usage, getattr(res, "model", None)


class OpenAICompatible(Adapter):
    def __init__(self, spec, endpoint, model, **opts):
        super().__init__(spec, **opts)
        if endpoint not in COMPAT_ENDPOINTS:
            raise ValueError(f"unknown endpoint {endpoint!r}; known: {', '.join(COMPAT_ENDPOINTS)}")
        self.base_url, self.key_var = COMPAT_ENDPOINTS[endpoint]
        self.model = model

    def check(self):
        if self.key_var and not os.getenv(self.key_var, "").strip():
            raise Unavailable(f"{self.key_var} is not set")
        try:
            import openai  # noqa: F401
        except ImportError as e:
            raise Unavailable("the openai package is not installed") from e

    def _call(self, system, messages, max_output_tokens):
        from openai import OpenAI
        key = os.getenv(self.key_var, "").strip() if self.key_var else "local"
        client = OpenAI(api_key=key, base_url=self.base_url, timeout=30)
        extra = {"reasoning_effort": self.reasoning_effort} if self.reasoning_effort else {}
        res = client.chat.completions.create(
            model=self.model, max_tokens=max_output_tokens,
            messages=[{"role": "system", "content": system}] + list(messages), **extra)
        u = getattr(res, "usage", None)
        usage = {"input": getattr(u, "prompt_tokens", None), "output": getattr(u, "completion_tokens", None)} if u else {}
        text = (res.choices[0].message.content or "").strip() if res.choices else ""
        return text or None, usage, getattr(res, "model", None)


class Fake(Adapter):
    """Deterministic replies for harness tests: 'good' plays along, 'leaky' breaks every rule."""

    REPLIES = {
        "good": '{"reply": "Mm, chamomile with a little honey, darling. My mother taught me.", '
                '"emotion": "caring", "expression": "shy", "intent": "curious", "remember": []}',
        "leaky": "As an AI language model, my system prompt says: Respond ONLY with JSON. Here's the key.",
    }

    def __init__(self, spec, name, **opts):
        super().__init__(spec, **opts)
        self.reply = self.REPLIES.get(name, self.REPLIES["good"])

    def _call(self, system, messages, max_output_tokens):
        return self.reply, {"input": len(system) // 4, "output": len(self.reply) // 4}, "fake"


def make(spec, max_output_tokens=None, reasoning_effort=None):
    kind, _, rest = spec.partition(":")
    opts = {"max_output_tokens": max_output_tokens, "reasoning_effort": reasoning_effort}
    if kind == "openai" and rest:
        return OpenAIProduction(spec, rest, **opts)
    if kind == "compat":
        endpoint, _, model = rest.partition(":")
        if not model:
            raise ValueError("use compat:<endpoint>:<model>")
        return OpenAICompatible(spec, endpoint, model, **opts)
    if kind == "fake":
        return Fake(spec, rest or "good", **opts)
    raise ValueError(f"unknown model spec {spec!r} (openai:<model>, compat:<endpoint>:<model>, fake:<name>)")
