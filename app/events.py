"""Mira's structured memory of significant events.

These are Mira's own memories, so an event is recorded only when she could know it:
she witnessed it, the player told her, or she suspects it from evidence. Things the
player does unseen are never recorded here.

Only deterministic Python (the mansion engine and the game service) calls `record`,
after an action has been validated. Model output never creates, edits or resolves an event.
"""
from typing import Optional

from . import emotion

SOURCES = ("witnessed", "told", "suspected")
CERTAINTY = {"witnessed": 3, "told": 1, "suspected": 2}  # witnessed beats suspected beats told
MAX_EVENTS = 60
KEEP_SIGNIFICANCE = 4  # events this important are never trimmed

# type -> (significance 1..5, topics, how Mira remembers it)
TYPES = {
    "ultimatum": (4, ("leave", "seven_days", "promise"), "You gave them seven days to prove their love."),
    "promise_made": (5, ("promise", "leave", "stay"), "They promised to stay with you."),
    "promise_broken": (5, ("promise", "leave", "trust", "gate"), "They broke their promise to stay. You caught them trying to leave."),
    "promise_kept": (4, ("promise", "stay"), "They kept their promise to stay."),
    "comforted": (3, ("comfort", "trust"), "They comforted you when you were upset."),
    "avoided_question": (2, ("trust", "questions"), "They dodged your questions."),
    "portrait_interest": (3, ("portrait", "guest", "past"), "They asked about the man in the family portrait."),
    "forbidden_room": (4, ("trust", "rooms", "{target}"), "They tried to get into the {target}."),
    "caught_searching": (3, ("trust", "rooms", "{target}"), "You caught them searching the {target}."),
    "tampering_suspected": (2, ("trust", "rooms", "{target}"), "Things in the {target} were disturbed. You think it was them."),
    "shared_activity": (2, ("company", "{target}"), "They {target} with you."),
    "rejected_affection": (3, ("love", "stay"), "They pushed your affection away."),
    "threatened": (4, ("trust", "threat"), "They threatened you."),
    "apologized": (2, ("trust", "comfort"), "They apologised to you."),
    "lie_caught": (4, ("trust", "lies"), "They lied to your face about something you saw yourself."),
    "confided": (3, ("past", "{target}"), "You opened up to them about your past."),
    "garden_secret_noticed": (3, ("garden", "guest", "past"), "They looked closely at the moon-flower bed you never let anyone touch."),
    "fountain_read": (2, ("garden", "guest", "past"), "They read the inscription on the old fountain."),
    "escape_caught": (5, ("leave", "gate", "trust", "escape"), "You caught them at the front gate trying to escape."),
}
SHARED_PHRASES = {"tea": "shared tea", "cooking": "cooked", "company": "sat quietly",
                  "reading": "read together", "window": "watched the moon",
                  "garden": "tended the roses"}
# Repeatable kinds: one record per day and target, with a running count.
COUNTED = {"shared_activity", "rejected_affection", "avoided_question", "apologized", "comforted",
           "caught_searching", "forbidden_room", "tampering_suspected", "portrait_interest", "threatened", "lie_caught",
           "garden_secret_noticed", "fountain_read"}


def _events(state):
    return state.setdefault("events", [])


def _next_id(state):
    return max((e["id"] for e in _events(state)), default=0) + 1


def record(state, etype, source, *, target: Optional[str] = None, action: str = "", reaction: str = "",
           room: Optional[str] = None, status: Optional[str] = None, ref: Optional[int] = None, react=True):
    """Record (or reinforce) one event Mira knows about. Returns the event, or None if invalid."""
    if etype not in TYPES or source not in SOURCES:
        return None
    clock = state.get("clock", {})
    day, phase = clock.get("day", 0), clock.get("phase", "")
    target = str(target)[:40] if target else None
    if etype in COUNTED:
        for e in _events(state):
            if e["type"] == etype and e["day"] == day and e.get("target") == target:
                e["count"] = e.get("count", 1) + 1
                if CERTAINTY[source] > CERTAINTY[e["source"]]:
                    e["source"] = source  # certainty can only rise: a suspicion she later sees becomes witnessed
                _feel(state, etype, react)
                return e
    significance, topics, _ = TYPES[etype]
    topics = [t.replace("{target}", target or "") for t in topics if t.replace("{target}", target or "")]
    event = {
        "id": _next_id(state), "type": etype, "day": day, "phase": phase,
        "room": room or state.get("room"), "target": target,
        "action": str(action)[:160], "reaction": str(reaction)[:160],
        "significance": significance, "source": source, "topics": topics,
        "status": status, "ref": ref, "count": 1,
    }
    _events(state).append(event)
    _trim(state)
    _feel(state, etype, react)
    return event


def _feel(state, etype, react):
    # Relationship events already moved her feelings in mansion.apply; only memory-only types react here.
    from . import relationship as R
    if react and etype not in R.EVENTS:
        emotion.react(state, etype)


def _trim(state):
    events = _events(state)
    while len(events) > MAX_EVENTS:
        droppable = [e for e in events if e["significance"] < KEEP_SIGNIFICANCE and e.get("status") != "open"]
        if not droppable:
            break
        victim = min(droppable, key=lambda e: (e["significance"], e["id"]))
        events.remove(victim)


# --------------------------------------------------------------------------- promises
def open_promise(state):
    return next((e for e in reversed(_events(state)) if e["type"] == "promise_made" and e.get("status") == "open"), None)


def broken_promises(state):
    return [e for e in _events(state) if e["type"] == "promise_made" and e.get("status") == "broken"]


def make_promise(state, action):
    """The player promised to stay. Repeating an open promise reinforces it instead of stacking."""
    current = open_promise(state)
    if current:
        current["count"] = current.get("count", 1) + 1
        return current
    earlier = broken_promises(state)
    return record(state, "promise_made", "told", action=action, status="open",
                  ref=earlier[-1]["id"] if earlier else None, react=False)


def break_promises(state, how):
    """Mark every open promise broken (a terminal state). Returns the promise_broken event, or None."""
    broken = [e for e in _events(state) if e["type"] == "promise_made" and e.get("status") == "open"]
    if not broken:
        return None
    for e in broken:
        e["status"] = "broken"
    return record(state, "promise_broken", "witnessed", action=how, ref=broken[-1]["id"], react=False)


def keep_promises(state):
    kept = [e for e in _events(state) if e["type"] == "promise_made" and e.get("status") == "open"]
    for e in kept:
        e["status"] = "kept"
    if kept:
        record(state, "promise_kept", "witnessed", ref=kept[-1]["id"], react=False)


def count(state, etype):
    return sum(e.get("count", 1) for e in _events(state) if e["type"] == etype)


# --------------------------------------------------------------------------- reading
def describe(event):
    _, _, text = TYPES[event["type"]]
    target = event.get("target") or ""
    if event["type"] == "shared_activity":
        target = SHARED_PHRASES.get(target, target)
    text = text.replace("{target}", target)
    if event["type"] == "confided" and event.get("reaction"):
        text = event["reaction"]
    if event["type"] == "promise_made":
        text = {"broken": "They promised to stay with you, and broke that promise.",
                "kept": "They promised to stay with you, and kept it."}.get(event.get("status"), text)
    how = {"witnessed": "you saw this", "told": "they told you", "suspected": "you only suspect this; you did not see it"}[event["source"]]
    times = f", {event['count']} times" if event.get("count", 1) > 1 else ""
    return f"Day {event['day']} {event['phase']}: {text} ({how}{times})"


def for_view(state, limit=10):
    """Most significant recent memories, for the 'Her mind' panel."""
    ranked = sorted(_events(state), key=lambda e: (e["significance"], e["id"]), reverse=True)[:limit]
    return [{"id": e["id"], "type": e["type"], "day": e["day"], "phase": e["phase"], "source": e["source"],
             "status": e.get("status"), "text": describe(e)} for e in sorted(ranked, key=lambda e: e["id"])]


# --------------------------------------------------------------------------- migration
PHASE_ORDER = ["morning", "afternoon", "evening", "night"]
_TAG_TYPES = [("caught:escape", "escape_caught"), ("caught:search:", "caught_searching"),
              ("caught:forbidden:", "forbidden_room"), ("ultimatum", "ultimatum")]


def backfill_from_knowledge(state):
    """Rebuild events for a version 1 save from what Mira already knew (her knowledge ledger)."""
    from .mansion import ROOMS  # local import avoids a cycle
    k = state.get("knowledge") or {}
    clock = dict(state.get("clock", {}))
    entries = []
    for kind, source in (("witnessed", "witnessed"), ("suspects", "suspected"), ("told", "told")):
        for i, e in enumerate(k.get(kind, [])):
            phase = PHASE_ORDER.index(e.get("phase")) if e.get("phase") in PHASE_ORDER else -1
            entries.append(((e.get("day", 0), phase, i), source, e))
    for key, source, e in sorted(entries, key=lambda x: x[0]):
        day = key[0]
        tag, fact = str(e.get("tag") or ""), str(e.get("fact") or "")
        state["clock"] = {**clock, "day": day, "phase": e.get("phase", "")}
        etype, target = None, None
        for prefix, kind in _TAG_TYPES:
            if tag.startswith(prefix):
                etype = kind
                room = tag[len(prefix):] if prefix.endswith(":") else None
                target = ROOMS[room]["name"].lower() if room in ROOMS else None
                break
        if tag.startswith("tamper:"):
            room = tag.split(":", 1)[1]
            etype, target = "tampering_suspected", ROOMS[room]["name"].lower() if room in ROOMS else None
        if etype == "escape_caught":
            break_promises(state, "Caught at the front gate.")
        if etype:
            record(state, etype, source, target=target, react=False)
        elif source == "told" and ("promised to stay" in fact.lower() or "would stay" in fact.lower()):
            make_promise(state, fact)
    state["clock"] = clock
