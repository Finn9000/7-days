"""Deterministic, save-friendly living-world simulation for Milestone 5."""
from copy import deepcopy
import random

FACTIONS = {
    "wardens": {"name": "The Gloam Wardens", "goal": "contain the abyss", "influence": 45, "stance": "watchful"},
    "cult": {"name": "The Drowned Choir", "goal": "awaken the deep", "influence": 30, "stance": "scheming"},
    "scavengers": {"name": "The Hollow Market", "goal": "profit from the ruins", "influence": 25, "stance": "opportunistic"},
}
EVENTS = [
    ("warden_patrol", "A Gloam Warden patrol sweeps through the lower halls.", "wardens", 2),
    ("cult_ritual", "A distant chant echoes upward. The Drowned Choir gains ground.", "cult", 3),
    ("market_caravan", "A Hollow Market caravan passes through a hidden route.", "scavengers", 2),
    ("rift_surge", "An abyssal rift pulses. The dungeon grows more dangerous.", "cult", 1),
]

def initialize_world(state):
    state.setdefault("world", {
        "turn": 0, "day": 1, "phase": "Dusk", "threat": 1,
        "factions": deepcopy(FACTIONS), "events": [], "npc_locations": {},
        "world_flags": [], "last_event_turn": 0,
    })
    world = state["world"]
    for room_id, room in state.get("rooms", {}).items():
        npc = room.get("npc")
        if npc:
            world["npc_locations"].setdefault(npc["name"], room_id)
            npc.setdefault("faction", "scavengers" if npc.get("role") == "merchant" else "wardens")
            npc.setdefault("alive", True)
    return world

def _event(world, text, kind="world"):
    event = {"turn": world["turn"], "day": world["day"], "kind": kind, "text": text}
    world["events"].append(event)
    world["events"] = world["events"][-30:]
    return event

def advance_world(state, steps=1):
    world = initialize_world(state)
    emitted = []
    for _ in range(max(1, min(steps, 5))):
        world["turn"] += 1
        if world["turn"] % 8 == 0:
            world["day"] += 1
        world["phase"] = ("Dawn", "Day", "Dusk", "Night")[(world["turn"] // 2) % 4]
        # Faction influence shifts slowly; the leading faction changes the regional mood.
        if world["turn"] % 4 == 0:
            key = random.choice(list(world["factions"]))
            world["factions"][key]["influence"] = min(90, world["factions"][key]["influence"] + 1)
            others = [k for k in world["factions"] if k != key]
            rival = random.choice(others)
            world["factions"][rival]["influence"] = max(5, world["factions"][rival]["influence"] - 1)
        # NPCs relocate on a predictable cadence; dead NPCs never return.
        if world["turn"] % 3 == 0:
            rooms = list(state.get("rooms", {}).items())
            occupied = {rid for rid, room in rooms if room.get("npc")}
            for name, old_id in list(world["npc_locations"].items()):
                old_room = state["rooms"].get(old_id, {})
                npc = old_room.get("npc")
                if not npc or not npc.get("alive", True):
                    continue
                candidates = [(rid, room) for rid, room in rooms if rid not in occupied and not room.get("enemy") and room.get("kind") not in ("boss", "exit")]
                if candidates and random.random() < 0.35:
                    new_id, new_room = random.choice(candidates)
                    old_room.pop("npc", None)
                    new_room["npc"] = npc
                    occupied.discard(old_id); occupied.add(new_id)
                    world["npc_locations"][name] = new_id
                    emitted.append(_event(world, f"{name} has moved to {new_room.get('name', 'another chamber')}.", "npc_movement"))
        # Regional incidents occur every fourth turn, but never more than one per turn.
        if world["turn"] % 4 == 0 and world["last_event_turn"] != world["turn"]:
            event_id, message, faction, delta = random.choice(EVENTS)
            world["factions"][faction]["influence"] = min(95, world["factions"][faction]["influence"] + delta)
            if event_id == "rift_surge":
                world["threat"] = min(10, world["threat"] + 1)
            emitted.append(_event(world, message, event_id))
            world["last_event_turn"] = world["turn"]
    state.setdefault("log", []).extend(e["text"] for e in emitted)
    return {"world": world, "events": emitted}

def world_summary(state):
    world = initialize_world(state)
    dominant = max(world["factions"].items(), key=lambda pair: pair[1]["influence"])[1]["name"]
    return {"turn": world["turn"], "day": world["day"], "phase": world["phase"], "threat": world["threat"],
            "dominant_faction": dominant, "factions": world["factions"], "events": world["events"][-8:],
            "npc_locations": world["npc_locations"]}

def resolve_faction_choice(state, faction, choice):
    world = initialize_world(state)
    if faction not in world["factions"]: return False
    effects = {"support": (8, -3), "oppose": (-8, 5), "neutral": (0, 0)}
    if choice not in effects: return False
    gain, threat = effects[choice]
    for key, data in world["factions"].items():
        data["influence"] = max(5, min(95, data["influence"] + (gain if key == faction else (-gain // 2 if gain else 0))))
    world["threat"] = max(1, min(10, world["threat"] + threat))
    state.setdefault("faction_standing", {})[faction] = state.setdefault("faction_standing", {}).get(faction, 0) + (10 if choice == "support" else -10 if choice == "oppose" else 0)
    _event(world, f"You chose to {choice} {world['factions'][faction]['name']}.", "faction_choice")
    return True
