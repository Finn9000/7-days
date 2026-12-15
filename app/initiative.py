"""When Mira speaks first.

Python decides whether she starts a conversation and what it is about; the model (or a
scripted line, offline) only voices it. She never speaks first every turn: there is a
cooldown, a daily limit, and each subject is raised once (per event, per day, or per run).
"""
import re

from . import emotion as E
from . import events as EV

COOLDOWN_TICKS = 4     # at least about a phase and a third between openings
MAX_PER_DAY = 3

# id -> (scripted line, expression, how often: "event" | "day" | "run")
TOPICS = {
    "betrayal": (["You promised me... and then the gate. I keep turning it over in my head. Why did you lie to me, darling?"],
                 "crying", "event"),
    "reconcile": (["I'm still cross with you. ...But I made too much tea, and it's no good cold. Will you at least say you're sorry?"],
                  "pouting", "event"),
    "comfort_thanks": (["About yesterday... you were kind to me when I wasn't kind to you. Why did you do that?"],
                       "shy_smile", "event"),
    "suspicion": (["Were you in the {target} earlier, darling? Something had moved. I'm only asking."],
                  "narrowed_eyes", "event"),
    "confide_followup": (["I keep thinking about what I told you. ...Do you think less of me for it?"],
                         "worried", "event"),
    "promise_check": (["You haven't forgotten what you promised me, have you? Say it again. I like hearing it.",
                       "Another day, and you're still here. You meant it, didn't you? When you promised?"],
                      "loving_gaze", "day"),
    "lonely": (["There you are. The house is so quiet without your voice. Will you stay with me a while?",
                "I went looking for you. Don't laugh. Will you sit with me for a bit?",
                "Every room felt empty. ...Talk to me? About anything."],
               "sad", "day"),
    "preference": (["You told me you like {thing}. What is it you love about it? I want to know everything."],
                   "curious", "memory"),
    "portrait": (["You keep thinking about that portrait, don't you? What did you see in his face?"],
                 "suspicious_stare", "run"),
    "invite_tea": (["Sit with me, darling. I poured two cups before I even knew you'd come."], "shy_smile", "run"),
    "invite_cooking": (["Hand me that spoon? ...Or just stay and keep me company. I don't mind which."], "happy", "run"),
    "invite_reading": (["I'm at a sad part. Will you sit with me while I read it?"], "shy_smile", "run"),
    "invite_window": (["Come and look. The moon is caught in the trees again."], "loving_gaze", "run"),
    "greeting_warm": (["Good morning, darling. Did you dream of me? Tell me the truth.",
                       "You're awake! I've been waiting. Breakfast is almost ready. Are you hungry?",
                       "Morning, sleepyhead. You were smiling in your sleep. What were you dreaming about?",
                       "There you are. The light is lovely today, isn't it? Did you rest well?"], "smiling", "day"),
    "greeting_cold": (["You're up. Did you sleep well? I didn't.",
                       "Morning. ...You could at least look at me when you come in.",
                       "Breakfast is on the table. Eat. We'll talk later, you and I."], "cold_expression", "day"),
}

CONTEXT = {
    "betrayal": "You speak first. The player promised to stay, then you caught them escaping. You are hurt, not only angry. Ask them why they lied.",
    "reconcile": "You speak first after avoiding the player since your quarrel. You are still hurt but want to make up. Invite an apology.",
    "comfort_thanks": "You speak first. Yesterday the player comforted you when you were upset. Thank them shyly and ask why they did it.",
    "suspicion": "You speak first. Things in the {target} were disturbed and you suspect the player, but you did NOT see them. Ask, don't accuse.",
    "confide_followup": "You speak first. Yesterday you told the player something personal about your past. Ask, a little anxiously, whether they think less of you.",
    "promise_check": "You speak first. The player promised to stay with you. Ask them, sweetly but needily, to say it again.",
    "lonely": "You speak first. You are lonely and came looking for the player. Ask them to stay with you a while.",
    "preference": "You speak first. The player once told you they like {thing}. Ask a curious follow-up question about it.",
    "portrait": "You speak first. The player asked about the man in the family portrait before. Ask, guardedly, what they saw in him.",
    "invite_tea": "You speak first, inviting the player to have tea with you.",
    "invite_cooking": "You speak first, inviting the player to help you cook or keep you company.",
    "invite_reading": "You speak first, inviting the player to sit with you while you read.",
    "invite_window": "You speak first, inviting the player to look out of the window at the moon with you.",
    "greeting_warm": "You speak first: the first time you see the player this morning. Greet them warmly and ask about their night.",
    "greeting_cold": "You speak first: the first time you see the player this morning. You are still hurt. Greet them coolly.",
}


def _flags(state):
    f = state["flags"].setdefault("initiative", {})
    f.setdefault("last_tick", -99)
    f.setdefault("per_day", {})
    f.setdefault("done", [])
    return f


def _latest(state, etype):
    return next((e for e in reversed(state.get("events", [])) if e["type"] == etype), None)


def _once_key(topic, how, state, ref=None):
    if how == "event":
        return f"{topic}:{ref}"
    if how == "day":
        return f"{topic}:day{state['clock']['day']}"
    if how == "memory":
        return f"{topic}:{ref}"
    return topic


def candidates(state, activity_id, memories=()):
    """All subjects she could raise right now, most pressing first: [(topic, ref, fill)]."""
    c, rel = state["clock"], state["rel"]
    today = c["day"]
    emo = E.ensure(state)
    out = []
    broken = _latest(state, "promise_broken")
    if broken:
        out.append(("betrayal", broken["id"], {}))
    flags = state["flags"]
    if flags.get("avoid_pending_reconcile") and c["total_ticks"] >= flags.get("avoid_until", 0):
        conflict = next((e for e in reversed(state.get("events", []))
                         if e["type"] in ("rejected_affection", "threatened", "lie_caught")), None)
        if conflict:
            out.append(("reconcile", conflict["id"], {}))
    comforted = _latest(state, "comforted")
    if comforted and comforted["day"] < today:
        out.append(("comfort_thanks", comforted["id"], {}))
    suspicion = _latest(state, "tampering_suspected")
    if suspicion and suspicion["day"] >= today - 1:
        out.append(("suspicion", suspicion["id"], {"target": suspicion.get("target") or "house"}))
    confided = _latest(state, "confided")
    if confided and confided["day"] < today:
        out.append(("confide_followup", confided["id"], {}))
    promise = EV.open_promise(state)
    if promise and promise["day"] < today:
        out.append(("promise_check", None, {}))
    if activity_id == "seeking" or emo["loneliness"] >= 65:
        out.append(("lonely", None, {}))
    if rel["trust"] >= 45:
        for m in memories:
            found = re.match(r"The player likes (.+?)\.?$", m.get("content", ""))
            if m.get("category") == "preference" and found:
                out.append(("preference", m["content"], {"thing": found.group(1)}))
                break
    portrait = _latest(state, "portrait_interest")
    if portrait and portrait["day"] < today and rel["trust"] >= 50:
        out.append(("portrait", None, {}))
    if activity_id in ("tea", "cooking", "reading", "window") and (emo["happiness"] >= 50 or rel["affection"] >= 55):
        out.append((f"invite_{activity_id}", None, {}))
    if c["phase"] == "morning":
        warm = emo["frustration"] < 45 and emo["abandonment_fear"] < 60
        out.append(("greeting_warm" if warm else "greeting_cold", None, {}))
    return out


def choose(state, activity_id, memories=()):
    """The subject Mira raises now, or None. Does not change state; call mark() if she speaks."""
    if state.get("ending") or state.get("awaiting_final") or state.get("pending_mira_event"):
        return None
    f = _flags(state)
    c = state["clock"]
    same_day = f.get("last_day", c["day"]) == c["day"]  # a night's sleep is a natural break
    if same_day and c["total_ticks"] - f["last_tick"] < COOLDOWN_TICKS:
        return None
    if f["per_day"].get(str(c["day"]), 0) >= MAX_PER_DAY:
        return None
    for topic, ref, fill in candidates(state, activity_id, memories):
        key = _once_key(topic, TOPICS[topic][2], state, ref)
        if key not in f["done"]:
            return {"topic": topic, "key": key, "fill": fill, "expression": TOPICS[topic][1],
                    "context": CONTEXT[topic].format(**fill) if fill else CONTEXT[topic]}
    return None


def mark(state, chosen):
    f = _flags(state)
    f["last_tick"] = state["clock"]["total_ticks"]
    f["last_day"] = state["clock"]["day"]
    day = str(state["clock"]["day"])
    f["per_day"][day] = f["per_day"].get(day, 0) + 1
    f["done"] = (f["done"] + [chosen["key"]])[-200:]
    if chosen["topic"] == "reconcile":
        state["flags"]["avoid_pending_reconcile"] = False

