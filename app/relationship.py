"""Mira's relationship engine.

Python is the only authority over these numbers. The LLM may label what the
player meant (an intent from INTENT_EVENTS), but the size of every change is
fixed here, clamped to 0..100, and damped when the same intent is repeated.
"""

STATS = ("trust", "affection", "suspicion", "obsession")
START = {"trust": 40, "affection": 35, "suspicion": 15, "obsession": 25}
DEVOTION_THRESHOLD = 80
# Mira can't love someone she doesn't trust: Affection gains stop at Trust + AFFECTION_LEAD,
# and gains above AFFECTION_SOFT_CAP are halved, so Affection no longer races ahead of Trust.
AFFECTION_LEAD = 15
AFFECTION_SOFT_CAP = 65

# Every change to Mira's feelings comes from one of these validated events.
EVENTS = {
    # --- dialogue intents (the LLM or the keyword classifier picks one) ---
    "neutral": {},
    "small_talk": {"affection": 1},
    "curious": {"trust": 1},
    "kind": {"trust": 2, "affection": 2},
    "affectionate": {"affection": 4, "trust": 1, "obsession": 2},
    "honest": {"trust": 4},
    "apology": {"trust": 3, "suspicion": -4},
    "promise_stay": {"trust": 4, "affection": 3, "suspicion": -3, "obsession": 3},
    "ask_about_leaving": {"trust": -2, "suspicion": 5},
    "refuse_stay": {"affection": -4, "suspicion": 8, "obsession": 4},
    "rude": {"trust": -5, "affection": -6, "suspicion": 2},
    "threat": {"trust": -10, "affection": -8, "suspicion": 10, "obsession": 3},
    "lie_detected": {"trust": -8, "suspicion": 8},
    # --- gameplay events (only the mansion engine raises these) ---
    "share_tea": {"affection": 3, "trust": 2},
    "help_cook": {"trust": 3, "affection": 2},
    "keep_company": {"affection": 2, "trust": 1, "obsession": 1},
    "search_witnessed": {"trust": -3, "suspicion": 7},
    "forbidden_room_witnessed": {"trust": -8, "suspicion": 14, "obsession": 3},
    "tampering_suspected": {"suspicion": 6},
    "escape_caught": {"trust": -30, "affection": -10, "suspicion": 35, "obsession": 12},
    "garden_secret_witnessed": {"trust": -1, "suspicion": 4},  # she saw them study the moon-flower bed
    # --- promise tracking (Python maps these; the model can never return them) ---
    "promise_broken": {"trust": -5, "obsession": 4},
    "confide": {"trust": 2, "affection": 1},  # she opened up about her past (an unlocked conversation)
    "promise_stay_doubted": {"trust": 1, "affection": 2, "suspicion": -1, "obsession": 3},
    "night_passes": {"obsession": 2, "suspicion": -2},
}

# Intents the model is allowed to return. Gameplay events are never accepted from it.
INTENT_EVENTS = (
    "neutral", "small_talk", "curious", "kind", "affectionate", "honest", "apology",
    "promise_stay", "ask_about_leaving", "refuse_stay", "rude", "threat",
)
POSITIVE_REPEATABLE = {"small_talk", "curious", "kind", "affectionate", "honest", "apology", "promise_stay",
                       "share_tea", "help_cook", "keep_company", "promise_stay_doubted", "confide"}


def new_relationship():
    return dict(START)


def clamp(v):
    return max(0, min(100, int(round(v))))


def apply_event(rel, event, recent_events=None):
    """Apply a validated event. Returns the change that was actually applied.

    - Unknown events change nothing.
    - The same positive event used again within the last 4 turns gives half,
      then nothing: Mira notices flattery on repeat.
    - High suspicion halves positive trust/affection gains.
    - Affection gains are halved above 65 and can't push Affection past Trust + 15.
    """
    base = EVENTS.get(event)
    if base is None:
        return {}
    recent_events = list(recent_events or [])[-4:]
    factor = 1.0
    if event in POSITIVE_REPEATABLE:
        repeats = recent_events.count(event)
        factor = 1.0 if repeats == 0 else 0.5 if repeats == 1 else 0.0
    applied = {}
    for stat, delta in base.items():
        d = delta * factor if delta > 0 else delta
        if delta > 0 and stat in ("trust", "affection") and rel["suspicion"] >= 60:
            d *= 0.5
        if delta > 0 and stat == "affection":
            if rel["affection"] >= AFFECTION_SOFT_CAP:
                d *= 0.5
            d = max(0, min(d, rel["trust"] + AFFECTION_LEAD - rel["affection"]))
        new = clamp(rel[stat] + d)
        if new != rel[stat]:
            applied[stat] = new - rel[stat]
            rel[stat] = new
    # At very high obsession, rejection also wounds trust.
    if event == "refuse_stay" and rel["obsession"] >= 70:
        before = rel["trust"]
        rel["trust"] = clamp(rel["trust"] - 4)
        if rel["trust"] != before:
            applied["trust"] = applied.get("trust", 0) + rel["trust"] - before
    return applied


def level(rel):
    """Relationship level that shapes how Mira behaves in dialogue."""
    t, a, s = rel["trust"], rel["affection"], rel["suspicion"]
    if t < 20:
        return "hostile"
    if s >= 60:
        return "wary"
    if t >= DEVOTION_THRESHOLD and a >= DEVOTION_THRESHOLD:
        return "devoted"
    if t < 40:
        return "guarded"
    if t < 60 or a < 60:
        return "warming"
    return "close"


LEVEL_BEHAVIOR = {
    "hostile": "Your patience is gone. Sweetness is a thin mask over cold menace; you speak in short, clipped threats and watch every move.",
    "wary": "You suspect the player is planning something. You are syrupy-sweet on the surface but interrogate, test, and hint that you are watching.",
    "guarded": "You are playful and teasing but keep the player at arm's length. You change the subject when asked about leaving.",
    "warming": "You are openly fond of the player, a little clingy, and starting to relax. Occasional possessive remarks slip out.",
    "close": "You are affectionate and vulnerable, share small pieces of your past, and let your guard down. Possessiveness shows when leaving is mentioned.",
    "devoted": "You adore the player completely and trust them. You speak tenderly, but the idea of losing them is unbearable to you.",
}


def mood_label(rel):
    lv = level(rel)
    return {
        "hostile": "Cold and dangerous",
        "wary": "Watching you closely",
        "guarded": "Curious, but guarded",
        "warming": "Fond of you",
        "close": "Relaxed and affectionate",
        "devoted": "Devoted to you",
    }[lv]


def devotion_met(rel):
    return rel["trust"] >= DEVOTION_THRESHOLD and rel["affection"] >= DEVOTION_THRESHOLD
