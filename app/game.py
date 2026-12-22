"""Game service: runs a validated engine action, then lets Mira react to it."""
from . import dialogue_rules as D
from . import events as EV
from . import initiative
from . import knowledge as K
from . import mansion as M
from . import mira_ai
from .memory import get_long_memories, save_long_memory
from . import sprites as SP

OPENING = ("You're awake! You were talking in your sleep again... You said my name. "
           "I'm Mira. I found you in the woods, half-frozen, so I brought you home. You're safe now, darling.")


def new_game(player_id, player_name, seed=None):
    # Each playthrough has its own memory scope (state["run_id"]). Earlier runs' memories are kept, never recalled.
    state = M.new_game(player_name, seed=seed)
    state["last_line"] = mira_ai.line_payload(state, {"text": OPENING, "expression": "happy", "emotion": "joy",
                                                      "source": "script"})
    state["history"] = [{"role": "assistant", "content": OPENING}]
    return state


def _push_history(state, user, reply):
    state["history"] = (state["history"] + [{"role": "user", "content": user[:500]},
                                            {"role": "assistant", "content": reply[:500]}])[-D.SHORT_TERM * 2:]


def _memories(state, player_id):
    return get_long_memories(player_id, 30, npc_name="Mira", run_id=state.get("run_id"))


def _mira_says(state, player_id, key, player_text=None, context=None, scene=None, fill=None, initiated=False):
    said = mira_ai.speak(state, player_text, key, context, _memories(state, player_id), fill)
    state["last_line"] = {**mira_ai.line_payload(state, said, scene), "action": state.get("action", 0) + 1,
                          "initiated": initiated}
    _push_history(state, player_text or f"[{context or key}]", said["text"])
    return said


def _remember(state, player_id, facts):
    for category, fact, importance, _pinned in facts:
        save_long_memory(player_id, category, fact, importance, "Mira", run_id=state.get("run_id"))
        K.add(state, "told", fact)


def _spoke_this_action(state):
    return (state.get("last_line") or {}).get("action") == state.get("action", 0) + 1


def _maybe_initiate(state, player_id):
    """Mira may open a conversation herself. Python picks if and what; she only voices it."""
    if state["ending"] or _spoke_this_action(state) or not M.mira_can_see(state):
        return
    chosen = initiative.choose(state, M.activity(state)["id"], _memories(state, player_id))
    if not chosen:
        return
    initiative.mark(state, chosen)
    _mira_says(state, player_id, f"init_{chosen['topic']}", context=chosen["context"], fill=chosen["fill"],
               initiated=True)


def _finish(state, player_id, result, initiate=False):
    """Shared post-action step: scripted story beats, Mira's reactions, endings."""
    state["action"] = state.get("action", 0)
    pending = state.pop("pending_mira_event", None)
    if pending:
        _mira_says(state, player_id, pending, scene={"ultimatum": "ultimatum", "judgment_pass": "judgment"}.get(pending),
                   context={"ultimatum": "At dinner you just announced the seven-day ultimatum to the player.",
                            "judgment_pass": "The seventh midnight has come and the player passed your judgment. Ask if they will stay."}[pending])
    elif result.get("mira_event") in ("caught_searching", "caught_escaping", "forbidden_blocked", "forbidden_entered",
                                    "garden_secret"):
        _mira_says(state, player_id, result["mira_event"], context=result.get("mira_context"), scene=result.get("scene"))
    if initiate and result.get("ok"):
        _maybe_initiate(state, player_id)
    if state["ending"]:
        # The final line is chosen by the exact ending key: six endings, six presentations.
        e = state["ending"]
        art = SP.ENDING_ART.get(e["key"], {})
        face = art.get("expression")
        line = mira_ai.line_payload(state, {"text": e["text"], "expression": face or "neutral",
                                            "emotion": None, "source": "script"})
        state["last_line"] = {**line, "speaker": "Mira" if face else "Narrator", "ending": e["key"],
                              "action": state["action"] + 1}
    parts = [result.get("message") or ""] + list(result.get("events") or [])
    state["narration"] = " ".join(p for p in parts if p).strip() or None
    state["action"] += 1
    view = M.view(state)
    return {"ok": result["ok"], "message": result.get("message"), "deltas": result.get("deltas", {}), "view": view}


def move(state, player_id, room):
    line = state.get("last_line") or {}
    # Walking off while she is waiting on an answer to her own question is noticed.
    walked_away = (line.get("initiated") and "?" in (line.get("text") or "")
                   and line.get("action") == state.get("action", 0) and M.mira_can_see(state))
    result = M.move(state, room)
    if result["ok"] and walked_away:
        EV.record(state, "avoided_question", "witnessed", action="Walked away while she was asking them something.")
    return _finish(state, player_id, result, initiate=True)


def search(state, player_id):
    return _finish(state, player_id, M.search(state), initiate=True)


def examine(state, player_id, feature):
    return _finish(state, player_id, M.examine(state, feature), initiate=True)


def wait(state, player_id):
    return _finish(state, player_id, M.wait(state), initiate=True)


def escape(state, player_id):
    return _finish(state, player_id, M.attempt_escape(state))


def choice(state, player_id, choice_id):
    result = M.choose(state, choice_id)
    if not result["ok"] or state["ending"]:
        return _finish(state, player_id, result)
    event = result.get("event", "neutral")
    key = event
    if event == "confide":
        key = choice_id  # her own story for that question (daily_life.CONFIDES)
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
    extracted = D.extract_facts(text)
    _remember(state, player_id, extracted)
    # The model's facts were already checked against the player's words (mira_ai); a copy of one Python extracted
    # itself is not stored twice.
    _remember(state, player_id, [("told", f"The player said: {f}", 3, False) for f in said["remember"]
                                 if not any(D.same_fact(f, e[1]) for e in extracted)])
    result["message"] = None
    out = _finish(state, player_id, result)
    out["intent"] = result.get("event")
    return out
