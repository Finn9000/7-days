"""Game service: runs a validated engine action, then lets Mira react to it."""
from . import dialogue_rules as D
from . import knowledge as K
from . import mansion as M
from . import mira_ai
from .memory import get_long_memories, save_long_memory
from .sprites import SCENES

OPENING = ("You're awake! You were talking in your sleep again... You said my name. "
           "I'm Mira. I found you in the woods, half-frozen, so I brought you home. You're safe now, darling.")


def new_game(player_id, player_name, seed=None):
    # Each playthrough has its own memory scope (state["run_id"]). Earlier runs' memories are kept, never recalled.
    state = M.new_game(player_name, seed=seed)
    state["last_line"] = {"speaker": "Mira", "text": OPENING, "expression": "happy", "mood": "happy",
                          "portrait": SCENES["following"], "source": "script"}
    state["history"] = [{"role": "assistant", "content": OPENING}]
    return state


def _push_history(state, user, reply):
    state["history"] = (state["history"] + [{"role": "user", "content": user[:500]},
                                            {"role": "assistant", "content": reply[:500]}])[-D.SHORT_TERM * 2:]


def _mira_says(state, player_id, key, player_text=None, context=None, scene=None):
    memories = get_long_memories(player_id, 30, npc_name="Mira", run_id=state.get("run_id"))
    said = mira_ai.speak(state, player_text, key, context, memories)
    state["last_line"] = {**mira_ai.line_payload(state, said, scene), "action": state.get("action", 0) + 1}
    _push_history(state, player_text or f"[{context or key}]", said["text"])
    return said


def _remember(state, player_id, facts):
    for category, fact, importance, _pinned in facts:
        save_long_memory(player_id, category, fact, importance, "Mira", run_id=state.get("run_id"))
        K.add(state, "told", fact)


def _finish(state, player_id, result):
    """Shared post-action step: scripted story beats, Mira's reactions, endings."""
    state["action"] = state.get("action", 0)
    pending = state.pop("pending_mira_event", None)
    if pending:
        _mira_says(state, player_id, pending, scene="ultimatum" if pending == "ultimatum" else None,
                   context={"ultimatum": "At dinner you just announced the seven-day ultimatum to the player.",
                            "judgment_pass": "The seventh midnight has come and the player passed your judgment. Ask if they will stay."}[pending])
    elif result.get("mira_event") in ("caught_searching", "caught_escaping", "forbidden_blocked", "forbidden_entered"):
        _mira_says(state, player_id, result["mira_event"], context=result.get("mira_context"), scene=result.get("scene"))
    if state["ending"]:
        e = state["ending"]
        state["last_line"] = {"speaker": "Mira", "text": e["text"], "expression": "ending", "mood": "obsessive",
                              "portrait": SCENES.get(f"ending_{e['type']}"), "source": "script",
                              "action": state["action"] + 1}
    parts = [result.get("message") or ""] + list(result.get("events") or [])
    state["narration"] = " ".join(p for p in parts if p).strip() or None
    state["action"] += 1
    view = M.view(state)
    return {"ok": result["ok"], "message": result.get("message"), "deltas": result.get("deltas", {}), "view": view}


def move(state, player_id, room):
    return _finish(state, player_id, M.move(state, room))


def search(state, player_id):
    return _finish(state, player_id, M.search(state))


def wait(state, player_id):
    return _finish(state, player_id, M.wait(state))


def escape(state, player_id):
    return _finish(state, player_id, M.attempt_escape(state))


def choice(state, player_id, choice_id):
    result = M.choose(state, choice_id)
    if not result["ok"] or state["ending"]:
        return _finish(state, player_id, result)
    event = result.get("event", "neutral")
    key = event
    if choice_id == "ask_portrait":
        key = "portrait_trusted" if state["rel"]["trust"] >= 55 else "portrait"
    if event == "promise_stay":
        _remember(state, player_id, [("promise", "The player promised to stay with Mira.", 5, True)])
    if not state.get("pending_mira_event"):
        _mira_says(state, player_id, key, player_text=result.get("player_text"), context=result.get("mira_context"),
                   scene=result.get("scene"))
    result["message"] = None
    return _finish(state, player_id, result)


def talk(state, player_id, text):
    text = D.clean(text)[:400]
    if not text:
        return {"ok": False, "message": "Say something first.", "view": M.view(state)}
    if state["ending"] or state["awaiting_final"]:
        return _finish(state, player_id, M.apply_talk(state, "neutral", text))
    if not M.mira_can_see(state):
        a = M.activity(state)
        msg = f"Mira isn't able to hear you. She is {a['label']}."
        return {"ok": False, "message": msg, "view": M.view(state)}
    heuristic = D.classify_intent(text)
    denial = D.is_denial(text)
    mira_asked = "?" in ((state.get("last_line") or {}).get("text") or "")
    forced, context = M.talk_context(state, denial)
    key = forced or ("suspect_probe" if context else heuristic)
    said = _mira_says(state, player_id, key, player_text=text, context=context)
    intent = forced or mira_ai.classify(state, said, text)
    result = M.apply_talk(state, intent, text, denial, mira_asked)
    _remember(state, player_id, D.extract_facts(text))
    _remember(state, player_id, [("told", f"The player said: {f}", 3, False) for f in said["remember"]])
    result["message"] = None
    out = _finish(state, player_id, result)
    out["intent"] = result.get("event")
    return out
