"""Mira's hidden emotional state.

Eight feelings, 0..100, that colour her tone, expression and willingness to open up.
They are not player statistics: the four relationship stats stay the only visible numbers.
Only validated game events move these values (see REACTIONS); each phase they drift back
toward a baseline that depends on the relationship, so moods pass but leave a trace.
"""
from typing import Dict

DIMS = ("happiness", "loneliness", "jealousy", "abandonment_fear",
        "frustration", "curiosity", "possessiveness", "calm")
DRIFT = 0.25  # share of the gap to baseline closed each phase

# Validated events -> feeling changes. Keys are relationship events (mansion.apply)
# and memory-only event types (events.record). Anything else changes nothing.
REACTIONS: Dict[str, Dict[str, int]] = {
    # dialogue intents
    "small_talk": {"loneliness": -2},
    "curious": {"curiosity": 3, "loneliness": -2},
    "kind": {"happiness": 5, "loneliness": -4, "frustration": -3},
    "affectionate": {"happiness": 7, "loneliness": -5, "possessiveness": 3},
    "honest": {"calm": 5, "happiness": 2},
    "apology": {"frustration": -8, "calm": 4},
    "promise_stay": {"abandonment_fear": -10, "happiness": 6, "possessiveness": 4},
    "promise_stay_doubted": {"abandonment_fear": -3, "frustration": 2, "possessiveness": 3},
    "ask_about_leaving": {"abandonment_fear": 8, "calm": -4},
    "refuse_stay": {"abandonment_fear": 10, "frustration": 6, "possessiveness": 5, "happiness": -6},
    "rude": {"happiness": -8, "frustration": 8, "loneliness": 3},
    "threat": {"frustration": 12, "calm": -10, "happiness": -8},
    "lie_detected": {"frustration": 10, "calm": -6},
    # gameplay events
    "share_tea": {"happiness": 5, "loneliness": -6, "calm": 4},
    "help_cook": {"happiness": 5, "loneliness": -5},
    "keep_company": {"happiness": 4, "loneliness": -8, "calm": 3},
    "search_witnessed": {"frustration": 4, "curiosity": 4, "calm": -4},
    "forbidden_room_witnessed": {"frustration": 8, "abandonment_fear": 4, "calm": -8},
    "tampering_suspected": {"calm": -5, "curiosity": 5},
    "escape_caught": {"abandonment_fear": 35, "frustration": 18, "possessiveness": 15, "happiness": -15, "calm": -15},
    "promise_broken": {"abandonment_fear": 12, "frustration": 10, "happiness": -8},
    "night_passes": {"loneliness": 2},
    "confide": {"calm": 5, "loneliness": -6, "happiness": 3},
    # memory-only events
    "comforted": {"calm": 6, "loneliness": -6, "happiness": 4},
    "avoided_question": {"frustration": 3, "curiosity": 3},
    "portrait_interest": {"curiosity": 2, "calm": -3},
    "rejected_affection": {"happiness": -5, "loneliness": 4, "jealousy": 3},
}

# How each feeling sounds when it is strong. Ordered by priority.
TONES = [
    ("abandonment_fear", 60, "You are frightened they will leave you. You cling, test them, and listen for lies."),
    ("frustration", 55, "You are hurt and short-tempered. Your sweetness is thin and your sentences are clipped."),
    ("possessiveness", 65, "You feel possessive. You want them close and remind them they are yours."),
    ("loneliness", 65, "You are lonely and want their company. You invite them to stay near you."),
    ("jealousy", 50, "You are jealous of anything that takes their attention from you."),
    ("happiness", 65, "You are happy and light. You tease and laugh easily."),
    ("calm", 65, "You are calm and at ease, and willing to speak of softer things."),
    ("curiosity", 70, "You are curious about them and ask follow-up questions."),
]

# Shown in the frontend as a subtle hint, never as numbers.
HINTS = {
    "abandonment_fear": "She keeps glancing at the door.",
    "frustration": "Her smile doesn't reach her eyes.",
    "possessiveness": "She stays a little too close.",
    "loneliness": "She seems to want company.",
    "jealousy": "She watches what holds your attention.",
    "happiness": "She is humming to herself.",
    "calm": "She seems at peace.",
    "curiosity": "She studies you with interest.",
}

# Expression used when a scripted line has no expression of its own.
EXPRESSION_FOR = {
    "abandonment_fear": "worried", "frustration": "cold_expression", "possessiveness": "possessive_smile",
    "loneliness": "sad", "jealousy": "jealous", "happiness": "smiling", "calm": "shy_smile", "curiosity": "curious",
}


def _clamp(v):
    return max(0, min(100, int(round(v))))


def baseline(rel):
    t = rel.get("trust", 40)
    a = rel.get("affection", 35)
    s = rel.get("suspicion", 15)
    o = rel.get("obsession", 25)
    return {
        "happiness": _clamp(35 + (a - 35) * 0.5),
        "loneliness": _clamp(55 - (a - 35) * 0.4),
        "jealousy": _clamp(10 + o * 0.2),
        "abandonment_fear": _clamp(20 + o * 0.3 + s * 0.2),
        "frustration": _clamp(5 + s * 0.3),
        "curiosity": 50,
        "possessiveness": _clamp(15 + o * 0.4),
        "calm": _clamp(45 + (t - 40) * 0.4 - s * 0.2),
    }


def initial(rel):
    return baseline(rel)


def ensure(state):
    if "emotion" not in state or not isinstance(state["emotion"], dict):
        state["emotion"] = initial(state.get("rel", {}))
    for d in DIMS:
        state["emotion"].setdefault(d, baseline(state.get("rel", {}))[d])
    return state["emotion"]


def react(state, event):
    """Apply a validated event's emotional effect. Unknown events change nothing."""
    effect = REACTIONS.get(event)
    if not effect:
        return {}
    emo = ensure(state)
    applied = {}
    for dim, delta in effect.items():
        new = _clamp(emo[dim] + delta)
        if new != emo[dim]:
            applied[dim] = new - emo[dim]
            emo[dim] = new
    return applied


def drift(state):
    """Called once per phase: feelings fade toward the relationship's baseline."""
    emo = ensure(state)
    base = baseline(state.get("rel", {}))
    for d in DIMS:
        emo[d] = _clamp(emo[d] + (base[d] - emo[d]) * DRIFT)


def dominant(state):
    """The strongest feeling past its threshold, or None when she is even-tempered."""
    emo = ensure(state)
    for dim, threshold, _ in TONES:
        if emo[dim] >= threshold:
            return dim
    return None


def tone(state):
    emo = ensure(state)
    lines = [text for dim, threshold, text in TONES if emo[dim] >= threshold][:2]
    return " ".join(lines) if lines else "You are even-tempered right now."


def hint(state):
    d = dominant(state)
    return HINTS.get(d) if d else None


def expression(state, default="neutral"):
    d = dominant(state)
    return EXPRESSION_FOR.get(d, default) if d else default


def upset(state):
    emo = ensure(state)
    return emo["frustration"] >= 45 or emo["abandonment_fear"] >= 55 or emo["loneliness"] >= 65


def secret_trust_shift(state):
    """How much more (or less) Trust she needs before confiding. Python decides; the model never sees numbers."""
    emo = ensure(state)
    shift = 0
    if emo["frustration"] >= 55 or emo["abandonment_fear"] >= 70:
        shift += 10
    elif emo["calm"] >= 60 and emo["happiness"] >= 55:
        shift -= 5
    return shift
