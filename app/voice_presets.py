"""How Mira sounds: one delivery preset per emotional decision (app/emotion_map.decide), as ElevenLabs settings.

The face and the voice come from the same decision: emotion_map.FACES gives each face its preset, so a happy
face can never be voiced as a threat. Presets are tuned for eleven_multilingual_v2-style settings, where a
lower stability gives a wider emotional range and style exaggerates the speaker's delivery. Models that don't
support style or speaker boost simply don't receive them (app/voice.py checks the model).

Consecutive lines move gently: each setting moves at most MAX_STEP toward the new preset, so her voice doesn't
lurch between lines. The chosen settings are stored on the line, so a replay sounds exactly the same.
"""

# preset: (stability, similarity_boost, style, speed, what it should sound like)
PRESETS = {
    "neutral": (0.55, 0.78, 0.15, 1.00, "calm, natural, conversational"),
    "happy": (0.42, 0.78, 0.35, 1.05, "light, warm, slightly energetic"),
    "playful": (0.36, 0.78, 0.45, 1.06, "teasing, lively"),
    "loving": (0.55, 0.82, 0.30, 0.95, "gentle, affectionate"),
    "shy": (0.60, 0.82, 0.20, 0.93, "soft, hesitant"),
    "sad": (0.62, 0.78, 0.25, 0.90, "quiet, subdued"),
    "disappointed": (0.70, 0.78, 0.15, 0.94, "restrained, emotionally distant"),
    "angry": (0.38, 0.78, 0.50, 1.03, "firm, tense"),
    "suspicious": (0.66, 0.82, 0.25, 0.95, "controlled, cautious"),
    "fearful": (0.36, 0.78, 0.35, 1.04, "unsteady, softer"),
    "possessive": (0.60, 0.86, 0.40, 0.93, "intimate, controlled, unsettling"),
    "obsessive": (0.72, 0.86, 0.45, 0.92, "calm but unnervingly intense"),
    "threatening": (0.76, 0.86, 0.40, 0.88, "low, deliberate, restrained"),
    "grieving": (0.46, 0.78, 0.40, 0.88, "soft, sorrowful"),
    "relieved": (0.52, 0.80, 0.25, 0.97, "warmer, more relaxed"),
}
# Line labels whose delivery differs from what the face alone suggests.
LABEL_PRESET = {"relief": "relieved", "caring": "loving"}
MAX_STEP = 0.15
SPEED_RANGE = (0.7, 1.2)  # documented limits for speed
# Expressive audio tags, only for models documented to understand them, and only if the developer turns
# them on (ELEVENLABS_AUDIO_TAGS=true). A tag shapes delivery; it never changes her words.
TAG_MODELS = ("eleven_v3",)
PRESET_TAG = {"threatening": "[whispers]", "sad": "[sighs]", "grieving": "[sighs]", "playful": "[laughs]"}


def preset_for(delivery, label=None):
    p = LABEL_PRESET.get(label) if label in LABEL_PRESET and delivery in ("shy", "loving", "neutral") else None
    p = p or delivery
    return p if p in PRESETS else "neutral"


def _step(old, new):
    if old is None:
        return new
    return round(old + max(-MAX_STEP, min(MAX_STEP, new - old)), 2)


def settings_for(state, delivery, label=None):
    """The preset and smoothed settings for a new line; remembers them for the next line."""
    preset = preset_for(delivery, label)
    stab, sim, style, speed, _ = PRESETS[preset]
    last = state.get("voice_last") or {}
    out = {"stability": _step(last.get("stability"), stab), "similarity_boost": _step(last.get("similarity_boost"), sim),
           "style": _step(last.get("style"), style),
           "speed": max(SPEED_RANGE[0], min(SPEED_RANGE[1], _step(last.get("speed"), speed)))}
    state["voice_last"] = dict(out)
    return {"preset": preset, "settings": out}
