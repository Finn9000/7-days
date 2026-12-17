"""What the player sees: room backgrounds, the one central Mira image, and ending art.

Python decides every picture from game state; the frontend only draws what view() sends.
All ids are checked against the art manifest (app/assets.py), so nothing can point at a file
that does not exist. The rules for the central Mira, in order:

1. Ending: no stage Mira (the ending screen shows its own art).
2. Mira elsewhere: no Mira on the stage.
3. Mira asleep in this room: her sleeping pose.
4. A story scene from this action (blocking the door, grabbing your wrist, tea together...).
5. A line she spoke in this action: the face of that line. If she spoke first while busy with
   something and the face is a calm one, her activity pose stays.
6. Otherwise her activity pose (cooking, reading...), or her resting face from her feelings.

A line from an earlier action never overrides the current activity (rule 5 needs this action).
"""
import hashlib

from . import assets as A
from . import emotion_map as EM

EXPRESSIONS = tuple(i.split(".", 1)[1] for i in A.ids("expression")) or ("neutral",)

# Expression ids used before the new art (old saves, old prompts) -> the closest new sprite.
LEGACY_EXPRESSIONS = {
    "smiling": "happy", "laughing": "playful", "surprised": "shocked", "blushing": "blushing_deeply",
    "embarrassed": "blushing_deeply", "deeply_blushing": "blushing_deeply", "shy_smile": "shy",
    "loving_gaze": "loving", "playful_wink": "playful", "worried": "nervous", "confused": "curious",
    "jealous": "suspicious", "clingy": "longing", "suspicious_stare": "suspicious", "narrowed_eyes": "suspicious",
    "cold_expression": "cold", "angry_glare": "angry", "possessive_smile": "possessive",
    "obsessive_smile": "obsessive", "forced_smile": "nervous", "glowing_eyes": "threatening_02",
    "threatening_expression": "threatening_01", "demonic_rage": "threatening_03", "ending": "neutral",
}

# The five broad moods the v1 frontend used (still sent as line["mood"] for older clients).
MOOD_OF = {
    "happy": {"neutral", "happy", "curious", "playful", "realizing", "shocked"},
    "affectionate": {"loving", "shy", "blushing_deeply", "longing"},
    "sad": {"sad", "crying", "grieving", "disappointed", "pouting", "nervous", "scared"},
    "suspicious": {"suspicious", "cold", "annoyed", "disgusted"},
    "obsessive": {"angry", "possessive", "obsessive", "threatening_01", "threatening_02", "threatening_03",
                  "unhinged", "smiling_sadistically"},
}
CALM = {"neutral", "happy", "shy", "curious", "playful", "loving", "longing", "blushing_deeply", "realizing"}

# Mira's activity (mansion.activity ids) -> pose asset ids. None: shown by her face instead.
# Several poses: one is picked per phase, so she doesn't flicker between them.
POSES = {
    "cooking": ("activity.prepare_cook",),  # cooking.png has no real transparency (see manifest note)
    "reading": ("activity.reading",),
    "tea": ("activity.tea", "activity.tea_sipping"),
    "napping": ("activity.sleeping",),
    "sleeping": ("activity.sleeping",),
    "window": ("activity.looking_out",),
    "following": ("activity.standing_behind",),
    "watching": ("activity.standing_behind",),
    "vigil": ("activity.waiting_hallway",),
    "pacing": ("activity.waiting_hallway",),
    "seeking": ("activity.reaching_out",),
    "judgment": ("activity.takehand",),
    # The bath is private and Mira-only: she is never drawn there (not even the curtain silhouette,
    # activity.showering, which no map in this file uses). showering_done (in her robe) is kept for a
    # possible "just out of the bath" moment; see the Phase 2.5 report.
    "bathing": (),
    # The moon garden: you can join her there (Phase 3.5), or see her from the hallway window (GARDEN_VIEWS).
    "garden": ("activity.gardening_1", "activity.gardening_2", "activity.standing_garden"),
    "inspecting": None,
    "sulking": None,
}
# Activities whose pose is kept while she speaks (the priority order is in stage_view).
HELD_POSES = {"cooking", "reading", "tea"}
# Story scenes (mansion results and game events) -> pose asset ids, shown for that action only.
SCENE_POSES = {
    "blocking": "activity.block_door", "grab": "activity.grab_hand", "caught": "activity.standing_behind",
    "tea_offer": "activity.tea_sipping", "cook_together": "activity.feeding", "company": "activity.leaning",
    "embrace": "activity.hug", "garden_together": "activity.gardening_1", "hold_hands": "activity.takehand", "ultimatum": "activity.sitting_dining",
    "judgment": "activity.takehand",
}
SCENES = {**{k: v for k, v in POSES.items()}, **{k: (v,) for k, v in SCENE_POSES.items()}}

# Backend room ids (and the places only Mira goes) -> background asset ids.
ROOM_BACKGROUNDS = {
    "bedroom": "background.bedroom", "living_room": "background.living_room", "kitchen": "background.kitchen",
    "hallway": "background.hallway", "storage_room": "background.storage_room", "basement": "background.basement",
    "foyer": "background.front_gate", "garden": "background.garden",
}
PLACE_BACKGROUNDS = {}  # places only Mira goes that still have art (none since the garden became a room)
# Places the player can look at from a room without being there: place -> {room: caption}.
# From the hallway window she cannot hear you; walk out through the garden door to talk to her.
GARDEN_VIEWS = {"garden": {"hallway": {
    "activity.gardening_1": "Mira kneels among the roses, humming as she waters them.",
    "activity.gardening_2": "Mira waters the roses in the moon garden, smiling to herself.",
    "activity.standing_garden": "Mira stands in the moon garden, watering can in hand, "
                                "looking up at the house.",
}}}

# Ending key -> cinematic art, the lead-in scene(s) before it, and her face in the final line.
# How each ending is staged (Mira_figma/src/EndingCinematic.tsx): "blood" is the kill cinematic and is
# used only by the two endings where Mira kills the player. Chosen by exact key, never by type.
PRESENTATIONS = ("blood", "chains", "embrace", "dawn", "farewell")
ENDING_ART = {
    "failure_trust": {"presentation": "blood", "art": "ending.failure_trust", "outcome": "death", "expression": "threatening_02",
                      "lead_in": [("ending_scene.kill_lunge", "Her smile breaks. Then she lunges.")]},
    "failure_judgment": {"presentation": "blood", "art": "ending.failure_judgment", "outcome": "death", "expression": "smiling_sadistically",
                         "lead_in": [("ending_scene.about_to_kill",
                                      "The seventh midnight. She walks toward you slowly, smiling, the knife held low.")]},
    "failure_obsession": {"presentation": "chains", "art": "ending.failure_obsession", "outcome": "captivity", "expression": "unhinged",
                          "lead_in": [("ending_scene.about_to_chain",
                                       "\"Leave? No, no, no. I won't lose you.\" A chain rattles in her hands.")]},
    "devotion": {"presentation": "embrace", "art": "ending.devotion", "outcome": "together", "expression": "loving",
                 "lead_in": [("activity.hug", "You take her hand. She pulls you into her arms and doesn't let go.")]},
    "escape": {"presentation": "dawn", "art": "ending.escape", "outcome": "freedom", "expression": None, "lead_in": []},
    "escape_blessing": {"presentation": "farewell", "art": "ending.mercy", "outcome": "freedom", "expression": "loving", "place": "foyer",
                        "lead_in": [("activity.open_gate_ending",
                                     "She walks you to the gate herself and lifts the chain away.")]},
}


def normalize(expression):
    """A valid expression id for any id old or new, or None if it is unknown."""
    if expression in EXPRESSIONS:
        return expression
    new = LEGACY_EXPRESSIONS.get(expression)
    return new if new in EXPRESSIONS else None


def mood_of(expression):
    expression = normalize(expression) or "neutral"
    return next((m for m, faces in MOOD_OF.items() if expression in faces), "happy")


def expression_image(expression):
    return A.image(f"expression.{normalize(expression) or 'neutral'}")


def _choose(options, state):
    """One pose from several, fixed for the current phase."""
    usable = [o for o in options if A.exists(o)]
    if not usable:
        return None
    c = state.get("clock", {})
    h = int(hashlib.md5(f"{state.get('seed')}-{c.get('day')}-{c.get('phase')}".encode()).hexdigest(), 16)
    return usable[h % len(usable)]


def pose_for(state, act):
    """The activity pose asset id for what Mira is doing now, or None."""
    if act["id"] == "following" and state.get("clock", {}).get("day") == 0:
        return None  # showing the guest around on the first evening: just her
    return _choose(POSES.get(act["id"]) or (), state)


def background(room_id):
    aid = ROOM_BACKGROUNDS.get(room_id) or PLACE_BACKGROUNDS.get(room_id)
    return A.image(aid, fallback=None) if aid else None


def _mira(kind, asset_id, label=None, expression=None, emotion=None):
    img = A.image(asset_id)
    if not img:
        img, kind = A.image(A.FALLBACK_EXPRESSION), "expression"
    return {"kind": kind, **img, "label": label, "expression": expression, "emotion": emotion}


def stage_view(state, act, present, fresh):
    """The stage: the room's background and the single central image of Mira (or none)."""
    stage = {"background": background(state["room"]), "mira": None}
    if state.get("ending"):
        return stage
    if not present:
        view = GARDEN_VIEWS.get(act.get("room"), {}).get(state.get("room"))
        pose = pose_for(state, act) if view else None
        if pose and pose in view and A.exists(pose) and background(act["room"]):
            # A view out of the window: her place and her, at a distance. She can't see or hear you.
            stage["background"] = background(act["room"])
            stage["mira"] = _mira("glimpse", pose, act["label"])
            stage["through"] = {"room": state["room"], "place": act["room"], "caption": view[pose]}
        return stage
    if act["asleep"]:
        stage["mira"] = _mira("asleep", pose_for(state, act) or "activity.sleeping", act["label"])
        return stage
    line = state.get("last_line") or {}
    pose = pose_for(state, act)
    if fresh and line:
        scene = SCENE_POSES.get(line.get("scene"))
        if scene and A.exists(scene):
            stage["mira"] = _mira("scene", scene, act["label"], normalize(line.get("expression")), line.get("emotion"))
            return stage
        face = normalize(line.get("expression")) or "neutral"
        if pose and act["id"] in HELD_POSES and face not in EM.POSE_BREAKING:
            # Her hands are busy (cooking, reading, tea): she keeps the pose while she talks; the face
            # travels with it as metadata. Only a startling or hostile face makes her drop what she's doing.
            stage["mira"] = _mira("activity", pose, act["label"], face, line.get("emotion"))
            return stage
        if not (pose and line.get("initiated") and face in CALM):
            stage["mira"] = _mira("expression", f"expression.{face}", act["label"], face, line.get("emotion"))
            return stage
    if pose:
        stage["mira"] = _mira("activity", pose, act["label"])
        return stage
    label, face = EM.resting(state)
    stage["mira"] = _mira("expression", f"expression.{face}", act["label"], face, label)
    return stage


def ending_view(ending, room=None):
    """Art for an ending, chosen by its exact key (never by its broad type).

    Lead-in scenes play first over a room background (the player's room, or where the ending
    happens), then the full cinematic illustration.
    """
    if not ending:
        return None
    info = ENDING_ART.get(ending.get("key"))
    if not info:
        return {**ending, "art": None, "lead_in": [], "outcome": None, "presentation": None}
    bg = background(info.get("place") or room)
    lead = [{"text": text, **A.image(aid, fallback=None), "background": bg}
            for aid, text in info["lead_in"] if A.exists(aid)]
    return {**ending, "art": A.image(info["art"], fallback=None), "lead_in": lead, "outcome": info["outcome"],
            "presentation": info["presentation"]}


def check():
    """Every id used above must be in the manifest. Returns the missing ones (tests call this)."""
    used = {i for opts in POSES.values() if opts for i in opts} | set(SCENE_POSES.values())
    used |= set(ROOM_BACKGROUNDS.values()) | set(PLACE_BACKGROUNDS.values())
    for info in ENDING_ART.values():
        used.add(info["art"])
        used |= {aid for aid, _ in info["lead_in"]}
    faces = {f for lab in EM.LABELS.values() for f in lab[2]} | set(EM.HORROR.values()) | set(LEGACY_EXPRESSIONS.values())
    faces |= {i["expression"] for i in ENDING_ART.values() if i["expression"]} | CALM
    used |= {f"expression.{f}" for f in faces}
    return sorted(i for i in used if not A.exists(i))
