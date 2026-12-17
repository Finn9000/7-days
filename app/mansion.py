"""The 7 Days mansion engine: time, rooms, items, Mira's schedule, escapes and endings.

Everything here is deterministic Python. No model output can change this state;
the dialogue layer only receives the results to react to.
"""
import random
import uuid

from . import daily_life as DL
from . import dialogue_rules as D
from . import emotion as E
from . import emotion_map as EM
from . import events as EV
from . import knowledge as K
from . import relationship as R
from . import sprites as SP

PHASES = ["morning", "afternoon", "evening", "night"]
PHASE_START_HOUR = {"morning": 8, "afternoon": 13, "evening": 18, "night": 22}
TICKS_PER_PHASE = 3
LAST_DAY = 7

ROOMS = {
    "bedroom": {"name": "Bedroom", "lock": None, "forbidden": False,
                "description": "Your room. The window is sealed shut, but the old desk has a loose false bottom."},
    "living_room": {"name": "Living Room", "lock": None, "forbidden": False,
                    "description": "A cold fireplace, velvet chairs, and portraits whose eyes follow you."},
    "kitchen": {"name": "Kitchen", "lock": None, "forbidden": False,
                "description": "Copper pans gleam above a table set for two. Something simmers unattended."},
    "hallway": {"name": "Hallway", "lock": None, "forbidden": False,
                "description": "The corridor seems longer at night. A draft slips from behind the wallpaper."},
    # Phase 3.5: the moon garden is a real place now, reached only through the hallway's garden door.
    "garden": {"name": "Moon Garden", "lock": None, "forbidden": False,
               "description": "A walled garden behind the house: black roses, pale moon flowers, a dry stone "
                              "fountain and an iron bench for two. The walls are far too high to climb."},
    "storage_room": {"name": "Storage Room", "lock": "silver_key", "forbidden": True,
                     "description": "Dust-covered trunks and broken dolls conceal a narrow servants' passage."},
    "basement": {"name": "Basement", "lock": "iron_key", "forbidden": True,
                 "description": "Stone steps descend beneath the house. A crimson seal pulses on the far wall."},
    "foyer": {"name": "Front Gate", "lock": None, "forbidden": False,
              "description": "The iron gate stands at the end of the foyer, wrapped in a heavy chain."},
}
ROOM_ORDER = list(ROOMS)
# Rooms with a single way in: the garden door is at the end of the hallway.
ROOM_LINKS = {"garden": "hallway"}
MIRA_ONLY_PLACES = {"mira_chamber": "her chamber", "bath": "the upstairs bath"}

ITEMS = {
    "pressed_rose": {"name": "Pressed Rose", "kind": "clue",
                     "desc": "Tucked in the desk, a note from a previous guest: 'She sleeps deepest after tea.'"},
    "family_portrait": {"name": "Family Portrait", "kind": "clue",
                        "desc": "Mira beside a pale young man. The brass plate is scratched out. Day VII is circled on the back."},
    "iron_key": {"name": "Iron Key", "kind": "key", "desc": "Hidden behind the portrait frame. Cold, heavy, old."},
    "silver_key": {"name": "Silver Key", "kind": "key", "desc": "A small silver key from a kitchen drawer. It smells of cinnamon."},
    "scratched_map": {"name": "Scratched Map", "kind": "clue",
                      "desc": "A floor plan scratched into the wallpaper's backing: a servants' passage leads from storage to the gate."},
    "bolt_cutters": {"name": "Bolt Cutters", "kind": "tool", "desc": "Rusty but strong enough to cut the gate chain."},
    "rusted_locket": {"name": "Rusted Locket", "kind": "clue",
                      "desc": "Buried among the roots of the oldest rose: a locket with the pale young man from the "
                              "portrait inside. Engraved on the lid: 'E. Day VII.'"},
    "ritual_diary": {"name": "Ritual Diary", "kind": "clue",
                     "desc": "Mira's diary. 'On the seventh midnight I will know if they love me. If not, they stay forever, one way or another.'"},
}
ROOM_ITEMS = {
    "bedroom": ["pressed_rose"],
    "living_room": ["family_portrait", "iron_key"],
    "kitchen": ["silver_key"],
    "hallway": ["scratched_map"],
    "garden": ["rusted_locket"],
    "storage_room": ["bolt_cutters"],
    "basement": ["ritual_diary"],
    "foyer": [],
}

# key -> (title, text, cause). Six distinct endings; only failure_trust and failure_judgment kill the player.
ENDINGS = {
    "escape": ("The Open Gate",
               "The chain falls away. Dawn breaks over the road beyond the iron fence, and you run until the "
               "mansion is only a shadow behind you.",
               "You escaped through the hidden route. But some promises follow."),
    "escape_blessing": ("The Last Goodbye",
                        "Mira unlocks the gate herself, tears on her lashes. She waves until you reach the road. "
                        "'Come back. Please.'",
                        "She loved you enough to let you go."),
    "devotion": ("Forever, Together",
                 "Mira's hand is warm in yours. The house opens every door, except the one outside.",
                 "You chose to stay. Trust and Affection endured."),
    "failure_trust": ("Shattered Trust",
                      "The sweetness drains from her face. 'You never loved me at all.' The candles go out one by "
                      "one, and the last thing you see is the silver in her hand.",
                      "Mira's trust reached zero. She killed you."),
    "failure_judgment": ("Seventh Midnight",
                         "The clocks stop. Mira smiles as every lock turns at once. 'Seven days, darling. You had "
                         "seven days.' There is nowhere left to run.",
                         "Day 7 ended before you earned her heart. She killed you."),
    "failure_obsession": ("Never Leave",
                          "'You were going to leave me?' Her eyes spiral. The chain is cold around your wrist, and "
                          "she kisses the lock. 'Now you can never get lost again.' You live. The gate never opens "
                          "again.",
                          "Her obsession could not let you go. You survive as her captive."),
}
ENDING_TYPE = {"escape": "escape", "escape_blessing": "escape", "devotion": "devotion",
               "failure_trust": "failure", "failure_judgment": "failure", "failure_obsession": "failure"}


# Structured dialogue choices: id -> (text, event, condition)
def _has(state, item):
    return item in state["inventory"]


CHOICES = [
    ("where_am_i", "\"Where am I? What is this place?\"", "curious", lambda s, a: s["clock"]["day"] == 0),
    ("thank_her", "\"Thank you for taking care of me.\"", "kind", lambda s, a: True),
    ("let_me_go", "\"Please... let me go home.\"", "ask_about_leaving", lambda s, a: not s["ultimatum_active"]),
    ("help_cook", "Offer to help her cook.", "help_cook", lambda s, a: a["id"] == "cooking"),
    ("share_tea", "Accept a cup of tea and sit with her.", "share_tea", lambda s, a: a["id"] == "tea"),
    ("keep_company", "Sit beside her and keep her company.", "keep_company",
     lambda s, a: a["id"] in ("reading", "window", "seeking")),
    ("help_garden", "Kneel beside her and help with the roses.", "keep_company", lambda s, a: a["id"] == "garden"),
    ("ask_garden", "\"Did you plant all of this yourself?\"", "curious", lambda s, a: a["id"] == "garden"),
    ("compliment", "\"You look lovely today, Mira.\"", "affectionate", lambda s, a: True),
    ("ask_portrait", "\"Who is the man in the portrait?\"", "curious", lambda s, a: _has(s, "family_portrait")),
    ("apologize", "\"I'm sorry I worried you.\"", "apology",
     lambda s, a: s["rel"]["suspicion"] >= 40 or bool(K.witnessed_today(s, "caught"))),
    ("seven_days", "\"What happens after seven days?\"", "ask_about_leaving", lambda s, a: s["ultimatum_active"]),
    ("promise_stay", "\"I'll stay with you, Mira.\"", "promise_stay",
     lambda s, a: s["ultimatum_active"] and s["clock"]["day"] >= 2),
    ("never_agreed", "\"I never agreed to stay.\"", "refuse_stay", lambda s, a: s["ultimatum_active"]),
] + [
    # Personal questions unlocked by time spent together (daily_life.CONFIDES).
    (cid, c["text"], "confide", (lambda cid: lambda s, a: DL.confide_available(s, cid, a["id"]))(cid))
    for cid, c in DL.CONFIDES.items()
]
CHOICE_INDEX = {c[0]: c for c in CHOICES}
STORY_CHOICES = ("apologize", "promise_stay", "ask_portrait")  # never crowded out by small talk
FINAL_CHOICES = [("stay_forever", "Take her hand. Stay with Mira forever."),
                 ("ask_leave", "Ask her to open the gate and let you go.")]


# --------------------------------------------------------------------------- state
def new_game(player_name="Guest", seed=None):
    seed = seed if seed is not None else random.randrange(1, 10**9)
    state = {
        "version": 1, "schema": 3, "run_id": uuid.uuid4().hex, "seed": seed, "player_name": (player_name or "Guest").strip()[:24] or "Guest",
        "clock": {"day": 0, "phase": "evening", "tick": 0, "total_ticks": 0},
        "ultimatum_active": False,
        "room": "bedroom",
        "rel": R.new_relationship(),
        "inventory": [],
        "room_items": {r: list(items) for r, items in ROOM_ITEMS.items()},
        "disturbed": [],
        "flags": {"tea_day": None, "watch_day": None, "talks": 0, "escape_attempts": 0, "used_choices": [],
                  "dodges": {}},
        "recent_events": [],
        "knowledge": {},
        "events": [],
        "emotion": E.initial(R.START),
        "log": [],
        "history": [],
        "ending": None,
        "awaiting_final": False,
        "offered_choices": [],
        "last_line": None,
        "narration": "You wake in a canopy bed you don't recognise. Someone is humming in the doorway.",
    }
    K.ledger(state)
    K.add(state, "witnessed", "You found the player collapsed in the woods and carried them home.", "arrival")
    return state


def log(state, text):
    state["log"].append({"day": state["clock"]["day"], "phase": state["clock"]["phase"], "text": text})
    state["log"] = state["log"][-60:]
    return text


def apply(state, event):
    """Apply a validated relationship event, then check the trust-death rule."""
    applied = R.apply_event(state["rel"], event, state["recent_events"])
    state["recent_events"] = (state["recent_events"] + [event])[-8:]
    E.react(state, event)
    if state["rel"]["trust"] <= 0 and not state["ending"]:
        end(state, "failure_trust")
    return applied


def end(state, key):
    """Reach an ending. The first ending reached is final: nothing can replace it."""
    if state.get("ending"):
        return
    title, text, cause = ENDINGS[key]
    state["ending"] = {"type": ENDING_TYPE[key], "key": key, "title": title, "text": text, "cause": cause}
    state["awaiting_final"] = False
    log(state, f"Ending reached: {title}.")


def mark_ending_presented(state):
    """The player has seen the ending's final screen. Presentation only: the ending itself was recorded
    when it was reached (end()) and nothing here can change it."""
    if not state.get("ending"):
        return _result(False, "There is no ending to present.")
    state["ending"]["presented"] = True
    return _result(True, "")


def ending_view(state):
    """The ending as the frontend shows it: always rebuilt from its exact key, so old saves get the
    current text and art."""
    e = state.get("ending")
    if not e:
        return None
    key = e.get("key")
    if key in ENDINGS:
        title, text, cause = ENDINGS[key]
        e = {**e, "type": ENDING_TYPE[key], "title": title, "text": text, "cause": cause}
    e = {**e, "presented": bool(e.get("presented"))}
    return SP.ending_view(e, state.get("room"))


def time_label(state):
    c = state["clock"]
    minutes = PHASE_START_HOUR[c["phase"]] * 60 + c["tick"] * 80
    h, m = (minutes // 60) % 24, minutes % 60
    return f"{(h % 12) or 12:02d}:{m:02d} {'AM' if h < 12 else 'PM'}"


# --------------------------------------------------------------------------- Mira's schedule
def activity(state):
    """Where Mira is and how attentive she is. Higher trust/affection = more opportunities."""
    c, rel = state["clock"], state["rel"]
    t, a, s = rel["trust"], rel["affection"], rel["suspicion"]
    ph = c["phase"]

    def act(id_, label, room, attention, asleep=False, away=False):
        return {"id": id_, "label": label, "room": room, "attention": attention, "asleep": asleep, "away": away}

    if state.get("awaiting_final"):
        return act("judgment", "waiting for your answer", "with_player", 1.0)
    if c["day"] == 0:
        return act("following", "showing you around the mansion", "with_player", 1.0)
    if state["flags"].get("watch_day") == c["day"]:
        return act("watching", "watching your every move", "with_player", 0.97)
    if s >= 70 and ph != "night":
        return act("following", "following you from room to room", "with_player", 0.9)
    mood = DL.mood_activity(state, act)  # recent events and feelings bend the routine
    if mood:
        return mood
    if ph == "morning":
        return act("cooking", "cooking breakfast", "kitchen", 0.5)
    if ph == "afternoon":
        if t >= 65 and a >= 50:
            return act("napping", "napping on the living-room sofa", "living_room", 0.15, asleep=True)
        if s >= 55:
            return act("following", "keeping you close", "with_player", 0.85)
        if DL.peaceful_afternoon(state):
            return act("garden", "tending the moon garden", "garden", 0.2, away=True)
        return act("reading", "reading in the living room", "living_room", 0.45)
    if ph == "evening":
        if t >= 75:
            return act("bathing", "taking a long bath upstairs", "bath", 0.1, away=True)
        if a >= 55:
            return act("window", "gazing out of the hallway window", "hallway", 0.55)
        return act("tea", "having tea in the living room", "living_room", 0.5)
    # night
    if t >= 50 and s < 60:
        # She sleeps lightly while she still half-distrusts you; deeper as Trust grows, deepest after tea.
        deep = state["flags"].get("tea_day") == c["day"]
        attention = max(0.05, 0.40 - (t - 50) / 100)
        if deep:
            attention = max(0.03, attention * 0.4)
        return act("sleeping", "sleeping deeply in her chamber" if deep else "asleep in her chamber",
                   "mira_chamber", round(attention, 2), asleep=True)
    return act("vigil", "keeping a silent vigil in the hallway", "hallway", 0.85)


def mira_room(state):
    a = activity(state)
    return state["room"] if a["room"] == "with_player" else a["room"]


def mira_present(state):
    return mira_room(state) == state["room"]


def mira_can_see(state):
    a = activity(state)
    return mira_present(state) and not a["asleep"]


# --------------------------------------------------------------------------- time
def advance(state, ticks=1):
    """Spend time. Returns narration events produced by phase changes."""
    events = []
    for _ in range(ticks):
        if state["ending"] or state["awaiting_final"]:
            break
        c = state["clock"]
        c["tick"] += 1
        c["total_ticks"] += 1
        if c["tick"] >= TICKS_PER_PHASE:
            events += _next_phase(state)
    return events


def _next_phase(state):
    c = state["clock"]
    events = []
    c["tick"] = 0
    state["flags"]["used_choices"] = []
    if c["day"] == 0:
        # The major story event: the first dinner, where Mira announces the ultimatum.
        c["day"], c["phase"] = 1, "morning"
        state["ultimatum_active"] = True
        state["pending_mira_event"] = "ultimatum"
        events.append(log(state, "At your first dinner together, Mira sets down her fork and smiles. Seven days. She has given you seven days."))
        K.add(state, "witnessed", "You announced the seven-day ultimatum to the player at dinner.", "ultimatum")
        EV.record(state, "ultimatum", "witnessed", action="Mira announced the seven-day ultimatum at dinner.")
        return events
    E.drift(state)
    i = PHASES.index(c["phase"])
    if i == len(PHASES) - 1:
        apply(state, "night_passes")
        if c["day"] >= LAST_DAY:
            return events + judgment(state)
        c["day"] += 1
        c["phase"] = "morning"
        events.append(log(state, f"Day {c['day']} begins. {LAST_DAY - c['day'] + 1} day(s) remain."))
    else:
        c["phase"] = PHASES[i + 1]
        events.append(log(state, f"It is now {c['phase']}. Mira is {activity(state)['label']}."))
    events += _check_tampering(state)
    return events


def _check_tampering(state):
    """When Mira enters a room the player searched in secret, she suspects; she did not see it."""
    room = activity(state)["room"]
    if room in state["disturbed"] and not activity(state)["asleep"]:
        state["disturbed"].remove(room)
        K.add(state, "suspects", f"Someone has been rummaging in the {ROOMS[room]['name'].lower()}.", f"tamper:{room}")
        apply(state, "tampering_suspected")
        EV.record(state, "tampering_suspected", "suspected", target=ROOMS[room]["name"].lower(), room=room,
                  reaction="She frowned at something out of place.")
        return [log(state, f"Mira pauses in the {ROOMS[room]['name'].lower()}, frowning at something out of place.")]
    return []


def judgment(state):
    events = [log(state, "The seventh midnight arrives. Every clock in the mansion stops.")]
    if R.devotion_met(state["rel"]):
        state["awaiting_final"] = True
        state["pending_mira_event"] = "judgment_pass"
        events.append(log(state, "Mira takes your hands. 'You passed, darling. Now... will you stay?'"))
    else:
        end(state, "failure_judgment")
    return events


# --------------------------------------------------------------------------- actions
def _result(ok, message, mira_event=None, mira_context=None, events=None, deltas=None, scene=None):
    return {"ok": ok, "message": message, "mira_event": mira_event, "mira_context": mira_context,
            "events": events or [], "deltas": deltas or {}, "scene": scene}


def _guard(state):
    if state["ending"]:
        return _result(False, "The story has ended. Start a new game.")
    if state["awaiting_final"]:
        return _result(False, "Mira is waiting for your answer.")
    return None


def is_locked(state, room_id):
    lock = ROOMS[room_id]["lock"]
    return bool(lock) and lock not in state["inventory"]


def move(state, room_id):
    blocked = _guard(state)
    if blocked:
        return blocked
    if room_id not in ROOMS:
        return _result(False, "There is no such room.")
    if room_id == state["room"]:
        return _result(False, f"You are already in the {ROOMS[room_id]['name']}.")
    via = ROOM_LINKS.get(room_id) or ROOM_LINKS.get(state["room"])
    if via and state["room"] != via and room_id != via:
        if room_id in ROOM_LINKS:
            return _result(False, f"The {ROOMS[room_id]['name']} is reached through the {ROOMS[via]['name'].lower()}.")
        return _result(False, f"The only way back inside is through the {ROOMS[via]['name'].lower()}.")
    if is_locked(state, room_id):
        need = ITEMS[ROOMS[room_id]["lock"]]["name"]
        return _result(False, f"The {ROOMS[room_id]['name']} is locked. Perhaps a {need.lower()} would fit.")
    following = activity(state)["room"] == "with_player"
    if ROOMS[room_id]["forbidden"] and following:
        K.add(state, "witnessed", f"The player tried to enter the {ROOMS[room_id]['name'].lower()} on day {state['clock']['day']}.",
              f"caught:forbidden:{room_id}")
        deltas = apply(state, "forbidden_room_witnessed")
        EV.record(state, "forbidden_room", "witnessed", target=ROOMS[room_id]["name"].lower(), room=room_id,
                  action="Tried to open a forbidden door.", reaction="She blocked the door.")
        msg = log(state, f"Mira steps in front of the {ROOMS[room_id]['name'].lower()} door before you can open it.")
        return _result(False, msg, "forbidden_blocked", f"The player tried to enter the forbidden {ROOMS[room_id]['name']} right in front of you. You blocked the door.",
                       deltas=deltas, scene="blocking")
    state["room"] = room_id
    msg = log(state, f"You walk to the {ROOMS[room_id]['name']}.")
    if mira_present(state) and not following:
        a = activity(state)
        msg += f" Mira is here, {a['label']}."
        if ROOMS[room_id]["forbidden"] and not a["asleep"]:
            K.add(state, "witnessed", f"The player entered the {ROOMS[room_id]['name'].lower()}.", f"caught:forbidden:{room_id}")
            deltas = apply(state, "forbidden_room_witnessed")
            EV.record(state, "forbidden_room", "witnessed", target=ROOMS[room_id]["name"].lower(), room=room_id,
                      action="Walked into a forbidden room.", reaction="She ordered them out.")
            return _result(True, msg, "forbidden_entered", f"The player walked into the forbidden {ROOMS[room_id]['name']} while you were there.", deltas=deltas)
    return _result(True, msg)


def search(state):
    blocked = _guard(state)
    if blocked:
        return blocked
    room = state["room"]
    name = ROOMS[room]["name"]
    if mira_can_see(state):
        forbidden = ROOMS[room]["forbidden"]
        K.add(state, "witnessed", f"You caught the player searching the {name.lower()} on day {state['clock']['day']}.",
              f"caught:search:{room}")
        deltas = apply(state, "forbidden_room_witnessed" if forbidden else "search_witnessed")
        EV.record(state, "caught_searching", "witnessed", target=name.lower(), room=room,
                  action="Rummaged through her things.", reaction="\"Looking for something, darling?\"")
        events = advance(state, 1)
        msg = log(state, f"You start rummaging through the {name.lower()}, but Mira is watching. \"Looking for something, darling?\"")
        return _result(False, msg, "caught_searching", f"You just caught the player rummaging through the {name} in front of you.",
                       events=events, deltas=deltas, scene="caught")
    items = state["room_items"].setdefault(room, list(ROOM_ITEMS.get(room, [])))
    if not items:
        events = advance(state, 1)
        return _result(True, log(state, f"You search the {name.lower()} carefully, but find nothing new."), events=events)
    item = items.pop(0)
    state["inventory"].append(item)
    if room not in state["disturbed"]:
        state["disturbed"].append(room)
    events = advance(state, 2)  # a thorough search takes time: about one find per phase
    msg = log(state, f"You found the {ITEMS[item]['name']}. {ITEMS[item]['desc']}")
    return _result(True, msg, events=events)


def wait(state):
    """End the current phase. At night this means going to sleep."""
    blocked = _guard(state)
    if blocked:
        return blocked
    night = state["clock"]["phase"] == "night"
    remaining = TICKS_PER_PHASE - state["clock"]["tick"]
    if night:
        state["room"] = "bedroom"
    msg = log(state, "You return to your bed and let sleep take you." if night else "You let the hours slip by.")
    events = advance(state, remaining)
    return _result(True, msg, events=events)


ESCAPE_AWAKE_PENALTY = 0.25   # cutting a chain is loud: an awake Mira nearby almost always hears it
ESCAPE_MIN_RISK, ESCAPE_MAX_RISK = 0.08, 0.97


def escape_outlook(state):
    """Escape needs preparation (cutters + hidden route) and a window where Mira sleeps or is away."""
    a = activity(state)
    blockers = []
    if "bolt_cutters" not in state["inventory"]:
        blockers.append("The gate is chained. You need something to cut it.")
    if "scratched_map" not in state["inventory"]:
        blockers.append("You don't know a hidden route to the gate. Find a map of the house first.")
    risk = a["attention"] + state["rel"]["suspicion"] / 200
    if not (a["asleep"] or a["away"]):
        risk += ESCAPE_AWAKE_PENALTY
    if "scratched_map" in state["inventory"]:
        risk -= 0.10
    if "ritual_diary" in state["inventory"]:
        risk -= 0.10
    risk = max(ESCAPE_MIN_RISK, min(ESCAPE_MAX_RISK, risk))
    if a["asleep"] or a["away"]:
        window = f"Mira is {a['label']}. This could be your chance."
    else:
        window = f"Mira is {a['label']}. She would likely notice."
    return {"possible": not blockers and not state["ending"] and not state["awaiting_final"],
            "risk": round(risk, 2), "blockers": blockers, "window": window,
            "opportunity": (a["asleep"] or a["away"]) and not blockers}


def attempt_escape(state, roll=None):
    blocked = _guard(state)
    if blocked:
        return blocked
    if state["room"] != "foyer":
        return _result(False, "You need to be at the front gate to escape.")
    outlook = escape_outlook(state)
    if outlook["blockers"]:
        events = advance(state, 1)
        msg = ("You pull at the chain until your hands ache. It does not give."
               if "bolt_cutters" not in state["inventory"] else
               "You creep toward the gate, but the main hall is too exposed. You need a hidden route.")
        return _result(False, log(state, msg), events=events)
    state["flags"]["escape_attempts"] += 1
    if roll is None:
        rng = random.Random(f"{state['seed']}-{state['clock']['total_ticks']}-{state['flags']['escape_attempts']}")
        roll = rng.random()
    if roll >= outlook["risk"]:
        log(state, "The chain falls away. You slip through the gate into the cold dawn air.")
        end(state, "escape")
        return _result(True, "The chain snaps. You run, and the gate swings shut behind you.", events=[])
    # Caught: Mira witnessed it, so she knows for certain.
    day = state["clock"]["day"]
    K.add(state, "witnessed", f"You caught the player trying to escape through the front gate on day {day}.", "caught:escape")
    deltas = apply(state, "escape_caught")
    EV.record(state, "escape_caught", "witnessed", target="front gate", room="foyer",
              action="Tried to cut the gate chain.", reaction="She took the bolt cutters and dragged them back.")
    if EV.break_promises(state, "Tried to escape after promising to stay."):
        for stat, d in apply(state, "promise_broken").items():
            deltas[stat] = deltas.get(stat, 0) + d
    state["inventory"].remove("bolt_cutters")
    state["room_items"]["basement"].append("bolt_cutters")
    state["flags"]["watch_day"] = day
    state["room"] = "bedroom"
    msg = log(state, "A hand closes around your wrist. Mira takes the bolt cutters and drags you back to your bedroom. "
                     "Later you hear her heels on the basement stairs, and a heavy lock turning below.")
    return _result(False, msg, "caught_escaping", "You caught the player at the front gate with bolt cutters, trying to escape you. You took the cutters and dragged them back to their bedroom.",
                   deltas=deltas, scene="grab")


def available_choices(state):
    if state["ending"]:
        return []
    if state["awaiting_final"]:
        return [{"id": cid, "text": text} for cid, text in FINAL_CHOICES]
    if not mira_can_see(state):
        return []
    a = activity(state)
    used = set(state["flags"].get("used_choices", []))
    picked = [c for c in CHOICES if c[0] not in used and c[3](state, a)]
    # Activity-specific options first, then at most one unlocked personal question, then story choices
    # (apologising, promising, the portrait) ahead of generic ones; max 4.
    special = [c for c in picked if c[2] in ("help_cook", "share_tea", "keep_company")]
    confide = [c for c in picked if c[2] == "confide"][:1]
    story = [c for cid in STORY_CHOICES for c in picked if c[0] == cid]
    rest = [c for c in picked if c not in special and c not in story and c[2] != "confide"]
    rest = story + rest
    chosen = (special + confide + rest)[:4]
    if len(chosen) == 4 and not any(c[2] in ("ask_about_leaving", "refuse_stay") for c in chosen):
        risky = next((c for c in rest if c[2] in ("ask_about_leaving", "refuse_stay")), None)
        if risky:
            generic = [i for i, c in enumerate(chosen) if c[0] in ("thank_her", "compliment")]
            spare = [i for i, c in enumerate(chosen) if c[0] not in STORY_CHOICES and c not in special]
            slot = generic[0] if generic else spare[-1] if spare else None
            if slot is not None:
                chosen[slot] = risky
    return [{"id": c[0], "text": c[1]} for c in chosen]


def choose(state, choice_id):
    if state["awaiting_final"]:
        return final_decision(state, choice_id)
    blocked = _guard(state)
    if blocked:
        return blocked
    offered = {c["id"] for c in available_choices(state)}
    if choice_id not in offered:
        return _result(False, "That choice isn't available right now.")
    cid, text, event, _ = CHOICE_INDEX[choice_id]
    was_upset = E.upset(state)
    act_id = activity(state)["id"]
    event = _promise_event(state, event)
    deltas = apply(state, event)
    _record_choice(state, cid, event, text, was_upset, act_id)
    state["flags"]["used_choices"].append(cid)
    scene = None
    if event == "share_tea":
        state["flags"]["tea_day"] = state["clock"]["day"]
        scene = "tea_offer"
    elif event == "help_cook":
        scene = "cook_together"
    elif event == "keep_company":
        scene = "garden_together" if act_id == "garden" else "company"
    elif event == "promise_stay":
        scene = "embrace"  # presentation only: she hugs you when you promise
    context = {"ask_portrait": "The player found the family portrait and is asking about the man in it.",
               "ask_garden": "In the moon garden, the player asks whether you planted it all yourself.",
               "help_garden": "The player kneels beside you in the moon garden and helps with your roses."}.get(cid)
    if cid in DL.CONFIDES:
        context = DL.CONFIDES[cid]["context"]
    events = advance(state, 1)
    return {**_result(True, text, "choice", context, events=events, deltas=deltas, scene=scene),
            "event": event, "player_text": text}


def _promise_event(state, event):
    """A promise made after a broken one is worth less, and Mira remembers why."""
    if event == "promise_stay" and EV.broken_promises(state):
        return "promise_stay_doubted"
    return event


SHARED = {"share_tea": "tea", "help_cook": "cooking", "keep_company": "company"}


def _record_choice(state, cid, event, text, was_upset, act_id=None):
    if event in ("promise_stay", "promise_stay_doubted"):
        EV.make_promise(state, text)
    elif event in SHARED:
        # Keeping her company is remembered by what she was doing: reading together, watching the moon.
        target = act_id if event == "keep_company" and act_id in ("reading", "window", "garden") else SHARED[event]
        EV.record(state, "shared_activity", "witnessed", target=target, action=text)
        DL.note_shared(state, target)
    elif event == "confide":
        DL.note_confided(state, cid)
    elif cid == "ask_portrait":
        EV.record(state, "portrait_interest", "witnessed", action=text)
    elif event == "refuse_stay":
        EV.record(state, "rejected_affection", "witnessed", action=text)
        DL.note_conflict(state)
    if event == "apology":
        EV.record(state, "apologized", "witnessed", action=text)
    if was_upset and event in ("kind", "apology", "affectionate"):
        EV.record(state, "comforted", "witnessed", action=text)


def _record_talk(state, text, forced, was_upset, mira_asked):
    """Events from free text come only from deterministic rules applied to the player's words."""
    said = D.classify_intent(text)
    low = (text or "").lower()
    if forced == "lie_detected":
        EV.record(state, "lie_caught", "witnessed", action=text)
        DL.note_conflict(state)
    promised = said == "promise_stay" or any(f[0] == "promise" and "stay" in f[1].lower() for f in D.extract_facts(text))
    if promised:
        EV.make_promise(state, text)
    if said in ("refuse_stay", "rude"):
        EV.record(state, "rejected_affection", "witnessed", action=text)
        DL.note_conflict(state)
    elif said == "threat":
        EV.record(state, "threatened", "witnessed", action=text)
        DL.note_conflict(state)
    if said == "apology":
        EV.record(state, "apologized", "witnessed", action=text)
    if was_upset and said in ("kind", "apology", "affectionate"):
        EV.record(state, "comforted", "witnessed", action=text)
    if ("portrait" in low or "painting" in low) and ("family_portrait" in state["inventory"] or "?" in low):
        EV.record(state, "portrait_interest", "witnessed", action=text)
    if mira_asked and said in ("small_talk", "neutral") and "?" not in low:
        day = str(state["clock"]["day"])
        dodges = state["flags"].setdefault("dodges", {})
        dodges[day] = dodges.get(day, 0) + 1
        EV.record(state, "avoided_question", "witnessed", action=text)


def talk_context(state, denial):
    """(forced_intent, context) for a free-text line, based only on what Mira knows."""
    if denial and K.witnessed_today(state, "caught"):
        return "lie_detected", "The player is denying something you saw with your own eyes today. You know they are lying."
    if denial and K.ledger(state)["suspects"]:
        return None, "The player denies wrongdoing. You only suspect them; you did not see it. Probe, don't accuse."
    return None, None


def apply_talk(state, intent, player_text, denial=False, mira_asked=False):
    """Apply the validated intent of a free-text line. Lies about witnessed acts are caught.

    Stat changes use the reconciled intent (as in v1). Memory events use only the player's own
    words, read by the deterministic keyword rules, so model output can never create an event.
    """
    blocked = _guard(state)
    if blocked:
        return blocked
    if intent not in R.INTENT_EVENTS:
        intent = "neutral"
    forced, context = talk_context(state, denial)
    intent = forced or intent
    was_upset = E.upset(state)
    intent = _promise_event(state, intent)
    deltas = apply(state, intent)
    _record_talk(state, player_text, forced, was_upset, mira_asked)
    state["flags"]["talks"] += 1
    events = advance(state, 1) if state["flags"]["talks"] % 2 == 0 else []
    return {**_result(True, "", "talk", context, events=events, deltas=deltas), "event": intent}


def final_decision(state, decision):
    if not state["awaiting_final"]:
        return _result(False, "There is nothing to decide yet.")
    if decision == "stay_forever":
        EV.keep_promises(state)
        end(state, "devotion")
        return _result(True, "You take her hand. The gate stays closed, and you no longer mind.", "ending")
    if decision == "ask_leave":
        end(state, "failure_obsession" if state["rel"]["obsession"] >= 70 else "escape_blessing")
        return _result(True, "You ask her to let you go.", "ending")
    return _result(False, "Choose to stay or to leave.")


# --------------------------------------------------------------------------- view for the frontend
def reachable(state, room_id):
    """Can the player walk there from where they are (ignoring locks)? The garden only joins the hallway."""
    via = ROOM_LINKS.get(room_id) or ROOM_LINKS.get(state["room"])
    return not via or state["room"] == via or room_id == via or room_id == state["room"]


def room_view(state, room_id):
    r = ROOMS[room_id]
    return {"id": room_id, "name": r["name"], "description": r["description"], "locked": is_locked(state, room_id),
            "forbidden": r["forbidden"], "searched": not state["room_items"].get(room_id),
            "mira_here": mira_room(state) == room_id, "current": state["room"] == room_id,
            "reachable": reachable(state, room_id), "via": ROOM_LINKS.get(room_id)}


def view(state):
    a = activity(state)
    fresh = (state.get("last_line") or {}).get("action", 0) == state.get("action", 0)
    present = mira_present(state)
    c = state["clock"]
    mroom = mira_room(state)
    where = ROOMS[mroom]["name"] if mroom in ROOMS else MIRA_ONLY_PLACES.get(mroom, "somewhere in the house")
    return {
        "player_name": state["player_name"],
        "clock": {"day": c["day"], "phase": c["phase"], "time": time_label(state), "last_day": LAST_DAY,
                  "days_left": max(0, LAST_DAY - c["day"] + 1) if state["ultimatum_active"] else None},
        "ultimatum_active": state["ultimatum_active"],
        "room": room_view(state, state["room"]),
        "rooms": [room_view(state, r) for r in ROOM_ORDER],
        "stats": dict(state["rel"]),
        "relationship": {"level": R.level(state["rel"]), "mood": R.mood_label(state["rel"]),
                         "devotion_met": R.devotion_met(state["rel"]), "threshold": R.DEVOTION_THRESHOLD},
        "mira": {"activity": a["id"], "label": a["label"], "location": where, "present": present,
                 "awake": not a["asleep"], "can_talk": mira_can_see(state), "scene": SP.pose_for(state, a),
                 "feeling": (EM.hint_for(state, (state.get("last_line") or {}).get("expression") if fresh else None)
                             if present and not a["asleep"] else None)},
        # What to draw: the room's background and the single central Mira (Python decides; see sprites.py).
        "stage": SP.stage_view(state, a, present, fresh),
        "inventory": [{"id": i, **ITEMS[i]} for i in state["inventory"]],
        "features": features_view(state),
        "choices": available_choices(state),
        "escape": escape_outlook(state),
        "knowledge": K.ledger(state),
        "memories": EV.for_view(state),
        "narration": state.get("narration"),
        "last_line": state.get("last_line"),
        "log": state["log"][-8:],
        "ending": ending_view(state),
        "awaiting_final": state["awaiting_final"],
        # True when Mira's line belongs to the latest action (or is the scripted opening).
        "mira_spoke": fresh,
    }


# --------------------------------------------------------------------------- things to look at (Phase 3.5)
# room -> feature id -> {name, look (what you see), mira (what changes if she is with you), secret, record}
# Looking takes a little time. Only the "secret" features matter to her: she sees you study them.
FEATURES = {
    "garden": {
        "roses": {"name": "Black roses",
                  "look": "The roses are so dark they look black until the light finds them. Every stem has been "
                          "pruned by hand, and the oldest bush, by the wall, is thicker than your wrist.",
                  "mira": "\"That one was the first,\" Mira says softly, watching you. \"I planted it the winter I came here.\""},
        "moon_flowers": {"name": "Moon flowers",
                         "look": "Pale flowers fold shut in the daylight and open after dark. One bed is set apart, "
                                 "ringed with stones, and the soil there is newer than the rest.",
                         "mira": "Mira's smile thins as you lean over the ringed bed. \"Not that one, darling. Those are "
                                 "resting.\"",
                         "secret": True, "record": "garden_secret_noticed"},
        "fountain": {"name": "Stone fountain",
                     "look": "The fountain has been dry for years. Around the basin, half hidden by moss, someone has "
                             "carved: 'Seven days to be loved. Forever to be kept.'",
                     "mira": "\"My mother had that carved,\" Mira says. \"She thought it was romantic.\"",
                     "record": "fountain_read"},
        "bench": {"name": "Iron bench",
                  "look": "An iron bench for two faces the roses. One side is worn smooth; the other looks barely used. "
                          "Someone has scratched a small tally into the armrest: seven marks, then a line through them.",
                  "mira": "Mira sits on the worn side and pats the cold iron beside her."},
        "walls": {"name": "Garden walls",
                  "look": "The walls are three times your height and smooth as glass. Climbing roses cover them, thorns "
                          "turned outward. There is no door but the one back into the hallway.",
                  "mira": "\"Pretty, aren't they? The roses keep the walls company.\" She doesn't look at the wall at all."},
    },
}


def features_view(state):
    room = state["room"]
    seen = set(state["flags"].get("examined", []))
    return [{"id": fid, "name": f["name"], "seen": f"{room}:{fid}" in seen}
            for fid, f in FEATURES.get(room, {}).items()]


def examine(state, feature_id):
    """Look closely at something in the room. Takes a little time; she notices if she's watching."""
    blocked = _guard(state)
    if blocked:
        return blocked
    room = state["room"]
    feature = FEATURES.get(room, {}).get(feature_id)
    if not feature:
        return _result(False, "There is nothing like that here.")
    seen = state["flags"].setdefault("examined", [])
    key = f"{room}:{feature_id}"
    first = key not in seen
    if first:
        seen.append(key)
    watching = mira_can_see(state)
    msg = feature["look"] + (" " + feature["mira"] if watching and feature.get("mira") else "")
    deltas, mira_event, context = {}, None, None
    if watching and feature.get("secret") and first:
        deltas = apply(state, "garden_secret_witnessed")
        EV.record(state, feature["record"], "witnessed", room=room, action="Studied the ringed moon-flower bed.",
                  reaction="She told them those flowers are 'resting'.")
        mira_event = "garden_secret"
        context = ("The player is studying the ringed moon-flower bed with the newer soil, the one you never let anyone "
                   "touch. You don't explain it. You change the subject sweetly, with a thread of warning.")
    elif watching and feature.get("record") and not feature.get("secret") and first:
        EV.record(state, feature["record"], "witnessed", room=room, action=f"Looked at the {feature['name'].lower()}.")
    events = advance(state, 1)
    return _result(True, log(state, msg), mira_event, context, events=events, deltas=deltas)
