"""Mira's daily life: how her feelings and recent events bend the base schedule,
and which shared activities open up new conversations.

Pure Python over the saved state. The mansion engine calls these; nothing here is
reachable from model output.
"""
from . import emotion as E
from . import events as EV

AVOID_TICKS = 3            # a quarrel keeps her away for about one phase
AVOID_FRUSTRATION = 40     # ...but only if she is actually hurt (a calm Mira shrugs off one remark)
CONFLICT_EVENTS = ("rejected_affection", "threatened", "lie_caught")
SUSPICION_ROOM_EVENTS = ("tampering_suspected", "caught_searching")


def _emo(state):
    return state.get("emotion") or E.baseline(state.get("rel", {}))


# --------------------------------------------------------------------------- schedule
def mood_activity(state, act):
    """An activity chosen by mood and recent events, or None to use the regular schedule.

    `act` is mansion.activity's constructor, passed in to keep this module free of engine imports.
    Called after the fixed story overrides (prologue, judgment, the day after a caught escape)
    and after high-suspicion following, which always take priority.
    """
    c, rel = state["clock"], state["rel"]
    ph, s = c["phase"], rel["suspicion"]
    emo = _emo(state)
    flags = state.get("flags", {})

    # A recent quarrel: she shuts herself away instead of watching you.
    if ph != "night" and c["total_ticks"] < flags.get("avoid_until", -1):
        return act("sulking", "shut away in her chamber, upset with you", "mira_chamber", 0.35, away=True)
    # Afraid of being left, or caught you at the gate a night ago: she cannot sleep and walks the halls.
    if ph == "night" and (emo["abandonment_fear"] >= 70 or _recent(state, "escape_caught", days=1)):
        return act("pacing", "pacing the halls, unable to sleep", "hallway", 0.8)
    # Something was disturbed: the next afternoon she inspects that room herself.
    if ph == "afternoon" and s >= 40:
        recent = _recent_room_suspicion(state)
        if recent:
            room_id, name = recent
            return act("inspecting", f"checking the {name} for anything out of place", room_id, 0.7)
    # Lonely: she comes looking for you rather than waiting to be found.
    if ph in ("afternoon", "evening") and emo["loneliness"] >= 65 and s < 55:
        return act("seeking", "looking for you, wanting company", "with_player", 0.55)
    return None


def _recent(state, etype, days):
    today = state["clock"]["day"]
    return any(e["type"] == etype and e["day"] >= today - days for e in state.get("events", []))


def _recent_room_suspicion(state):
    today = state["clock"]["day"]
    for e in reversed(state.get("events", [])):
        if e["type"] in SUSPICION_ROOM_EVENTS and e.get("room") and e["day"] >= today - 1 \
                and (e["day"] < today or e["phase"] == "morning"):
            return e["room"], e.get("target") or e["room"].replace("_", " ")
    return None


def peaceful_afternoon(state):
    """Calm and happy with enough trust, she spends the afternoon in her moon garden."""
    emo = _emo(state)
    return state["rel"]["trust"] >= 55 and emo["calm"] >= 60 and emo["happiness"] >= 55


def note_conflict(state):
    """After a quarrel that really hurt her, she avoids the player for about a phase."""
    if _emo(state)["frustration"] >= AVOID_FRUSTRATION:
        flags = state["flags"]
        flags["avoid_until"] = state["clock"]["total_ticks"] + AVOID_TICKS
        flags["avoid_pending_reconcile"] = True


# --------------------------------------------------------------------------- unlockable conversations
# Shared activities open personal questions. Each is asked once per playthrough, only when
# she is in the right activity and in a mood to open up.
CONFIDES = {
    "ask_tea_memory": {
        "text": "\"Where did you learn to make tea like this?\"", "activity": "tea", "unlock": "tea_memory",
        "topic": "tea",
        "context": ("The player asked where you learned to make tea. Tell them, briefly and wistfully, that your mother "
                    "grew chamomile in the moon garden and said it keeps bad dreams away, and that it never worked for you."),
        "line": "My mother grew chamomile in the moon garden. She said it keeps bad dreams away... It never worked for me. Maybe it will for you.",
        "memory": "You told them about your mother's chamomile in the moon garden.",
    },
    "ask_childhood_dish": {
        "text": "Ask what she loved to eat as a child.", "activity": "cooking", "unlock": "childhood_dish",
        "topic": "cooked",
        "context": ("The player asked what you loved to eat as a child. Answer softly: plum dumplings, which someone used to "
                    "make for you long ago. You have never managed to get them right. Do not say who."),
        "line": "Plum dumplings. Someone used to make them for me, a long time ago. I've never once got them right.",
        "memory": "You told them about the plum dumplings someone used to make for you.",
    },
    "ask_book": {
        "text": "\"What are you reading?\"", "activity": "reading", "unlock": "ask_book",
        "topic": "past",
        "context": ("The player asked what you are reading. It is a fairy tale about a girl who keeps a songbird in a golden "
                    "cage because she is afraid it will fly away, and it stops singing. You don't like the ending."),
        "line": "A fairy tale. A girl keeps a songbird in a golden cage, because she's afraid it will fly away. It stops singing. ...I don't like how it ends.",
        "memory": "You told them about the fairy tale of the caged songbird.",
    },
    "ask_window": {
        "text": "\"What do you watch for out there?\"", "activity": "window", "unlock": "ask_window",
        "topic": "guest",
        "context": ("The player asked what you watch for from the window. Admit that people used to come up the road once, "
                    "then stopped coming, and that you still look out of habit. Do not explain further."),
        "line": "The road. People used to come up that road, once. Then they stopped. I still look... out of habit.",
        "memory": "You told them you still watch the road where people used to come.",
    },
}
UNLOCK_BY_SHARED = {"tea": ("tea_memory", 2), "cooking": ("childhood_dish", 1),
                    "reading": ("ask_book", 1), "window": ("ask_window", 1)}


def note_shared(state, target):
    """Shared time unlocks a personal question about that activity (tea needs two cups together)."""
    if target not in UNLOCK_BY_SHARED:
        return None
    key, needed = UNLOCK_BY_SHARED[target]
    done = sum(e.get("count", 1) for e in state.get("events", [])
               if e["type"] == "shared_activity" and e.get("target") == target)
    unlocked = state["flags"].setdefault("unlocked", [])
    if done >= needed and key not in unlocked:
        unlocked.append(key)
        return key
    return None


def confide_available(state, choice_id, activity_id):
    c = CONFIDES[choice_id]
    flags = state.get("flags", {})
    return (c["activity"] == activity_id and c["unlock"] in flags.get("unlocked", [])
            and choice_id not in flags.get("confided", [])
            and not E.upset(state) and E.secret_trust_shift(state) <= 0)


def note_confided(state, choice_id):
    c = CONFIDES[choice_id]
    state["flags"].setdefault("confided", []).append(choice_id)
    EV.record(state, "confided", "witnessed", target=c["topic"], action=c["text"], reaction=c["memory"])
