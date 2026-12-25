"""Mira's voice: builds the per-turn prompt, calls the model, validates the output.

The model returns JSON with a reply, an expression, an intent label and
optional facts to remember. Python validates every field; anything invalid
falls back to code-side defaults so the game always keeps going.
"""
import hashlib

from . import voice_presets as VP
from . import conversation as CV
from . import checks, daily_life, initiative, llm, persona
from . import dialogue_rules as D
from . import emotion as E
from . import events as EV
from . import knowledge as K
from . import mansion as M
from . import recall
from . import relationship as R
from . import emotion_map as EM
from . import mira_output as MO
from . import sprites as SP
from .sprites import EXPRESSIONS

# Models with structured output get this schema (app/llm.py decides per model); others get JSON_RULES only.
llm.register_schema(MO.SCHEMA_NAME, MO.schema())

POSITIVE = {"kind", "affectionate", "honest", "apology", "promise_stay"}
NEGATIVE = {"ask_about_leaving", "refuse_stay", "rude", "threat"}

JSON_RULES = (
    "\n\nRespond ONLY with JSON: {\"reply\": \"Mira's spoken words\", \"emotion\": the feeling behind your "
    "words, one of " + ", ".join(EM.GOEMOTIONS) + ", \"expression\": your face, one of "
    + ", ".join(EXPRESSIONS) + ", \"intent\": your reading of the player's last line, one of "
    + ", ".join(R.INTENT_EVENTS)
    + ", \"remember\": [0-2 short facts the player explicitly stated about themselves, a promise, or something they "
    "asked you to remember; never greetings, jokes or guesses]}. You decide only your words and face. "
    "The house decides everything that happens."
)

# Code-side fallback lines (used in mock mode or when the model fails a check).
FALLBACK = {
    "ultimatum": ["Seven days, darling. That's all I'm asking. Seven days to love me the way I love you... and if you can't, well. Let's not spoil dinner.",
                  "Here's a little game. Seven days. Make me believe you'll stay. Fail, and you stay anyway. Forever."],
    "judgment_pass": ["The clocks have stopped, darling. You did it. You really do love me... So tell me. Will you stay?"],
    "caught_searching": ["Looking for something, darling? You could just ask me. I know where everything is in this house.",
                         "Mm? Rummaging through my things? How naughty. I'll pretend I didn't see that. This time."],
    "caught_escaping": ["Leaving? Without saying goodbye? ...I thought we were happy. I'll be watching you now. Every. Single. Moment.",
                        "Shh. The gate is cold this time of night. Come back inside before I stop being gentle."],
    "forbidden_blocked": ["Not that door, darling. Some rooms in this house aren't for guests. Not yet.",
                          "Ah ah. That room is mine. Be a dear and stay where I can see you."],
    "forbidden_entered": ["What are you doing in here? ...Out. Now. Before I forget how much I like you."],
    "garden_secret": ["Mm. Come away from there, darling. The roses are much prettier, don't you think?",
                      "Those flowers don't like being looked at. Neither do I, when I'm thinking. Come sit with me."],
    "tampering": ["Someone's been in my drawers. It wasn't you... was it, darling?"],
    "lie_detected": ["Don't lie to me. I saw you with my own eyes. Lies make me so very sad... and sad makes me dangerous.",
                     "Darling. I was standing right there. Try again, and this time tell me the truth."],
    "suspect_probe": ["Mm. If you say so. Funny, though... things in this house don't usually move by themselves."],
    "curious": ["You ask so many questions. I like that you're curious about me. Ask another.",
                "This is my home. Our home, now. I found you in the woods, cold and half-gone. I kept you."],
    "kind": ["Ah... you're welcome, darling. Taking care of you is my favourite thing.",
             "You're sweet when you want to be. Keep it up and I might start believing you."],
    "affectionate": ["W-what? Say that again. Slowly. I want to remember it forever.",
                     "Hehe... careful, darling. I'll fall even harder, and then you'll never get rid of me."],
    "honest": ["Thank you for being honest with me. That means more than flowers."],
    "apology": ["Apology accepted... for now. Don't make me worry again, hm?"],
    "promise_stay": ["You'll stay? Really? ...Don't say it unless you mean it. I'll hold you to it, darling. Forever.",
                     "Then it's settled. You and me, in this house, until the stars burn out."],
    "ask_about_leaving": ["Leave? Why would you want to leave? Everything you need is right here. I'm right here.",
                          "After seven days? Oh, darling. That depends entirely on you."],
    "refuse_stay": ["...You never agreed. Hm. Then I suppose I'll have to make you want to.",
                    "Careful. My patience is sweet, but it isn't endless."],
    "rude": ["That was cruel. I'll forgive you, because I'm generous. Don't test how generous.",
             "Say that again and see what happens."],
    "threat": ["Threats? In my house? How adorable. Try it, darling. I dare you."],
    "small_talk": ["Mm-hm. Talk to me more. I like your voice.", "Hello to you too, darling."],
    "neutral": ["Is that so? Tell me more, darling. I want to know everything about you.",
                "Hmm. You say the strangest things. I like it."],
    "help_cook": ["You want to help? Here, stir this. No, gently... like this. See? We make a good pair."],
    "share_tea": ["Chamomile and something special. Drink up, darling. It's good for sleeping."],
    "keep_company": ["Stay right there. Your shoulder is warmer than any pillow."],
    "portrait": ["That man? Just an old guest. He didn't like it here. Don't worry, darling. You won't end up like him."],
    # --- continuity lines: used offline so memory and mood still show without the model ---
    "caught_escaping_promise": ["You promised me. You looked at me and promised you'd stay... and then I found you at the gate. Do you know what that does to me?"],
    "promise_after_betrayal": ["You promised me once already, darling. On day {day} I found you at the gate. Say it again... and this time, mean it.",
                               "Promises are sweet. Yours tasted sweet the last time too, right up until the gate."],
    "leave_after_escape": ["Leave? Again? I still remember the cold of that gate on day {day}. Don't make me remember it twice."],
    "leave_fear": ["Why do you keep talking about leaving? Am I... not enough? Tell me what I did wrong."],
    "trust_witnessed": ["Why don't I trust you? Day {day}, darling. I saw it with my own eyes. Trust grows back slowly. Be patient with me."],
    "trust_suspected": ["I didn't see anything, if that's what you're asking. But things in my house moved, and you were the only one awake."],
    "portrait_again": ["The portrait again? You keep coming back to him. Why does he interest you so much?"],
    "comforted": ["...Thank you. I needed that more than I'll ever admit. Stay a little longer?"],
    "habit_company": ["You always find your way back to me. I've noticed, you know. I notice everything about you."],
    "notice_dodging": ["You do that a lot. Slip away from my questions. I'm patient, darling. I'll ask again."],
    # --- mood lines (offline): her strongest feeling colours idle talk ---
    "mood_abandonment_fear": ["Talk to me. Keep talking. When you go quiet I start imagining you gone."],
    "mood_frustration": ["Mm. Fine. Say what you came to say, darling."],
    "mood_possessiveness": ["Come closer. You're mine to look at, aren't you?"],
    "mood_loneliness": ["Stay a little. It's so quiet here when you're elsewhere."],
    "mood_jealousy": ["What were you thinking about just now? Not about leaving, I hope."],
    "mood_happiness": ["Hehe. I'm in such a good mood today. Tell me something silly."],
    "mood_calm": ["It's peaceful, isn't it? I like the house best when you're in it."],
    "mood_curiosity": ["What are you thinking? You get a little crease, right here, when you think."],
    "tea_ritual": ["Our usual cup. I've started setting out two without thinking... don't laugh at me."],
    "portrait_trusted": ["He was my last guest. He tried to leave on the seventh night. I don't want to talk about what happened next. Please don't make me."],
}

# Her face for a line comes from its emotional label (app/emotion_map.py, GoEmotions + Plutchik),
# read against her hidden feelings. Keys not listed there use their own face below.
MOOD_KEYS = {"neutral", "small_talk", "curious"}
OWN_FACE = {}
# Opening lines (initiative.py) and confided stories (daily_life.py) live with their rules.
for _topic, (_lines, _face, _) in initiative.TOPICS.items():
    FALLBACK[f"init_{_topic}"] = _lines
    OWN_FACE[f"init_{_topic}"] = SP.normalize(_face) or "neutral"
for _cid, _c in daily_life.CONFIDES.items():
    FALLBACK[_cid] = [_c["line"]]
    OWN_FACE[_cid] = "longing"


def default_face(state, key):
    """(emotional label, expression id) for a scripted line key."""
    if key in OWN_FACE and key not in EM.EVENT_EMOTION:
        face = EM.gate(state, OWN_FACE[key], key)
        return ("desire" if face == "longing" else None), face
    if key in MOOD_KEYS:
        mood = E.dominant(state)
        if mood:  # idle talk carries her lasting feeling, so moods don't reset line by line
            label = EM.FEELING_LABEL[mood]
            return label, EM.face_for(state, label, key=key)
    return EM.face_for_key(state, key)


def choose_face(state, line_key, model_expression=None, model_emotion=None):
    """Validate the model's suggestion against the sprite manifest; Python has the last word.

    A known expression (new or legacy id) is used, a known GoEmotions label is mapped to a face,
    anything else falls back to the scripted default. Horror faces are always gated.
    """
    label, face = default_face(state, line_key)
    suggested = SP.normalize(model_expression) if isinstance(model_expression, str) else None
    if model_emotion in EM.GOEMOTIONS:
        label = model_emotion
        if not suggested:
            suggested = EM.face_for(state, model_emotion, key=line_key)
    if suggested:
        face = EM.gate(state, suggested, line_key)
    return label, face


SIGHT_EVENTS = {"caught_searching", "forbidden_room", "escape_caught", "lie_caught", "promise_broken"}


def _pick(lines, state):
    h = int(hashlib.md5(f"{state['seed']}-{state['clock']['total_ticks']}-{len(state['history'])}".encode()).hexdigest(), 16)
    return lines[h % len(lines)]


def _latest(state, *types):
    return next((e for e in reversed(state.get("events", [])) if e["type"] in types), None)


def _pick_fresh(lines, state):
    """A scripted line she hasn't said recently, when there is one."""
    fresh = [l for l in lines if not CV.is_repeat(state, l)] or lines
    # Phase 4.2.2: not a line that asks again what they have already answered, when another will do.
    fresh = [l for l in fresh if not CV.reasks(state, l)] or fresh
    return _pick(fresh, state)


def fallback_line(state, key, fill=None):
    line = _pick_fresh(FALLBACK.get(key) or FALLBACK["neutral"], state)
    for k, v in (fill or {}).items():
        line = line.replace("{" + k + "}", str(v))
    if "{day}" in line:
        e = _latest(state, "escape_caught", "promise_broken", "caught_searching", "forbidden_room", "lie_caught")
        line = line.replace("{day}", str(e["day"] if e else state["clock"]["day"]))
    return line


def continuity_key(state, key, player_text=None):
    """Pick a scripted line that remembers the past. Pure Python, from recorded events and mood."""
    topics = recall.topics_for(player_text)
    today = state["clock"]["day"]
    broken = _latest(state, "promise_broken")
    if key == "caught_escaping" and broken and broken["day"] == today:
        return "caught_escaping_promise"
    if key in ("promise_stay", "promise_stay_doubted") and EV.broken_promises(state):
        return "promise_after_betrayal"
    if key == "ask_about_leaving":
        if _latest(state, "escape_caught"):
            return "leave_after_escape"
        if E.ensure(state)["abandonment_fear"] >= 60:
            return "leave_fear"
    if key in ("kind", "apology", "affectionate") and E.upset(state):
        return "comforted"
    if "trust" in topics and key in ("curious", "neutral", "honest"):
        if _latest(state, *SIGHT_EVENTS):
            return "trust_witnessed"
        if _latest(state, "tampering_suspected"):
            return "trust_suspected"
    if ("portrait" in topics or "guest" in topics) and EV.count(state, "portrait_interest") >= 1 and key in ("curious", "neutral"):
        return "portrait_again"
    if key == "share_tea" and sum(e.get("count", 1) for e in state.get("events", [])
                                  if e["type"] == "shared_activity" and e.get("target") == "tea") >= 3:
        return "tea_ritual"
    if key in ("small_talk", "neutral"):
        if EV.count(state, "avoided_question") >= 2:
            return "notice_dodging"
        if EV.count(state, "shared_activity") >= 3:
            return "habit_company"
        mood = E.dominant(state)
        if mood:
            return f"mood_{mood}"
    return key


def _reconcile_intent(model_intent, heuristic):
    if model_intent not in R.INTENT_EVENTS:
        return heuristic
    if (model_intent in POSITIVE and heuristic in NEGATIVE) or (model_intent in NEGATIVE and heuristic in POSITIVE):
        return "neutral"  # model and keywords disagree on direction: don't let either swing stats
    return model_intent


def speak(state, player_text, key, context=None, memories=(), fill=None):
    """Generate one Mira line.

    key: fallback/expression key (intent or event name).
    Returns {"text", "expression", "intent", "remember", "source", "flags"}.
    """
    act = M.activity(state)
    heuristic = D.classify_intent(player_text) if player_text else None
    # What the message means in this conversation: follow-ups inherit the subject of her last line.
    reading = CV.read(state, player_text) if player_text else None
    if reading and reading["topic"]:
        heuristic_topics = reading["topics"] | {reading["topic"]}
    else:
        heuristic_topics = None
    topics = recall.topics_for(player_text, heuristic) | (heuristic_topics or set())
    facts = recall.relevant_facts(list(memories), topics)
    told = [m["content"] for m in facts]
    # A follow-up ("What happened?") has no topic words of its own: recall with the inherited subject.
    mind = recall.mind_block(state, " ".join([player_text or ""] + sorted(topics)), heuristic or key)
    if reading:
        mind += "\n" + CV.block(state, reading)
    system = persona.build_system_prompt(state, K.prompt_block(state, told), act["label"], mind_block=mind)
    scene = f"[The player is in the {M.ROOMS[state['room']]['name']}. {context or ''}]".replace(" ]", "]")
    if player_text:
        user = f"{scene}\nPlayer: {player_text[:400]}"
    else:
        user = f"{scene}\nReact to what just happened, in one or two sentences."
    history = state["history"][-D.SHORT_TERM * 2:]
    raw = llm.call_model(system + JSON_RULES, history + [{"role": "user", "content": user}])
    # Each field is read and validated on its own (app/mira_output.py): a malformed memory list or an unknown face
    # no longer throws away good words, and nothing the model sends becomes game state.
    data, parse, ignored = MO.read(raw)
    # Leak check against her rules only: retelling what she saw or a confided secret is fine, reciting rules is not.
    # Memories and mood are left out too, so retelling a memory is not mistaken for a leak.
    rules_only = persona.build_system_prompt(state, "", act["label"], include_secrets=False)
    for sample in persona.PERSONA["lines"]:  # echoing one of her own sample lines is in character, not a leak
        rules_only = rules_only.replace(sample, "")
    can_claim_sight = _latest(state, *SIGHT_EVENTS) is not None
    shift = E.secret_trust_shift(state)
    # Secrets are judged by what a reply discloses at this relationship level, not by shared phrases (Phase 4.1.1).
    secret_check = lambda reply: persona.secret_leaks(reply, state["rel"], shift)  # noqa: E731
    text, flags = checks.sanitize(data["reply"], rules_only, (), can_claim_sight, player_text or "", secret_check)
    if text is not None and (parse != "json" or ignored):
        # Recovered from irregular output, or sent extra fields: the rest of what it wrote must be clean too.
        extra = checks.auto_flags(MO.leftover(raw, data), rules_only, (), can_claim_sight, player_text or "",
                                  secret_check)
        if extra:
            text, flags = None, flags + [f"outside the reply: {f}" for f in extra]
    source = "ai"
    line_key = key
    if text is not None and CV.is_repeat(state, text):
        text, flags = None, flags + ["repeat"]  # word-for-word repetition of a recent line: use a fresh one
    elif text is not None and CV.contradicts(state, text):
        text, flags = None, flags + ["contradiction"]  # says something the story has already settled otherwise
    if text is None:
        if raw is not None:
            flags = flags + ["fallback"]
        line_key = key if key.startswith("init_") else continuity_key(state, key, player_text)
        convo_key = CV.fallback_key(state, reading, line_key, plain=raw is not None) if reading else None
        lines = CV.fallback_lines(state, convo_key, reading, player_text) if convo_key else None
        if lines:
            line_key = convo_key
            text, source = _pick_fresh(lines, state), "fallback"
        else:
            text, source = fallback_line(state, line_key, fill), "fallback"
    ai = source == "ai"
    emotion, expression = choose_face(state, line_key, data.get("expression") if ai else None,
                                      data.get("emotion") if ai else None)
    # One decision for face and voice: line emotion reconciled with her words, her mood and recent history.
    decision = EM.decide(state, line_key, emotion, expression, text, source)
    emotion, expression = decision["label"], decision["face"]
    # Diagnostics only (Phase 4.2.2): the model asked again something already answered. The reply is still used.
    if source == "ai" and CV.reasks(state, text):
        flags = flags + ["asked again"]
    CV.after_line(state, reading, text)
    remember, memory_check = [], []
    candidates = data.get("remember") if isinstance(data.get("remember"), list) else []
    for item in (candidates[:2] if source == "ai" else []):
        item = D.clean(item)[:140]
        if item and not D.is_small_talk(item) and not any(s in item.lower() for s in D.SENSITIVE):
            # Phase 4.2.1: kept only when the player's own message says it. The model proposes; Python decides.
            check = D.ground(item, player_text or "")
            memory_check.append(check)
            if check["accepted"]:
                remember.append(item)
    if any(not c["accepted"] for c in memory_check):
        flags = flags + ["memory not grounded"]  # diagnostics only: never shown to the player
    return {"text": text, "expression": expression, "emotion": emotion, "feeling": decision["feeling"],
            "masked": decision.get("masked", False),
            "delivery": decision["delivery"], "intent": data.get("intent"),
            "remember": remember, "source": source, "flags": flags, "line_key": line_key,
            "parse": parse, "ignored_fields": ignored, "memory_check": memory_check}


def line_payload(state, said, scene=None):
    """The line as stored and sent: a validated expression id, its emotion, and the story scene if any."""
    expression = SP.normalize(said["expression"]) or "neutral"
    img = SP.expression_image(expression)
    delivery = said.get("delivery") or EM.FACES.get(expression, EM.FACES["neutral"])[6]
    # The line's id names it for the voice endpoint; its voice settings are fixed now, so a replay sounds the same.
    seed = f"{state.get('run_id')}-{state.get('action', 0)}-{len(state.get('history', []))}-{said['text']}"
    line_id = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:16]
    voice = VP.settings_for(state, delivery, said.get("emotion"))
    return {"speaker": "Mira", "text": said["text"], "expression": expression, "emotion": said.get("emotion"),
            "feeling": said.get("feeling"), "masked": bool(said.get("masked")), "delivery": delivery,
            "line_id": line_id, "voice": voice,
            "mood": SP.mood_of(expression), "portrait": img["url"] if img else None,
            "scene": scene if scene in SP.SCENE_POSES else None, "source": said["source"]}


def classify(state, said, player_text):
    return _reconcile_intent(said.get("intent"), D.classify_intent(player_text))
