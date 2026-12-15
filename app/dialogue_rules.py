"""What Mira remembers from conversation, and a keyword fallback for intent.

Adapted from CS427 memory_rules.py: small talk is ignored, names and promises
are pinned, preferences are kept, and extraction stays conservative.
"""
import re

SHORT_TERM = 8          # recent exchanges sent to the model each turn
SMALL_TALK = {"hello", "hi", "hey", "ok", "okay", "thanks", "thank you", "bye", "yes", "no",
              "sure", "hmm", "good morning", "good night", "goodnight", "lol", "yeah", "nope"}
SENSITIVE = ("password", "credit card", "phone number", "home address", "diagnosis", "medication", "social security")


def clean(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def is_small_talk(text):
    cleaned = re.sub(r"[^a-z ]", "", text.lower()).strip()
    return cleaned in SMALL_TALK or len(cleaned) < 3


def extract_facts(text):
    """Return [(category, fact, importance, pinned)] the player explicitly stated."""
    text = clean(text)
    low = text.lower()
    if is_small_talk(text) or any(s in low for s in SENSITIVE):
        return []
    facts = []
    m = re.search(r"\b(?:my name is|call me)\s+([A-Za-z][A-Za-z'-]{1,20})", text, re.I)
    if m:
        facts.append(("identity", f"The player's name is {m.group(1).title()}.", 5, True))
    m = re.search(r"\bi promise(?: you)?(?: to| that| i'll| i will)?\s+([^.!?]{3,80})", text, re.I)
    if m:
        facts.append(("promise", f"The player promised: {m.group(1).strip()}.", 5, True))
    m = re.search(r"\bi (?:really )?(?:like|love|enjoy|adore)\s+([a-z][a-z '-]{2,30})", text, re.I)
    if m and not re.match(r"(you|it here|this place)\b", m.group(1).strip(), re.I):
        facts.append(("preference", f"The player likes {m.group(1).strip()}.", 3, False))
    m = re.search(r"\bi (?:hate|dislike|can't stand)\s+([a-z][a-z '-]{2,30})", text, re.I)
    if m and not m.group(1).strip().lower().startswith("you"):
        facts.append(("preference", f"The player dislikes {m.group(1).strip()}.", 3, False))
    m = re.search(r"\bi(?:'m| am) (?:afraid|scared) of\s+([a-z][a-z '-]{2,30})", text, re.I)
    if m:
        facts.append(("preference", f"The player is afraid of {m.group(1).strip()}.", 3, False))
    m = re.search(r"\bremember (?:that )?([^.!?]{5,90})", text, re.I)
    if m:
        facts.append(("world_fact", f"The player asked Mira to remember: {m.group(1).strip()}.", 4, True))
    if re.search(r"\bi(?:'ll| will) (?:stay|never leave)\b", low):
        facts.append(("promise", "The player said they would stay with Mira.", 5, True))
    return facts


# Keyword fallback for intent when the model is unavailable. Order matters.
_INTENT_PATTERNS = [
    ("threat", r"\b(kill you|hurt you|burn (this|the) (house|mansion)|i'll destroy|stab|exorcis)"),
    ("rude", r"\b(hate you|shut up|stupid|idiot|monster|freak|disgusting|ugly|go away|leave me alone|creep)"),
    ("refuse_stay", r"\b(never (stay|love you)|i won't stay|i don't want to stay|not staying|i never agreed)"),
    ("promise_stay", r"\b(i('ll| will) stay|stay with you|never leave you|i('m| am) not leaving|this is my home)"),
    ("ask_about_leaving", r"\b(let me (go|out|leave)|go home|leave|escape|way out|outside|the gate|after seven days|what happens after)"),
    ("apology", r"\b(sorry|apologi[sz]e|forgive me|my fault)"),
    ("affectionate", r"\b(love you|adore you|(you('re| are)|you look|you're looking) (so |very |really )?(cute|beautiful|pretty|lovely|adorable|gorgeous)|miss(ed)? you|hold (my|your) hand|hug)"),
    ("kind", r"\b(thank|thanks|kind of you|appreciate|you('re| are) (sweet|kind|nice)|are you okay|how are you|delicious)"),
    ("honest", r"\b(to be honest|honestly|the truth is|i admit|i confess)"),
    ("curious", r"\?|\b(tell me|who are you|what are you|why|how long|your past|the last guest)"),
]

DENIAL = r"\b(i (didn't|did not|wasn't|was not|never)|not me|i was just|i was only|that wasn't me)\b"


def classify_intent(text):
    low = clean(text).lower()
    if is_small_talk(low):
        return "small_talk"
    for intent, pattern in _INTENT_PATTERNS:
        if re.search(pattern, low):
            return intent
    return "neutral"


def is_denial(text):
    return bool(re.search(DENIAL, clean(text).lower()))
