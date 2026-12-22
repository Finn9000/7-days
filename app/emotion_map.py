"""From emotion to face: GoEmotions labels, Plutchik families and Mira's 29 expression sprites.

How a face is chosen (all deterministic Python):
1. Every line has an emotional label. Scripted lines get one from EVENT_EMOTION; the model may
   suggest a GoEmotions label and an expression, but both are validated here.
2. The label's intensity comes from Mira's hidden feelings (app/emotion.py), unless the event
   fixes it. A label has a sprite for low, medium and high intensity (LABELS).
3. Her personality bends the result (personalise): high Obsession turns affection and fear of
   abandonment into possessiveness, never into anger by itself.
4. Horror faces are gated (gate): menace, cruelty and the unhinged look appear only when the
   relationship or the moment has earned them; otherwise a milder face of the same family.

Three layers are kept apart (decide()):
  feeling  what she feels inside: her strongest hidden feeling (app/emotion.py), persistent between lines;
  label    the emotion of the line she is saying now (GoEmotions or a dark dyad);
  face     what she shows: the label's face, bent by personality, gated, kept consistent with the line,
           and smoothed so a strong reaction fades over a few lines instead of resetting.
The same decision gives the voice delivery (DELIVERY), so face and voice never disagree.

Plutchik's wheel gives each label a family (joy, trust, fear, surprise, sadness, disgust, anger,
anticipation) and intensity names. GoEmotions has no labels for Mira's darker side, so four
Plutchik dyads are added: possessiveness, obsession, menace and cruelty.
"""
from . import emotion as E

# Plutchik families with their intensity names (mild, basic, intense).
PLUTCHIK = {
    "joy": ("serenity", "joy", "ecstasy"), "trust": ("acceptance", "trust", "admiration"),
    "fear": ("apprehension", "fear", "terror"), "surprise": ("distraction", "surprise", "amazement"),
    "sadness": ("pensiveness", "sadness", "grief"), "disgust": ("boredom", "disgust", "loathing"),
    "anger": ("annoyance", "anger", "rage"), "anticipation": ("interest", "anticipation", "vigilance"),
}

# label -> (polarity, Plutchik family, (low, medium, high) expression ids, hidden feeling that sets intensity)
LABELS = {
    # GoEmotions, positive
    "admiration": ("positive", "trust", ("blushing_deeply", "loving", "loving"), "happiness"),
    "amusement": ("positive", "joy", ("happy", "playful", "playful"), "happiness"),
    "approval": ("positive", "trust", ("neutral", "happy", "happy"), "happiness"),
    "caring": ("positive", "trust", ("shy", "loving", "loving"), "calm"),
    "desire": ("positive", "anticipation", ("longing", "longing", "loving"), "loneliness"),
    "excitement": ("positive", "joy", ("happy", "happy", "playful"), "happiness"),
    "gratitude": ("positive", "trust", ("happy", "shy", "loving"), "calm"),
    "joy": ("positive", "joy", ("happy", "happy", "playful"), "happiness"),
    "love": ("positive", "joy", ("longing", "loving", "loving"), "happiness"),
    "optimism": ("positive", "anticipation", ("neutral", "happy", "happy"), "happiness"),
    "pride": ("positive", "joy", ("happy", "playful", "playful"), "happiness"),
    "relief": ("positive", "trust", ("shy", "shy", "loving"), "calm"),
    # GoEmotions, negative
    "anger": ("negative", "anger", ("annoyed", "angry", "angry"), "frustration"),
    "annoyance": ("negative", "anger", ("pouting", "annoyed", "annoyed"), "frustration"),
    "disappointment": ("negative", "sadness", ("disappointed", "disappointed", "cold"), "frustration"),
    "disapproval": ("negative", "disgust", ("suspicious", "cold", "cold"), "frustration"),
    "disgust": ("negative", "disgust", ("disgusted", "disgusted", "disgusted"), "frustration"),
    "embarrassment": ("negative", "fear", ("shy", "blushing_deeply", "blushing_deeply"), "happiness"),
    "fear": ("negative", "fear", ("nervous", "nervous", "scared"), "abandonment_fear"),
    "grief": ("negative", "sadness", ("sad", "grieving", "grieving"), "loneliness"),
    "nervousness": ("negative", "fear", ("nervous", "nervous", "scared"), "abandonment_fear"),
    "remorse": ("negative", "sadness", ("sad", "grieving", "grieving"), "loneliness"),
    "sadness": ("negative", "sadness", ("sad", "sad", "crying"), "loneliness"),
    # GoEmotions, ambiguous
    "confusion": ("ambiguous", "surprise", ("curious", "curious", "shocked"), "curiosity"),
    "curiosity": ("ambiguous", "anticipation", ("curious", "curious", "curious"), "curiosity"),
    "realization": ("ambiguous", "surprise", ("realizing", "realizing", "realizing"), "curiosity"),
    "surprise": ("ambiguous", "surprise", ("shocked", "shocked", "shocked"), "curiosity"),
    "neutral": ("ambiguous", "trust", ("neutral", "neutral", "neutral"), "calm"),
    # Plutchik dyads for Mira's dark side (not in GoEmotions)
    # Distrust of something she knows: the "shh" face for quiet doubt, open anger when it is strong.
    "suspicion": ("dark", "anticipation", ("suspicious", "suspicious", "angry"), "frustration"),
    "possessiveness": ("dark", "anticipation", ("possessive", "possessive", "obsessive"), "possessiveness"),
    "obsession": ("dark", "anticipation", ("possessive", "obsessive", "unhinged"), "possessiveness"),
    "menace": ("dark", "anger", ("threatening_01", "threatening_01", "threatening_02"), "frustration"),
    "cruelty": ("dark", "anger", ("smiling_sadistically", "smiling_sadistically", "smiling_sadistically"), "frustration"),
}
GOEMOTIONS = tuple(k for k, v in LABELS.items() if v[0] != "dark")

# Faces that need an earned reason to appear, and the milder face used otherwise.
HORROR = {"threatening_01": "cold", "threatening_02": "cold", "threatening_03": "cold", "unhinged": "possessive",
          "smiling_sadistically": "suspicious", "obsessive": "possessive"}
# Scripted moments that earn a horror face by themselves.
HORROR_KEYS = {"ultimatum", "caught_escaping", "threat", "lie_detected", "forbidden_entered", "ending",
               "caught_escaping_promise", "leave_after_escape"}

# Scripted line key -> (label, fixed intensity or None to read it from her feelings)
EVENT_EMOTION = {
    "ultimatum": ("obsession", "medium"), "judgment_pass": ("love", "high"),
    "caught_searching": ("disapproval", "low"), "caught_escaping": ("menace", "medium"),
    "caught_escaping_promise": ("disappointment", "high"), "forbidden_blocked": ("disapproval", "high"),
    "garden_secret": ("nervousness", "medium"),
    "forbidden_entered": ("anger", "high"), "tampering": ("disapproval", "low"),
    "lie_detected": ("suspicion", "high"), "suspect_probe": ("suspicion", "low"),
    "curious": ("curiosity", None), "kind": ("gratitude", None), "affectionate": ("embarrassment", "medium"),
    "honest": ("approval", None), "apology": ("relief", None), "promise_stay": ("relief", "high"),
    "promise_stay_doubted": ("disapproval", "low"), "promise_after_betrayal": ("disapproval", "low"),
    "ask_about_leaving": ("nervousness", None), "refuse_stay": ("disappointment", None),
    "rude": ("sadness", "low"), "threat": ("menace", None), "small_talk": ("joy", "low"),
    "neutral": ("neutral", None), "help_cook": ("joy", None), "share_tea": ("caring", "low"),
    "keep_company": ("love", "medium"), "portrait": ("nervousness", "low"), "portrait_trusted": ("grief", "medium"),
    "leave_after_escape": ("possessiveness", "high"), "leave_fear": ("fear", "high"),
    "trust_witnessed": ("suspicion", "low"), "trust_suspected": ("suspicion", "low"),
    "portrait_again": ("disapproval", "low"), "comforted": ("relief", None), "habit_company": ("possessiveness", "low"),
    "notice_dodging": ("annoyance", "low"), "tea_ritual": ("gratitude", "low"),
    # conversation follow-ups (app/conversation.py, offline lines)
    "convo_clarify": ("confusion", "low"), "convo_recall": ("caring", "low"), "convo_answer": ("approval", "low"),
    "convo_joke": ("amusement", "medium"), "convo_feeling": ("caring", "medium"),
    "convo_follow_outside": ("fear", "low"), "convo_follow_locks": ("caring", "low"),
    "convo_follow_guest": ("nervousness", "low"), "convo_follow_portrait": ("nervousness", "low"),
    "convo_follow_garden": ("joy", "low"), "convo_follow_seven_days": ("desire", "medium"),
    "convo_follow_past": ("desire", "low"), "convo_follow_mira": ("amusement", "medium"),
    "convo_follow_player": ("caring", "low"), "convo_follow_leave": ("annoyance", "low"),
    "convo_follow_mansion": ("curiosity", "low"), "convo_follow_sleep": ("amusement", "low"),
    # what kind of question it was (Phase 4.1.1 fallbacks)
    "convo_meta": ("confusion", "low"), "convo_forbidden": ("annoyance", "low"), "convo_key": ("disapproval", "low"),
    "convo_unknown": ("confusion", "low"), "convo_guest_hidden": ("nervousness", "low"),
    "convo_guest_hint": ("sadness", "low"), "convo_guest_told": ("grief", "medium"),
    "convo_painful": ("sadness", "low"), "convo_plain": ("neutral", None),
    "convo_conflict": ("curiosity", "medium"),  # Phase 4.2.1: they said two things that don't fit
    # her strongest hidden feeling colouring idle talk (mira_ai.continuity_key)
    "mood_abandonment_fear": ("fear", None), "mood_frustration": ("annoyance", None),
    "mood_possessiveness": ("possessiveness", None), "mood_loneliness": ("desire", "low"),
    "mood_jealousy": ("disapproval", "low"), "mood_happiness": ("joy", None), "mood_calm": ("caring", "low"),
    "mood_curiosity": ("curiosity", None),
}
# Hidden feeling -> label, for her resting face when nothing in particular is happening.
FEELING_LABEL = {
    "abandonment_fear": "fear", "frustration": "annoyance", "possessiveness": "possessiveness",
    "loneliness": "desire", "jealousy": "disapproval", "happiness": "joy", "calm": "caring", "curiosity": "curiosity",
}
LEVELS = ("low", "medium", "high")


def intensity(state, label):
    """low / medium / high, from the hidden feeling that drives this label."""
    feel = LABELS[label][3]
    v = E.ensure(state)[feel]
    return "high" if v >= 75 else "medium" if v >= 50 else "low"


def raw_face(label, level):
    return LABELS[label][2][LEVELS.index(level)]


BETRAYALS = ("escape_caught", "promise_broken", "lie_caught", "forbidden_room")


def betrayals(state):
    """Betrayals she witnessed herself (recorded events only: what she never saw cannot show)."""
    return sum(e.get("count", 1) for e in state.get("events", []) if e.get("type") in BETRAYALS)


def dark_allowed(state, key=None):
    """Horror faces only when the moment or the history has earned them, never from a number alone.

    Earned by: a scripted horror moment; Trust nearly gone; or a high stat or raw feeling *together with*
    a betrayal she witnessed (an escape she caught, a broken promise, a lie, a forbidden room)."""
    rel, emo = state.get("rel", {}), E.ensure(state)
    if key in HORROR_KEYS or rel.get("trust", 50) < 20:
        return True
    strained = (rel.get("obsession", 0) >= 70 or rel.get("suspicion", 0) >= 70 or emo["frustration"] >= 70
                or emo["abandonment_fear"] >= 80)
    return strained and betrayals(state) > 0


def personalise(state, label, face):
    """Mira's personality bends a generic face."""
    rel, emo = state.get("rel", {}), E.ensure(state)
    obsessed = rel.get("obsession", 0) >= 70
    if obsessed and label in ("love", "desire", "caring", "admiration", "fear", "nervousness"):
        return "possessive"  # high Obsession: clinging, not anger
    if obsessed and label in ("disappointment", "sadness", "anger", "annoyance", "disapproval") and face not in HORROR:
        return "possessive"  # rejected while obsessed: she holds on tighter (possessive, not unhinged)
    if label in ("fear", "nervousness") and emo["possessiveness"] >= 45:
        return "possessive"  # her fear of abandonment shows as holding on, once she feels she owns you
    if label == "neutral" and face == "neutral":
        # Ordinary talk still carries the relationship: a subtle face instead of a blank one.
        if emo["curiosity"] >= 60:
            return "curious"
        if rel.get("affection", 0) >= 55 and rel.get("suspicion", 0) < 50:
            return "shy"
    if label == "relief" and emo["frustration"] >= 45:
        return "pouting"  # an apology helps, but she is still hurt
    if label == "sadness" and emo["frustration"] >= 55:
        return "annoyed"
    if label == "menace" and rel.get("trust", 50) < 10:
        return "threatening_03"
    return face


def gate(state, face, key=None):
    """Return a face she is allowed to show now: horror faces soften unless earned."""
    if face in HORROR and not dark_allowed(state, key):
        return HORROR[face]
    return face


def face_for(state, label, level=None, key=None):
    """The expression id for an emotional label in the current state."""
    if label not in LABELS:
        label = "neutral"
    level = level or intensity(state, label)
    return gate(state, personalise(state, label, raw_face(label, level)), key)


def face_for_key(state, key, default_label="neutral"):
    label, level = EVENT_EMOTION.get(key, (default_label, None))
    return label, face_for(state, label, level, key)


def resting(state):
    """(label, face) for when she is simply there: her strongest feeling, else the relationship."""
    rel = state.get("rel", {})
    dim = E.dominant(state)
    if rel.get("trust", 50) < 20:
        return "disapproval", gate(state, "cold")
    if rel.get("obsession", 0) >= 70:
        return "possessiveness", "possessive"
    if dim:
        label = FEELING_LABEL[dim]
        return label, face_for(state, label)
    if rel.get("suspicion", 0) >= 55:
        return "disapproval", "suspicious"
    if rel.get("affection", 0) >= 60:
        return "love", face_for(state, "love", "medium")
    return "neutral", "neutral"


# --------------------------------------------------------------------------- the 29 faces, as drawn
# From a visual audit of each PNG (Phase 3), not from the file names. Used by decide(), the developer
# preview (/api/dev/expressions) and the voice: each face has one delivery preset (app/voice_presets.py).
# id: (what the art shows, what it means, intensity, use, avoid, fallback face, delivery preset)
FACES = {
    "neutral": ("Soft closed-mouth look, calm eyes", "even, attentive", "low",
                "greetings, ordinary talk, answering plainly", "strong moments of any kind", "neutral", "neutral"),
    "happy": ("Wink, wide open smile, a heart beside her", "delight, glee", "high",
              "real joy: a gift, a shared laugh, good news", "mild warmth or politeness (use neutral or shy)",
              "neutral", "happy"),
    "playful": ("Wink, open grin, finger at her cheek", "teasing, mischief", "medium",
                "teasing, jokes, light flirting", "serious or sad talk", "happy", "playful"),
    "loving": ("Soft smile, hand on her chest, gentle eyes", "tender affection", "medium",
               "affectionate talk, caring, a sincere promise", "anger, suspicion", "shy", "loving"),
    "shy": ("Blush, small smile, hands clasped", "bashful warmth, gratitude", "low",
            "a compliment, thanks, a sincere apology accepted", "anger, menace", "neutral", "shy"),
    "blushing_deeply": ("Deep blush, hands over her mouth", "flustered, overwhelmed by affection", "high",
                        "a bold compliment or confession", "anything cold or hostile", "shy", "shy"),
    "curious": ("Finger to her chin, small open mouth", "interest, a question", "low",
                "asking, wondering, small surprises", "fear, grief", "neutral", "neutral"),
    "realizing": ("Hand to her lips, eyes wide, mouth open", "realization, sudden understanding", "medium",
                  "a discovery, putting things together", "routine talk", "curious", "neutral"),
    "nervous": ("Wide spiral eyes, worried open mouth, fists at her chest", "anxiety, worry", "medium",
                "talk of leaving, unease, a guilty conscience", "happy moments", "curious", "fearful"),
    "sad": ("Downcast eyes, small frown, hand at her collar", "sadness, hurt", "medium",
            "hurt feelings, remorse, rudeness", "joy", "disappointed", "sad"),
    "grieving": ("Tears, trembling mouth, hand on her heart", "grief, deep remorse", "high",
                 "loss, the portrait, realizing she hurt you", "anything light", "sad", "grieving"),
    "crying": ("Tears streaming, open sobbing mouth", "crying, despair", "high",
               "heartbreak, rejection at its worst", "small slights (use sad)", "sad", "grieving"),
    "disappointed": ("Half-lidded eyes, flat mouth, a little flushed", "disappointment, let down", "medium",
                     "a broken promise, a refusal", "joy", "sad", "disappointed"),
    "annoyed": ("Pursed mouth, side glance, a puff of breath", "irritation", "low",
                "dodged questions, small rudeness", "real danger", "pouting", "angry"),
    "pouting": ("Pouting lips, flushed cheeks, side glance", "sulking, still hurt", "low",
                "an apology while she is still hurt, playful sulking", "menace", "annoyed", "disappointed"),
    "angry": ("Gritted teeth, glare, anger mark", "anger", "high",
              "a lie she saw through, a threat, a forbidden room", "mild annoyance", "annoyed", "angry"),
    "disgusted": ("Recoiling, hand raised, mouth twisted", "disgust, revulsion", "medium",
                  "something vile, cruelty from the player", "ordinary talk", "cold", "angry"),
    "cold": ("Pale, flat stare, no smile", "coldness, emotional distance", "medium",
             "distrust, a betrayal remembered, low trust", "warm talk", "neutral", "disappointed"),
    "suspicious": ("Finger over her lips ('shh'), narrowed eyes", "secretive doubt, quiet suspicion", "medium",
                   "questions about where you were, lies, secrets", "open rage (use angry)", "cold", "suspicious"),
    "scared": ("Fearful open mouth, tears at the eyes, hands raised", "fear", "high",
               "being frightened by the player, sudden danger", "possessive moments", "nervous", "fearful"),
    "shocked": ("'!?' marks, hand to her face, eyes wide", "shock, astonishment", "high",
                "an unexpected discovery or confession", "routine talk", "realizing", "fearful"),
    "longing": ("Breathless blush, tilted head, soft gaze", "yearning, desire for closeness", "medium",
                "loneliness, wanting company, confiding", "hostility", "loving", "loving"),
    "possessive": ("Flushed, smitten smile, hand on her chest", "clinging, 'you're mine' sweetness", "medium",
                   "high Obsession, fear of losing you, rejection while obsessed", "ordinary greetings",
                   "longing", "possessive"),
    "obsessive": ("Smug tilted smile, hand reaching out", "fixation, unsettling devotion", "high",
                  "repeated escape attempts, obsession with a witnessed betrayal", "anything without cause",
                  "possessive", "obsessive"),
    "smiling_sadistically": ("Shadowed face, wide smile", "cruel enjoyment", "high",
                             "scripted cruelty after betrayal", "anything unearned", "suspicious", "threatening"),
    "threatening_01": ("Black face, white crescent eyes and smile", "menace", "high",
                       "catching an escape, an ultimatum", "anything unearned", "cold", "threatening"),
    "threatening_02": ("Dark silhouette with glowing eyes", "dread, deadly menace", "high",
                       "endings, the worst betrayals", "anything unearned", "cold", "threatening"),
    "threatening_03": ("Shadowed head, crescent smile (variant)", "menace", "high",
                       "menace when Trust is gone", "anything unearned", "cold", "threatening"),
    "unhinged": ("Wide spiral eyes, manic open grin", "madness, total fixation", "high",
                 "scripted breaking points only", "high Obsession alone", "possessive", "obsessive"),
}

# Faces a held activity (hands busy cooking, reading, tea) gives way to: she drops what she is doing.
POSE_BREAKING = {"shocked", "scared", "angry", "disgusted", "crying", "grieving", "obsessive", "unhinged",
                 "smiling_sadistically", "threatening_01", "threatening_02", "threatening_03"}

# Lines with a clear tone, from the words themselves (deterministic). Used to reconcile a model's label with
# what the line actually says: a threatening line never gets a happy face.
TEXT_CUES = (
    ("menace", ("you'll regret", "or else", "i won't let you", "you can't leave", "you're not going anywhere",
                "never leave this house", "make you stay", "if you try that again", "don't make me")),
    ("possessiveness", ("you're mine", "you are mine", "only mine", "belong to me", "promised you wouldn't leave",
                        "promised you'd stay", "never let you go", "you promised")),
    ("suspicion", ("why were you", "where were you", "what were you doing", "don't lie", "you lied", "liar",
                   "tell me the truth")),
    ("sadness", ("i'm sorry i hurt", "i hurt you", "i didn't mean to hurt", "forgive me")),
    ("caring", ("i was worried", "beginning to worry", "are you alright", "are you hurt", "you must be hungry",
                "you're home", "rest now")),
)
POLARITY_FAMILY = {"positive": "warm", "negative": "cool", "ambiguous": "even", "dark": "dark"}
WARM_FACES = {"happy", "playful", "loving", "shy", "blushing_deeply", "longing"}
# Strong reactions that should be felt for a few lines after, not reset on the next one.
LINGER = {"menace": 4, "suspicion": 3, "disappointment": 3, "anger": 3, "possessiveness": 3, "sadness": 2,
          "grief": 3, "remorse": 2, "fear": 2, "disapproval": 2}
RECOVERY_KEYS = {"apology", "kind", "comforted", "promise_stay", "affectionate", "share_tea", "help_cook",
                 "keep_company"}
IDLE_KEYS = {"neutral", "small_talk", "curious"}
# What the mood hint says while a face that is not at ease is showing. Her inner feelings may still be
# calm or happy, but the hint describes what the player sees right now.
FACE_HINTS = {
    "nervous": "Her smile has gone thin and careful.", "scared": "She has gone very still.",
    "shocked": "She looks caught off guard.", "suspicious": "She is watching you closely.",
    "cold": "Her voice has cooled.", "annoyed": "She is plainly irritated.", "angry": "She is angry, and not hiding it.",
    "pouting": "She is sulking a little.", "disappointed": "She looks let down.", "sad": "She seems sad.",
    "grieving": "Something old is hurting her.", "crying": "She is crying.", "disgusted": "She looks repulsed.",
    "possessive": "She stays a little too close.", "obsessive": "She can't take her eyes off you.",
    "realizing": "Something has just occurred to her.",
}


def hint_for(state, face):
    """The mood hint: her shown face first when it is not at ease, otherwise her inner feeling."""
    return FACE_HINTS.get(face) or E.hint(state)


# Faces that read as distrust or coldness; they need a reason (her words, her suspicion, a betrayal).
# ("cold" is left out: it is the safe face a gated horror face becomes.)
WARY_FACES = {"suspicious", "angry", "pouting"}
# Inner feelings she hides behind a polite face when her words are sweet, and the face she wears then.
MASKED_FEELINGS = {"jealousy", "frustration", "abandonment_fear"}
MASK_FACE = {"jealousy": "neutral", "frustration": "shy", "abandonment_fear": "nervous"}


def text_cue(text):
    t = (text or "").lower().replace("’", "'")
    return next((label for label, cues in TEXT_CUES if any(c in t for c in cues)), None)


def _linger_face(state, label):
    """A softened face of a lingering reaction: the low end of the label, still gated."""
    return gate(state, personalise(state, label, raw_face(label, "low")))


def decide(state, key, label, face, text=None, source="fallback"):
    """Reconcile feeling, line emotion and face into one decision (the face and the voice both use it).

    key: the scripted line key; label, face: the proposal (scripted default or validated model output).
    Returns {"feeling", "label", "face", "delivery", "lingering"} and updates state["face_memory"].
    """
    feeling = E.dominant(state)
    cue = text_cue(text)
    # 1. The words win over a model label that contradicts them (no happy face on a threat).
    if cue and (label not in LABELS or LABELS[label][0] != LABELS[cue][0]) and face in WARM_FACES | {"neutral"}:
        if not (cue == "caring" and LABELS.get(label, ("",))[0] == "positive"):
            label, face = cue, face_for(state, cue, key=key)
    if face in WARM_FACES and LABELS.get(label, ("ambiguous",))[0] in ("negative", "dark"):
        face = face_for(state, label, key=key)
    # ...and no wary or cold face on pleased or curious words when nothing has made her wary.
    if (face in WARY_FACES and not cue and LABELS.get(label, ("",))[0] in ("positive", "ambiguous")
            and state["rel"]["suspicion"] < 50 and not betrayals(state)):
        face = face_for(state, label, key=key)
    # 2. Continuity: a strong reaction lingers over idle lines and fades; kindness speeds recovery.
    memory = state.get("face_memory") or {}
    if key in RECOVERY_KEYS and memory:
        memory["lines"] = memory.get("lines", 0) - 2
    if key in IDLE_KEYS and memory.get("lines", 0) > 0 and memory.get("label") in LABELS:
        label, face = memory["label"], _linger_face(state, memory["label"])
        memory["lines"] -= 1
    elif label in LINGER and key not in IDLE_KEYS and not key.startswith("convo_"):
        memory = {"label": label, "lines": LINGER[label]}
    memory = memory if memory.get("lines", 0) > 0 else {}
    state["face_memory"] = memory
    face = gate(state, face, key)
    # 3. Concealment: a hurt, jealous or frightened Mira saying something sweet keeps a polite face, not a
    #    beaming one. Her words stay warm; the face and the voice are a little restrained.
    masked = False
    if feeling in MASKED_FEELINGS and face in ("happy", "playful") and LABELS.get(label, ("",))[0] == "positive":
        face, masked = MASK_FACE[feeling], True
    delivery = FACES.get(face, FACES["neutral"])[6]
    return {"feeling": feeling, "label": label if label in LABELS else "neutral", "face": face,
            "delivery": delivery, "lingering": bool(memory), "masked": masked}
