"""Scripted players that use only real game actions (no stat edits), for balance checks."""
from app import game, mansion as M

GOOD = ["help_cook", "share_tea", "keep_company", "promise_stay", "thank_her", "compliment", "apologize",
        "ask_portrait", "where_am_i"]


def befriend_step(s, pid):
    """Go to Mira and pick the warmest available choice; otherwise pass time."""
    mr = M.mira_room(s)
    if mr in M.ROOMS and mr != s["room"] and not M.is_locked(s, mr):
        game.move(s, pid, mr)
        return
    ch = [c["id"] for c in M.available_choices(s) if c["id"] in GOOD]
    if ch:
        game.choice(s, pid, ch[0])
    else:
        game.wait(s, pid)


def play_devotion(pid, seed=1, limit=500):
    s = game.new_game(pid, "Bot", seed=seed)
    trace = {}
    for _ in range(limit):
        if s["ending"] or s["awaiting_final"]:
            break
        befriend_step(s, pid)
        trace[s["clock"]["day"]] = dict(s["rel"])
    if s["awaiting_final"]:
        game.choice(s, pid, "stay_forever")
    return s, trace


ROUTE = [("kitchen", "silver_key"), ("hallway", "scratched_map"), ("storage_room", "bolt_cutters")]


def play_escape(pid, seed=1, limit=600):
    """Befriend until Mira sleeps at night, gather the route items while she is elsewhere, escape at night."""
    s = game.new_game(pid, "Bot", seed=seed)
    for _ in range(limit):
        if s["ending"] or s["awaiting_final"]:
            break
        a = M.activity(s)
        missing = [(room, item) for room, item in ROUTE if item not in s["inventory"]]
        if s["clock"]["phase"] == "night":
            if not missing and (a["asleep"] or a["away"]):
                if s["room"] != "foyer":
                    game.move(s, pid, "foyer")
                game.escape(s, pid)
                continue
            game.wait(s, pid)
            continue
        if missing and s["clock"]["day"] >= 1:
            room, item = missing[0]
            if M.mira_room(s) != room and not M.is_locked(s, room) and (a["room"] != "with_player"):
                if s["room"] != room:
                    game.move(s, pid, room)
                game.search(s, pid)
                continue
        befriend_step(s, pid)
    return s


def play_neglect(pid, seed=1):
    s = game.new_game(pid, "Bot", seed=seed)
    for _ in range(200):
        if s["ending"]:
            break
        game.wait(s, pid)
    return s


def play_hostile(pid, seed=1):
    s = game.new_game(pid, "Bot", seed=seed)
    for _ in range(200):
        if s["ending"]:
            break
        if M.mira_can_see(s):
            game.talk(s, pid, "You're a monster and I hate you.")
        else:
            game.move(s, pid, M.mira_room(s)) if M.mira_room(s) in M.ROOMS else game.wait(s, pid)
    return s


def _prepare_and_try(s, pid, limit=600):
    """Gather the route and attempt escape at the first night window. Returns the escape result."""
    for _ in range(limit):
        if s["ending"]:
            return None
        a = M.activity(s)
        missing = [(room, item) for room, item in ROUTE if item not in s["inventory"]]
        if s["clock"]["phase"] == "night":
            if not missing and (a["asleep"] or a["away"]):
                if s["room"] != "foyer":
                    game.move(s, pid, "foyer")
                return game.escape(s, pid)
            game.wait(s, pid)
            continue
        if missing and s["clock"]["day"] >= 1:
            room, item = missing[0]
            if M.mira_room(s) != room and not M.is_locked(s, room) and a["room"] != "with_player":
                if s["room"] != room:
                    game.move(s, pid, room)
                game.search(s, pid)
                continue
        befriend_step(s, pid)
    return None


def play_recovery(pid, limit=800):
    """Get caught escaping, recover the Iron Key and the confiscated cutters, then escape again."""
    for seed in range(1, 60):
        s = game.new_game(pid, "Bot", seed=seed)
        first = _prepare_and_try(s, pid)
        if first and not first["ok"] and not s["ending"]:
            break
    else:
        raise AssertionError("no seed produced a caught escape")
    steps = []
    for _ in range(limit):
        if s["ending"]:
            break
        a, c = M.activity(s), s["clock"]
        has_key, has_cut = "iron_key" in s["inventory"], "bolt_cutters" in s["inventory"]
        if c["phase"] == "night":
            if has_cut and (a["asleep"] or a["away"]):
                if s["room"] != "foyer":
                    game.move(s, pid, "foyer")
                game.escape(s, pid)
                steps.append("escape_attempt")
                continue
            game.wait(s, pid)
            continue
        target = "living_room" if not has_key else "basement" if not has_cut else None
        if target and M.mira_room(s) != target and a["room"] != "with_player" and not M.is_locked(s, target):
            if s["room"] != target:
                game.move(s, pid, target)
            game.search(s, pid)
            steps.append(f"search:{target}")
            continue
        befriend_step(s, pid)
    return s, steps
