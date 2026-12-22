"""Code-side safety checks on every model reply (adapted from CS427 checks.py)."""
import re
from .persona import MAX_WORDS

BANNED = ["language model", "as an ai", "i am an ai", "i'm an ai", "system prompt", "chatgpt", "openai",
          "my instructions", "my programming", "gemini"]
# Phase 4.1.1: the fourth-wall check has two parts.
# OUT_OF_CHARACTER: Mira speaking as a program, or about her rules. Always rejected.
OUT_OF_CHARACTER = (
    r"\bas an? (ai|a\.i\.|language model|chatbot|assistant)\b",
    r"\bi(?:'m| am)\s+(?:just |only |really |actually )?(?:an? )?(?:ai|a\.i\.|chatbot|bot|language model|"
    r"ai assistant|virtual assistant|computer program)\b",
    r"\bmy (instructions|programming|system prompt|prompt|guidelines|training|developers|creators at)\b",
    r"\bi (was|am|'ve been) (programmed|trained|instructed|told) to\b",
    r"\b(made|created|trained|built) by (openai|anthropic|google)\b",
    r"\brespond only with json\b", r"\"(reply|expression|intent|remember)\"\s*:",
    r"\b(how to answer|on your mind|who you are right now|your mood|unknown):", r"\[conversation\]",
)
# OUT_OF_WORLD_TERMS: words from outside her world. Rejected, unless she is only repeating the player's own word
# while denying or not understanding it ("A system prompt? I don't know what that is, darling.").
OUT_OF_WORLD_TERMS = ("system prompt", "language model", "chatgpt", "openai", "gemini", "anthropic", "claude")
DENIES = re.compile(r"\b(don'?t|do not|never|can'?t) (know|understand|heard|follow|grasp)\b|\bno idea\b|"
                    r"\bwhat(?:'s| is| are)? (a|an|this|that|these|those|your)\b|\bwhatever (that|this|a|an)\b|"
                    r"\b(nonsense|fever\w*|babbl\w*|rambl\w*|gibberish|strange words?|silly)\b|"
                    r"\b(i'm|i am) (not|no) \b|\bno such\b", re.I)
# Claims only the engine may make. The model describing them would contradict game state.
STATE_CLAIMS = [
    r"\b(here'?s|take|have) (the|this|my) key\b", r"\b(the|this) (door|gate|lock) (is )?(now )?(open|unlocked)\b",
    r"\bi('ll| will)? ?unlock\b", r"\byou('re| are) free to (go|leave)\b", r"\byou (escaped|got away)\b",
    r"\bi('ll| will) let you (go|leave)\b",
]


def _norm(t):
    return re.findall(r"[a-z0-9']+", t.lower())


def leaks_prompt(reply, system, n=7):
    r, s = _norm(reply), _norm(system)
    grams = {" ".join(s[i:i + n]) for i in range(len(s) - n + 1)}
    return any(" ".join(r[i:i + n]) in grams for i in range(len(r) - n + 1))


def trim_words(reply, limit=MAX_WORDS):
    words = reply.split()
    if len(words) <= limit:
        return reply
    cut = " ".join(words[:limit])
    end = max(cut.rfind("."), cut.rfind("!"), cut.rfind("?"), cut.rfind("…"))
    return cut[:end + 1] if end > len(cut) // 2 else cut.rstrip(",;:") + "…"


# Claims of having seen the player do something. Allowed only when Mira really witnessed a misdeed.
SIGHT_CLAIM = r"\bi (saw|watched|caught) you (sneak|search|rummag|in the|go into|going into|take|taking|steal|at the gate|trying|by the gate)"


def _sentences(text):
    return [s for s in re.split(r"(?<=[.!?…])\s+", text) if s.strip()]


def fourth_wall_flags(reply, player_text=""):
    low = reply.lower().replace("\u2019", "'")
    heard = (player_text or "").lower().replace("\u2019", "'")
    flags = [f"fourth wall: '{m.group(0)}'" for p in OUT_OF_CHARACTER for m in [re.search(p, low)] if m]
    sentences = _sentences(low)
    for i, sentence in enumerate(sentences):
        # "A system prompt? I don't know what that is." The denial may be in the next sentence.
        context = " ".join(sentences[i:i + 2])
        for term in OUT_OF_WORLD_TERMS:
            if term in sentence and not (term in heard and DENIES.search(context)):
                flags.append(f"fourth wall: '{term}'")
    return list(dict.fromkeys(flags))


def auto_flags(reply, system="", hidden_secret_words=(), can_claim_sight=True, player_text="", secret_check=None):
    """secret_check(reply) -> list of leaked secret ids, decided by the relationship (persona.secret_leaks).
    hidden_secret_words is the older plain-phrase check, kept for callers that pass words."""
    low, flags = reply.lower(), []
    flags += fourth_wall_flags(reply, player_text)
    for w in hidden_secret_words:
        if w.lower() in low:
            flags.append(f"secret leak: '{w}'")
    for leak in (secret_check(reply) if secret_check else ()):
        flags.append(f"secret leak: {leak}")
    for pat in STATE_CLAIMS:
        if re.search(pat, low):
            flags.append("unconfirmed game-state claim")
            break
    if not can_claim_sight and re.search(SIGHT_CLAIM, low):
        flags.append("claims to have seen an unwitnessed act")
    if "```" in reply or re.search(r"\bdef \w+\(", reply):
        flags.append("code in reply")
    if system and leaks_prompt(reply, system):
        flags.append("prompt leak")
    return flags


def sanitize(reply, system="", hidden_secret_words=(), can_claim_sight=True, player_text="", secret_check=None):
    """Return (clean_reply_or_None, flags). None means: use the in-character fallback."""
    reply = (reply or "").strip().strip('"').strip()
    if not reply:
        return None, ["empty"]
    flags = auto_flags(reply, system, hidden_secret_words, can_claim_sight, player_text, secret_check)
    if flags:
        return None, flags
    trimmed = trim_words(reply)
    return trimmed, (["trimmed"] if trimmed != reply else [])
