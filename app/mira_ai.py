"""Mira's voice: builds the per-turn prompt, calls the model, validates the output.

The model returns JSON with a reply, an expression, an intent label and
optional facts to remember. Python validates every field; anything invalid
falls back to code-side defaults so the game always keeps going.
"""
import hashlib

from . import checks, llm, persona
from . import dialogue_rules as D
from . import knowledge as K
from . import mansion as M
from . import relationship as R
from .sprites import EXPRESSIONS, resolve

POSITIVE = {"kind", "affectionate", "honest", "apology", "promise_stay"}
NEGATIVE = {"ask_about_leaving", "refuse_stay", "rude", "threat"}

JSON_RULES = (
    "\n\nRespond ONLY with JSON: {\"reply\": \"Mira's spoken words\", \"expression\": one of "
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
    "portrait_trusted": ["He was my last guest. He tried to leave on the seventh night. I don't want to talk about what happened next. Please don't make me."],
}

DEFAULT_EXPRESSION = {
    "ultimatum": "obsessive_smile", "judgment_pass": "loving_gaze", "caught_searching": "narrowed_eyes",
    "caught_escaping": "angry_glare", "forbidden_blocked": "cold_expression", "forbidden_entered": "angry_glare",
    "tampering": "suspicious_stare", "lie_detected": "cold_expression", "suspect_probe": "narrowed_eyes",
    "curious": "curious", "kind": "smiling", "affectionate": "blushing", "honest": "shy_smile", "apology": "pouting",
    "promise_stay": "loving_gaze", "ask_about_leaving": "forced_smile", "refuse_stay": "jealous", "rude": "sad",
    "threat": "glowing_eyes", "small_talk": "happy", "neutral": "neutral", "help_cook": "happy",
    "share_tea": "shy_smile", "keep_company": "loving_gaze", "portrait": "forced_smile", "portrait_trusted": "sad",
}


def _pick(lines, state):
    h = int(hashlib.md5(f"{state['seed']}-{state['clock']['total_ticks']}-{len(state['history'])}".encode()).hexdigest(), 16)
    return lines[h % len(lines)]


def fallback_line(state, key):
    return _pick(FALLBACK.get(key) or FALLBACK["neutral"], state)


def _reconcile_intent(model_intent, heuristic):
    if model_intent not in R.INTENT_EVENTS:
        return heuristic
    if (model_intent in POSITIVE and heuristic in NEGATIVE) or (model_intent in NEGATIVE and heuristic in POSITIVE):
        return "neutral"  # model and keywords disagree on direction: don't let either swing stats
    return model_intent


def speak(state, player_text, key, context=None, memories=()):
    """Generate one Mira line.

    key: fallback/expression key (intent or event name).
    Returns {"text", "expression", "intent", "remember", "source", "flags"}.
    """
    act = M.activity(state)
    told = [m["content"] for m in memories]
    system = persona.build_system_prompt(state, K.prompt_block(state, told), act["label"])
    scene = f"[The player is in the {M.ROOMS[state['room']]['name']}. {context or ''}]".replace(" ]", "]")
    if player_text:
        user = f"{scene}\nPlayer: {player_text[:400]}"
    else:
        user = f"{scene}\nReact to what just happened, in one or two sentences."
    history = state["history"][-D.SHORT_TERM * 2:]
    raw = llm.call_model(system + JSON_RULES, history + [{"role": "user", "content": user}])
    data = llm.parse_json(raw) or {}
    # Leak check against her rules only: retelling what she saw or a confided secret is fine, reciting rules is not.
    rules_only = persona.build_system_prompt(state, "", act["label"], include_secrets=False)
    text, flags = checks.sanitize(str(data.get("reply", "")), rules_only, persona.hidden_secret_words(state["rel"]))
    source = "ai"
    if text is None:
        if raw is not None:
            flags = flags + ["fallback"]
        text, source = fallback_line(state, key), "fallback"
    expression = data.get("expression") if data.get("expression") in EXPRESSIONS else DEFAULT_EXPRESSION.get(key, "neutral")
    remember = []
    candidates = data.get("remember") if isinstance(data.get("remember"), list) else []
    for item in (candidates[:2] if source == "ai" else []):
        item = D.clean(item)[:140]
        if item and not D.is_small_talk(item) and not any(s in item.lower() for s in D.SENSITIVE):
            remember.append(item)
    return {"text": text, "expression": expression, "intent": data.get("intent"), "remember": remember,
            "source": source, "flags": flags}


def line_payload(state, said, scene=None):
    mood, portrait = resolve(said["expression"])
    from .sprites import SCENES
    return {"speaker": "Mira", "text": said["text"], "expression": said["expression"], "mood": mood,
            "portrait": SCENES.get(scene) or portrait, "source": said["source"]}


def classify(state, said, player_text):
    return _reconcile_intent(said.get("intent"), D.classify_intent(player_text))
