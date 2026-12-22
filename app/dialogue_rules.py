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
    for f in personal_facts(text):  # Phase 4.2.1: job, family, origin, and their negations
        facts.append((f["category"], f["fact"], 3, False))
    return facts


# --------------------------------------------------------------------------- Phase 4.2.1: personal facts
# What the player says about themselves, by slot. Conservative on purpose: "I'm a nurse" is a job, "I'm a mess" is
# not, so "I'm a ..." only counts for a known occupation. Each fact keeps the player's own words as context.
OCCUPATIONS = (
    "nurse", "doctor", "surgeon", "paramedic", "midwife", "pharmacist", "dentist", "vet", "veterinarian", "teacher",
    "professor", "lecturer", "tutor", "student", "engineer", "programmer", "developer", "mechanic", "electrician",
    "plumber", "carpenter", "builder", "farmer", "fisherman", "baker", "chef", "cook", "waiter", "waitress",
    "barista", "bartender", "cashier", "clerk", "accountant", "banker", "lawyer", "judge", "police officer",
    "policeman", "policewoman", "detective", "soldier", "sailor", "pilot", "driver", "trucker", "writer", "author",
    "journalist", "artist", "painter", "musician", "singer", "actor", "actress", "photographer", "designer",
    "architect", "scientist", "researcher", "librarian", "priest", "monk", "nun", "miner", "hunter", "blacksmith",
    "tailor", "gardener", "shopkeeper", "salesman", "saleswoman", "merchant", "secretary", "receptionist",
    "firefighter", "guard", "security guard", "janitor", "cleaner", "maid", "butler", "nanny", "caretaker",
    "carer", "social worker", "therapist", "psychologist", "pharmacist", "translator", "streamer", "game designer",
)
_OCC = "|".join(sorted((re.escape(o) for o in OCCUPATIONS), key=len, reverse=True))
RELATIONS = ("sister", "brother", "mother", "father", "mum", "mom", "dad", "son", "daughter", "wife", "husband",
             "girlfriend", "boyfriend", "partner", "fiance", "fiancee", "grandmother", "grandfather", "grandma",
             "grandpa", "aunt", "uncle", "cousin", "niece", "nephew", "child", "children", "kid", "kids", "twin",
             "friend", "best friend", "dog", "cat")
_REL = "|".join(sorted((re.escape(r) for r in RELATIONS), key=len, reverse=True))
_COUNT = r"(?:a|an|one|two|three|four|five|twin|little|big|older|younger|baby|\d+)"
_PLACE = r"([A-Z][A-Za-z'-]+(?:[ -][A-Z][A-Za-z'-]+){0,2}|a (?:[a-z]+ ){0,2}(?:town|village|city|farm))\b"
SIBLINGS = {"sister", "brother", "twin"}


def personal_facts(text):
    """[{slot, value, negated, category, fact, said}] the player stated about themselves (precision over recall)."""
    text = clean(text).replace("\u2019", "'")
    low = text.lower()
    if is_small_talk(text) or any(s in low for s in SENSITIVE):
        return []
    out = []

    def add(slot, value, negated, category, fact):
        if not any(f["slot"] == slot and f["value"] == value and f["negated"] == negated for f in out):
            out.append({"slot": slot, "value": value, "negated": negated, "category": category, "fact": fact,
                        "said": text[:160]})

    # Work: now, before, never.
    for m in re.finditer(r"\b(?:i'm|i am) (?:a|an) (?:(?:retired|trainee|junior|senior|head|student) )?(" + _OCC + r")\b", low):
        add("work", m.group(1), False, "occupation", f"The player is a {m.group(1)}.")
    for m in re.finditer(r"\bi (?:work|am working|'m working) as (?:a|an) ([a-z]+(?: [a-z]+)?)\b", low):
        job = m.group(1)
        if not re.match(r"(bit|lot|kind|sort)\b", job):
            add("work", job, False, "occupation", f"The player works as a {job}.")
    for m in re.finditer(r"\bi (?:used to (?:be|work as)|was once|worked as) (?:a|an) ([a-z]+(?: [a-z]+)?)\b", low):
        job = m.group(1)
        if re.fullmatch(_OCC, job) or re.match(r"(" + _OCC + r")\b", job) or "worked as" in m.group(0) or "work as" in m.group(0):
            job = re.match(r"(" + _OCC + r")\b", job).group(1) if re.match(r"(" + _OCC + r")\b", job) else job
            add("work_past", job, False, "employment_history", f"The player used to be a {job}.")
    if re.search(r"\bi(?:'ve| have)? never (?:had|held) (?:a|any) (?:real |proper |paid )?(?:job|work)\b|"
                 r"\bi(?:'ve| have)? never worked\b|\bi (?:don't|do not) (?:have|work) (?:a|any)? ?job\b|"
                 r"\bi(?:'m| am) unemployed\b|\bi (?:don't|do not) work\b", low):
        add("work", "none", True, "occupation", "The player has never had a job.")

    # Family: who they have, or that they have none.
    for m in re.finditer(r"\bi(?:'ve| have)?(?: got)? " + _COUNT + r" (?:(?:little|big|older|younger|twin|baby|step) )?(" + _REL + r")s?\b", low):
        rel = m.group(1)
        if not re.search(r"\bi(?:'ve| have)? got " + _COUNT + r" ", m.group(0)) and not m.group(0).startswith(("i have", "i've", "i've got", "i have got")):
            continue
        add("family:" + rel, rel, False, "family", f"The player has a {rel}.")
    for m in re.finditer(r"\bmy (?:(?:little|big|older|younger|twin|baby|late|step) )?(" + _REL + r")\b(?= (?:is|was|lives|lived|used|works|worked|and|who|would|always|never|has|had|called|named|'s))", low):
        add("family:" + m.group(1), m.group(1), False, "family", f"The player has a {m.group(1)}.")
    if re.search(r"\bi(?:'m| am) an only child\b|\bi (?:don't|do not) have (?:any )?(?:siblings|brothers or sisters)\b|"
                 r"\bi have no (?:siblings|brothers or sisters)\b", low):
        add("siblings", "none", True, "family", "The player has no brothers or sisters.")
    if re.search(r"\bi (?:don't|do not) have (?:a|any) family\b|\bi have no family\b", low):
        add("family", "none", True, "family", "The player says they have no family.")

    # Origin: where they are from (a named place, or "a small town").
    for m in re.finditer(r"\b(?:i'm|i am|i come) from " + _PLACE, text, re.I):
        place = m.group(1).strip()
        if place.lower() in ("here", "there", "home", "nowhere", "the woods") or re.match(r"(?i)(the|a)$", place):
            continue
        if place[0].islower() and not place.lower().startswith("a "):
            continue
        add("origin", place.lower(), False, "origin", f"The player is from {place}.")
        out[-1].setdefault("display", place)
    for m in re.finditer(r"\bi grew up in " + _PLACE, text, re.I):
        place = m.group(1).strip()
        if place[0].isupper() or place.lower().startswith("a "):
            add("origin", place.lower(), False, "origin", f"The player grew up in {place}.")
            out[-1].setdefault("display", place)
    for m in re.finditer(r"\b(?i:i'm|i am) not from ([A-Z][A-Za-z'-]+)", text):
        add("origin", m.group(1).lower(), True, "origin", f"The player says they are not from {m.group(1)}.")
        out[-1].setdefault("display", m.group(1))
    return out


def facts_conflict(new, old):
    """Whether two personal facts can't both be true. Same slot only; different relatives never conflict."""
    if new["slot"] == old["slot"] == "origin":
        if new["negated"] != old["negated"]:
            return new["value"] == old["value"]  # "from Lyon" vs "not from Lyon"
        return not new["negated"] and new["value"] != old["value"] and \
            not (new["value"].startswith("a ") or old["value"].startswith("a "))  # "a small town" may be Lyon
    work = {"work", "work_past"}
    if new["slot"] in work and old["slot"] in work:
        # A job now or before vs never having worked. Two different jobs are not a contradiction (people have two).
        return new["negated"] != old["negated"]
    if {new["slot"], old["slot"]} & {"siblings"}:
        other = old if new["slot"] == "siblings" else new
        return other["slot"].startswith("family:") and other["value"] in SIBLINGS and not other["negated"]
    if {new["slot"], old["slot"]} & {"family"}:
        other = old if new["slot"] == "family" else new
        return other["slot"].startswith("family:") and other["value"] not in ("friend", "best friend", "dog", "cat")
    return False


def conflicts(new_facts, known):
    """[(new, old)] pairs that contradict, newest known fact first."""
    return [(n, o) for n in new_facts for o in reversed(known) if facts_conflict(n, o)]


# --------------------------------------------------------------------------- Phase 4.2.1: grounded memories
# A memory the model proposes is kept only when the player's own message says it. Deterministic: content words of the
# proposed fact must all be found in the message (after light stemming and a few synonyms), the negation must agree,
# and a fact about the player can't be built from a sentence about someone else. Precision over recall: a genuine
# fact the check can't confirm is lost (it is usually also caught by extract_facts); an invented one is never stored.
_STOP = set("""a an the to of in on at for with and or but that this these those who whom which what it its is am are
was were be been being has have had having do does did will would shall should can could may might must just very
really quite so too also then than there here as by from about into over after before up down out off again
player players mira said says say saying told tell tells they them their theirs themselves she he her him his hers i
me my mine myself you your yours yourself we us our ours 's s once now still currently always often sometimes lot
much many some any such own same other i'm i've i'd i'll you're you've you'd you'll they're they've they'd
they'll we're we've he's she's it's that's there's""".split())
_NEGATION = re.compile(r"\b(never|not|no|none|nobody|nothing|cannot|can't|don't|doesn't|didn't|won't|isn't|"
                       r"aren't|wasn't|weren't|haven't|hasn't|hadn't|n't)\b|n't\b")
_SYNONYMS = {
    "job": "work", "profession": "work", "occupation": "work", "career": "work", "employ": "work",
    "employment": "work", "employed": "work", "working": "work", "worked": "work", "works": "work",
    "swear": "promise", "swore": "promise", "vow": "promise", "vowed": "promise", "promised": "promise",
    "love": "like", "loves": "like", "enjoy": "like", "enjoys": "like", "adore": "like", "adores": "like",
    "fond": "like", "likes": "like", "liked": "like",
    "hate": "dislike", "hates": "dislike", "dislikes": "dislike", "detest": "dislike",
    "scared": "afraid", "frightened": "afraid", "fear": "afraid", "fears": "afraid", "terrified": "afraid",
    "mum": "mother", "mom": "mother", "mama": "mother", "dad": "father", "papa": "father",
    "remain": "stay", "stays": "stay", "staying": "stay", "leave": "leave", "leaving": "leave",
    "hometown": "home", "born": "from", "grew": "from", "come": "from", "comes": "from",
}
_THIRD_PERSON = re.compile(r"^\s*(?:(?:my|our|his|her|their) (?:[a-z]+ )?(" + _REL + r"|neighbou?r|boss|colleague|"
                           r"teacher|doctor)|he|she|they|someone|somebody|a (?:girl|boy|man|woman))\b")


def _stem(word):
    w = word.lower().strip("'")
    w = _SYNONYMS.get(w, w)
    for suf, rep in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if suf == "s" and w.endswith("ss"):
            break  # "miss", "dress": not a plural
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: len(w) - len(suf)] + rep
            break
    return _SYNONYMS.get(w, w)


def _content(text):
    low = (text or "").lower().replace("\u2019", "'").replace("for a living", "work")  # "living room" is not work
    words = re.findall(r"[a-z][a-z'-]*", low)
    return {_stem(w) for w in words if w not in _STOP and _stem(w) not in _STOP and len(w) > 1}


_FIRST_PERSON = re.compile(r"\b(i|i'm|i've|i'd|i'll|me|my|mine|myself)\b")


def _clauses(text):
    """Statement clauses only: a question ("Is a nurse here?") states nothing about the player."""
    out = []
    for sentence in re.split(r"(?<=[.!?;])\s+", (text or "").lower().replace("\u2019", "'")):
        if sentence.rstrip().endswith("?"):
            continue
        out += [c for c in re.split(r"[.!;]+|,\s*(?:and|but)\s+|\s+(?:and|but)\s+(?=i\b|i'm\b|my\b|he\b|she\b)",
                                    sentence) if c.strip()]
    return out


def _proposed_core(fact):
    """The proposed fact without its framing: "The player said: I'm a nurse." -> "I'm a nurse"."""
    f = clean(fact)
    f = re.sub(r"^(?:the )?player (?:said|told mira|mentioned|says)(?: that)?[:,]?\s*", "", f, flags=re.I)
    f = re.sub(r"^(?:the )?player(?:'s)?\b", "", f, flags=re.I)
    return f.strip(" .")


def same_fact(a, b):
    """Whether two fact sentences say the same thing (used to skip a model copy of an extracted fact)."""
    ca, cb = _content(_proposed_core(a)), _content(_proposed_core(b))
    return bool(ca) and ca == cb


def ground(fact, player_text):
    """{"accepted": bool, "reason": str, "fact": cleaned} for one fact the model asked to remember."""
    fact = clean(fact)[:140]
    out = {"fact": fact, "accepted": False, "reason": ""}
    said = clean(player_text)
    if not fact or is_small_talk(fact):
        out["reason"] = "small talk or empty"
        return out
    if any(s in fact.lower() for s in SENSITIVE) or any(s in said.lower() for s in SENSITIVE):
        out["reason"] = "sensitive information"
        return out
    if not said or is_small_talk(said):
        out["reason"] = "the player said nothing that could support it"
        return out
    core = _proposed_core(fact)
    need, have = _content(core), _content(said)
    if not need:
        out["reason"] = "no content to check"
        return out
    missing = need - have
    if missing:
        out["reason"] = "not in what the player said: " + ", ".join(sorted(missing))
        return out
    clauses = [c for c in _clauses(said) if _content(c) & need]
    if need - set().union(*(_content(c) for c in clauses)) if clauses else True:
        out["reason"] = "the player only asked about it, they did not state it"
        return out
    about_other = bool(re.search(r"\b(he|she|they|someone)\b|\b(" + _REL + r")\b", core.lower()))
    if not about_other and not any(_FIRST_PERSON.search(c) for c in clauses):
        out["reason"] = "the player did not say this about themselves"
        return out
    # Relatives named in the fact must be named by the player, and the other way round for the subject.
    fact_rel = set(re.findall(r"\b(" + _REL + r")\b", core.lower()))
    for c in clauses:
        m = _THIRD_PERSON.match(c)
        if m and not (m.group(1) and m.group(1) in fact_rel) and not re.search(r"\b(he|she|they|someone)\b", core.lower()):
            out["reason"] = "the player said this about someone else"
            return out
    if bool(_NEGATION.search(core.lower())) != any(_NEGATION.search(c) for c in clauses):
        out["reason"] = "the negation differs from what the player said"
        return out
    out.update(accepted=True, reason="supported by the player's words")
    return out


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
