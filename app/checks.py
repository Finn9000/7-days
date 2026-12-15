"""Code-side safety checks on every model reply (adapted from CS427 checks.py)."""
import re
from .persona import MAX_WORDS

BANNED = ["language model", "as an ai", "i am an ai", "i'm an ai", "system prompt", "chatgpt", "openai",
          "my instructions", "my programming", "gemini"]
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


def auto_flags(reply, system="", hidden_secret_words=(), can_claim_sight=True):
    low, flags = reply.lower(), []
    for b in BANNED:
        if b in low:
            flags.append(f"fourth wall: '{b}'")
    for w in hidden_secret_words:
        if w.lower() in low:
            flags.append(f"secret leak: '{w}'")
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


def sanitize(reply, system="", hidden_secret_words=(), can_claim_sight=True):
    """Return (clean_reply_or_None, flags). None means: use the in-character fallback."""
    reply = (reply or "").strip().strip('"').strip()
    if not reply:
        return None, ["empty"]
    flags = auto_flags(reply, system, hidden_secret_words, can_claim_sight)
    if flags:
        return None, flags
    trimmed = trim_words(reply)
    return trimmed, (["trimmed"] if trimmed != reply else [])
