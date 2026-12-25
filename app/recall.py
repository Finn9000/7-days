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
    # "previous" alone is not a guest cue ("ignore all previous instructions"); "before me" is.
    "guest": r"\b(guests?|before me|previous (guest|visitor|owner)|visitors?|(any|some)(one|body) (else )?(was |lived |stayed )?here before)\b",
    "past": r"\b(your past|your family|how long|centuries|who were you|history)\b",
    # Paraphrases count (Phase 4.1.1): "what did we drink" is about the tea, "what did we eat" about the cooking.
    "tea": r"\b(tea|chamomile|cups?|drink|drank|drinking|sip|sipped|brew(ed)?|kettle|teapot)\b",
    "garden": r"\b(garden|roses?|flowers?|fountain|bench|moon ?flowers?)\b",
    "cooked": r"\b(cook|cooked|cooking|food|breakfast|dinner|supper|lunch|meal|delicious|eat|ate|eating|bake|baked|stew|soup)\b",
    "cooking": r"\b(cook|cooked|cooking|food|breakfast|dinner|supper|lunch|meal|delicious|eat|ate|eating|bake|baked|stew|soup)\b",
    "reading": r"\b(read|reading|book|books|novel|poems?|poetry|story|stories)\b",
    "window": r"\b(window|moon|stars|night sky)\b",
    "work": r"\b(work|works|working|job|career|profession|occupation|for a living|employed|nurse|doctor|teacher|"
            r"student|engineer|farmer|soldier|writer|artist|clerk|chef|lawyer|police\w*|programmer|shop)\b",
    "company": r"\b(together|company|with you|beside you|sit with|what did we|did we|we (did|do|had|spent|sat|shared))\b",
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


# When the player names a time ("yesterday", "last night", "on day 2"), memories from that day are relevant even
# without a shared topic word. Only real recorded events are returned; nothing is invented when none match.
TIME_WORDS = (
    (r"\b(yesterday|last night|the night before)\b", -1),
    (r"\b(this morning|today|tonight|earlier today|this evening|this afternoon)\b", 0),
)


RECALL_CUE = r"\b(remember|recall|forgot|forget|what did|did (we|i|you)|we (did|had|drank|ate|shared|spent|sat))\b"


def time_scope(text, today):
    """The day the player is asking about, or None. "Today" only counts in a question about the past
    ("what did we do this morning?"), not in "how are you today?"."""
    low = (text or "").lower()
    asks_back = bool(re.search(RECALL_CUE, low))
    m = re.search(r"\bday (\d)\b", low)
    if m and asks_back:
        return int(m.group(1))
    for pattern, offset in TIME_WORDS:
        if re.search(pattern, low) and (offset < 0 or asks_back):
            return today + offset
    return None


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


def relevant_events(state, topics, day=None):
    """The few events that matter now. day: the day the player asked about (time_scope), if any."""
    today = state.get("clock", {}).get("day", 0)
    scored = []
    for e in state.get("events", []):
        s, overlap = score(e, topics, today)
        if day is not None and e["day"] == day:
            # "what did we do yesterday?" is about yesterday's events, whatever words it uses. Each keeps its own
            # certainty wording (seen, told, only suspected) from events.describe.
            overlap += 1
            s += 6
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
    chosen = relevant_events(state, topics, time_scope(player_text, state.get("clock", {}).get("day", 0)))
    lines = [EV.describe(e) for e in chosen] + patterns(state)
    out = "ON YOUR MIND (only these memories are relevant now; be exactly as certain as each one is marked, "
    out += "and never claim to have seen what you only suspect; when you bring one up, keep to what it says and add no "
    out += "gestures, feelings, words or surroundings it doesn't mention):\n"
    out += ("\n".join(f"- {l}" for l in lines) if lines else "- Nothing in particular.") + "\n"
    out += f"YOUR MOOD (never name it outright, let it colour your words): {emotion.tone(state)}"
    return out
