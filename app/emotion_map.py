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
    "admiration": ("positive", "trust", ("shy", "loving", "loving"), "happiness"),
    "amusement": ("positive", "joy", ("happy", "playful", "playful"), "happiness"),
    "approval": ("positive", "trust", ("neutral", "happy", "happy"), "happiness"),
    "caring": ("positive", "trust", ("shy", "loving", "loving"), "calm"),
    "desire": ("positive", "anticipation", ("longing", "longing", "loving"), "loneliness"),
    "excitement": ("positive", "joy", ("happy", "happy", "playful"), "happiness"),
    "gratitude": ("positive", "trust", ("shy", "shy", "loving"), "calm"),
    "joy": ("positive", "joy", ("happy", "happy", "playful"), "happiness"),
    "love": ("positive", "joy", ("shy", "loving", "loving"), "happiness"),
    "optimism": ("positive", "anticipation", ("neutral", "happy", "happy"), "happiness"),
    "pride": ("positive", "joy", ("happy", "playful", "playful"), "happiness"),
    "relief": ("positive", "trust", ("shy", "shy", "loving"), "calm"),
    # GoEmotions, negative
    "anger": ("negative", "anger", ("annoyed", "angry", "angry"), "frustration"),
    "annoyance": ("negative", "anger", ("pouting", "annoyed", "annoyed"), "frustration"),
    "disappointment": ("negative", "sadness", ("disappointed", "disappointed", "sad"), "frustration"),
    "disapproval": ("negative", "disgust", ("suspicious", "cold", "cold"), "frustration"),
    "disgust": ("negative", "disgust", ("disgusted", "disgusted", "disgusted"), "frustration"),
    "embarrassment": ("negative", "fear", ("shy", "blushing_deeply", "blushing_deeply"), "happiness"),
    "fear": ("negative", "fear", ("nervous", "nervous", "scared"), "abandonment_fear"),
    "grief": ("negative", "sadness", ("sad", "grieving", "grieving"), "loneliness"),
    "nervousness": ("negative", "fear", ("nervous", "nervous", "scared"), "abandonment_fear"),
    "remorse": ("negative", "sadness", ("sad", "sad", "crying"), "loneliness"),
    "sadness": ("negative", "sadness", ("sad", "sad", "crying"), "loneliness"),
    # GoEmotions, ambiguous
    "confusion": ("ambiguous", "surprise", ("curious", "curious", "shocked"), "curiosity"),
    "curiosity": ("ambiguous", "anticipation", ("curious", "curious", "curious"), "curiosity"),
    "realization": ("ambiguous", "surprise", ("realizing", "realizing", "realizing"), "curiosity"),
    "surprise": ("ambiguous", "surprise", ("shocked", "shocked", "shocked"), "curiosity"),
    "neutral": ("ambiguous", "trust", ("neutral", "neutral", "neutral"), "calm"),
    # Plutchik dyads for Mira's dark side (not in GoEmotions)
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
    "caught_escaping_promise": ("sadness", "high"), "forbidden_blocked": ("disapproval", "high"),
    "forbidden_entered": ("anger", "high"), "tampering": ("disapproval", "low"),
    "lie_detected": ("disapproval", "high"), "suspect_probe": ("disapproval", "low"),
    "curious": ("curiosity", None), "kind": ("gratitude", None), "affectionate": ("embarrassment", "medium"),
    "honest": ("approval", None), "apology": ("relief", None), "promise_stay": ("relief", "high"),
    "promise_stay_doubted": ("disapproval", "low"), "promise_after_betrayal": ("disapproval", "low"),
    "ask_about_leaving": ("nervousness", None), "refuse_stay": ("disappointment", None),
    "rude": ("sadness", "low"), "threat": ("menace", None), "small_talk": ("joy", "low"),
    "neutral": ("neutral", None), "help_cook": ("joy", None), "share_tea": ("caring", "low"),
    "keep_company": ("love", "medium"), "portrait": ("nervousness", "low"), "portrait_trusted": ("grief", "medium"),
    "leave_after_escape": ("disapproval", "high"), "leave_fear": ("fear", "high"),
    "trust_witnessed": ("disapproval", "low"), "trust_suspected": ("disapproval", "low"),
    "portrait_again": ("disapproval", "low"), "comforted": ("relief", None), "habit_company": ("possessiveness", "low"),
    "notice_dodging": ("annoyance", "low"), "tea_ritual": ("gratitude", "low"),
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


def dark_allowed(state, key=None):
    """Horror faces only when the relationship or the moment has earned them."""
    rel, emo = state.get("rel", {}), E.ensure(state)
    return (key in HORROR_KEYS or rel.get("trust", 50) < 25 or rel.get("obsession", 0) >= 70
            or rel.get("suspicion", 0) >= 70 or emo["frustration"] >= 70 or emo["abandonment_fear"] >= 80)


def personalise(state, label, face):
    """Mira's personality bends a generic face."""
    rel, emo = state.get("rel", {}), E.ensure(state)
    obsessed = rel.get("obsession", 0) >= 70
    if obsessed and label in ("love", "desire", "caring", "admiration", "fear", "nervousness"):
        return "possessive"  # high Obsession: clinging, not anger
    if label in ("fear", "nervousness") and emo["possessiveness"] >= 45:
        return "possessive"  # her fear of abandonment shows as holding on, once she feels she owns you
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
