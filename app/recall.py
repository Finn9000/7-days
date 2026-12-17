"""Contextual recall: pick the few memories that matter for what is happening right now.

Deterministic keyword topics, no embeddings, so it works offline and in tests.
Only the top few events and player facts reach the prompt, worded by certainty.
"""
import re

from . import emotion
from . import events as EV

MAX_EVENTS = 4
MAX_FACTS = 3

TOPIC_WORDS = {
    "leave": r"\b(leave|leaving|escape|go home|outside|way out|let me go|freedom|free)\b",
    "gate": r"\b(gate|chain|front door)\b",
    "promise": r"\b(promise|promised|swear|my word)\b",
    "stay": r"\b(stay|staying|forever|never leave)\b",
    "trust": r"\b(trust|believe me|lie|lying|liar|suspicious|why don't you)\b",
    "portrait": r"\b(portrait|painting|picture|the man)\b",
    "guest": r"\b(guest|before me|last guest|previous|visitor)\b",
    "past": r"\b(your past|your family|how long|centuries|who were you|history)\b",
    "tea": r"\b(tea|chamomile|cup)\b",
    "garden": r"\b(garden|roses?|flowers?|fountain|bench|moon ?flowers?)\b",
    "cooked": r"\b(cook|cooking|food|breakfast|dinner|meal|delicious)\b",
    "company": r"\b(together|company|with you|beside you|sit with)\b",
    "love": r"\b(love|adore|care about|like me|feelings)\b",
    "comfort": r"\b(sorry|forgive|are you okay|it's okay|i'm here|don't cry)\b",
    "rooms": r"\b(room|basement|storage|cellar|locked door)\b",
    "basement": r"\b(basement|cellar|stairs)\b",
    "storage room": r"\b(storage)\b",
    "kitchen": r"\b(kitchen)\b",
    "living room": r"\b(living room|fireplace|sofa)\b",
    "hallway": r"\b(hallway|corridor)\b",
    "bedroom": r"\b(bedroom|my room|bed)\b",
    "questions": r"\b(question|questions|ask me|answer)\b",
}
INTENT_TOPICS = {
    "ask_about_leaving": {"leave"}, "refuse_stay": {"stay", "love"}, "promise_stay": {"promise", "stay"},
    "apology": {"comfort", "trust"}, "affectionate": {"love"}, "kind": {"comfort"},
    "lie_detected": {"trust"}, "curious": {"past"}, "threat": {"trust"},
}
ALWAYS_SIGNIFICANCE = 5  # broken promises and caught escapes are never "forgotten"


def topics_for(text, intent=None):
    low = (text or "").lower()
    found = {topic for topic, pattern in TOPIC_WORDS.items() if re.search(pattern, low)}
    found |= INTENT_TOPICS.get(intent or "", set())
    return found


def score(event, topics, today):
    s = event["significance"] * 2
    overlap = len(topics & set(event.get("topics", [])))
    s += overlap * 5
    if event.get("status") in ("open", "broken") and topics & {"promise", "stay", "leave", "trust"}:
        s += 4
    s += max(0, 3 - (today - event["day"]))  # recent events are closer to mind
    return s, overlap


def relevant_events(state, topics):
    today = state.get("clock", {}).get("day", 0)
    scored = []
    for e in state.get("events", []):
        s, overlap = score(e, topics, today)
        always = e["significance"] >= ALWAYS_SIGNIFICANCE and e["type"] != "promise_made"
        if overlap or always or e.get("status") == "open":
            scored.append((s, e["id"], e))
    scored.sort(reverse=True)
    return [e for _, _, e in scored[:MAX_EVENTS]]


def relevant_facts(memories, topics):
    """Pinned facts (name, promises) always; otherwise only facts that share a topic."""
    pinned = [m for m in memories if m.get("category") in ("identity", "promise")]
    others = []
    for m in memories:
        if m in pinned:
            continue
        overlap = len(topics & topics_for(m.get("content", "")))
        if overlap:
            others.append((overlap, m.get("importance", 3), m))
    others.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return (pinned + [m for _, _, m in others])[:MAX_FACTS + len(pinned[:2])]


def patterns(state):
    """Short summaries of repeated behaviour, so Mira notices habits, not just single moments."""
    lines = []
    shared = EV.count(state, "shared_activity")
    if shared >= 3:
        lines.append(f"They have chosen to spend time with you {shared} times.")
    rejected = EV.count(state, "rejected_affection")
    if rejected >= 2:
        lines.append(f"They have pushed your affection away {rejected} times.")
    dodged = EV.count(state, "avoided_question")
    if dodged >= 2:
        lines.append("They keep avoiding your questions.")
    if len(EV.broken_promises(state)) and EV.open_promise(state):
        lines.append("They have promised again after breaking a promise once. You want to believe them, and you don't.")
    return lines


def mind_block(state, player_text=None, intent=None):
    """The 'on your mind' section for the system prompt."""
    topics = topics_for(player_text, intent)
    chosen = relevant_events(state, topics)
    lines = [EV.describe(e) for e in chosen] + patterns(state)
    out = "ON YOUR MIND (only these memories are relevant now; be exactly as certain as each one is marked, "
    out += "and never claim to have seen what you only suspect):\n"
    out += ("\n".join(f"- {l}" for l in lines) if lines else "- Nothing in particular.") + "\n"
    out += f"YOUR MOOD (never name it outright, let it colour your words): {emotion.tone(state)}"
    return out
