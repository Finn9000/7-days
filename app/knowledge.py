"""Mira's knowledge ledger: what she witnessed, was told, or suspects.

Only the mansion engine writes "witnessed" and "suspects" entries, and only
when Mira could actually observe or infer the event. Anything missing from
the ledger is, for Mira, unknown.
"""

KINDS = ("witnessed", "told", "suspects")
MAX_PER_KIND = 12


def ledger(state):
    k = state.setdefault("knowledge", {})
    for kind in KINDS:
        k.setdefault(kind, [])
    return k


def add(state, kind, fact, tag=None):
    if kind not in KINDS:
        raise ValueError(f"unknown knowledge kind {kind}")
    entries = ledger(state)[kind]
    fact = str(fact).strip()[:220]
    if not fact or any(e["fact"] == fact for e in entries):
        return False
    clock = state.get("clock", {})
    entries.append({"fact": fact, "day": clock.get("day", 0), "phase": clock.get("phase", ""), "tag": tag})
    ledger(state)[kind] = entries[-MAX_PER_KIND:]
    return True


def has_tag(state, kind, tag, day=None):
    return any(e.get("tag") == tag and (day is None or e.get("day") == day) for e in ledger(state)[kind])


def witnessed_today(state, tag_prefix):
    day = state.get("clock", {}).get("day", 0)
    return [e for e in ledger(state)["witnessed"]
            if e.get("day") == day and str(e.get("tag") or "").startswith(tag_prefix)]


def prompt_block(state, told_memories=()):
    k = ledger(state)
    told = [e["fact"] for e in k["told"]] + [m for m in told_memories if m not in {e["fact"] for e in k["told"]}]

    def fmt(items):
        return "; ".join(items[-10:]) if items else "nothing"
    return (
        f"WITNESSED (you saw this yourself, you are certain): {fmt([e['fact'] for e in k['witnessed']])}.\n"
        f"TOLD (the player said this; it may or may not be true): {fmt(told)}.\n"
        f"SUSPECTS (you inferred this; you are NOT certain, so hint or probe, never state it as fact): "
        f"{fmt([e['fact'] for e in k['suspects']])}.\n"
        "UNKNOWN: anything not listed above. You did not see what the player did while you were elsewhere, "
        "you cannot read their thoughts, and you know nothing of the outside world's current events."
    )
