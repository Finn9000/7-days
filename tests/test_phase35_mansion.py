"""Phase 3.5 mansion review: every room has its background, locks hold, Mira is only reachable where she is,
private places are never drawn, and the six endings are still reached by their own conditions."""
import os, tempfile, unittest, json

os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))
os.environ["PROVIDER"] = "mock"

from app import mansion as M, sprites as SP, emotion as E


def day1(room="bedroom", phase="morning"):
    s = M.new_game("Dara", seed=5)
    M.advance(s, 3)
    s.pop("pending_mira_event", None)
    s["room"], s["clock"]["phase"], s["clock"]["tick"], s["action"] = room, phase, 0, 1
    return s


class Rooms(unittest.TestCase):
    def test_eight_rooms_each_with_its_background(self):
        self.assertEqual(len(M.ROOMS), 8)
        for r in M.ROOMS:
            s = day1(r)
            self.assertEqual(M.view(s)["stage"]["background"]["id"], SP.ROOM_BACKGROUNDS[r], r)
            self.assertTrue(M.ROOMS[r]["description"])

    def test_locks_hold_until_the_key(self):
        for room, key in (("storage_room", "silver_key"), ("basement", "iron_key")):
            s = day1("hallway")
            self.assertFalse(M.move(s, room)["ok"])
            self.assertEqual(s["room"], "hallway")
            s["inventory"].append(key)
            self.assertTrue(M.move(s, room)["ok"])

    def test_she_is_only_talkable_where_she_is(self):
        for phase in M.PHASES:
            for r in M.ROOMS:
                s = day1(r, phase)
                v = M.view(s)
                where = M.mira_room(s)
                if v["mira"]["can_talk"]:
                    self.assertEqual(where, r, (phase, r))
                else:
                    self.assertEqual(v["choices"], [], (phase, r))

    def test_the_bath_and_shower_art_are_never_drawn(self):
        s = day1("hallway", "evening")
        s["rel"].update(trust=80)
        self.assertEqual(M.activity(s)["id"], "bathing")
        for r in M.ROOMS:
            s["room"] = r
            blob = json.dumps(M.view(s)["stage"])
            self.assertNotIn("showering", blob, r)
            self.assertIsNone(M.view(s)["stage"]["mira"], r)

    def test_background_survives_dialogue_and_moves(self):
        from app import game
        s = day1("kitchen")
        game.talk(s, "pid-m", "Good morning")
        self.assertEqual(M.view(s)["stage"]["background"]["id"], "background.kitchen")
        stats = dict(s["rel"])
        M.move(s, "hallway"); M.move(s, "garden"); M.move(s, "hallway")
        self.assertEqual(s["rel"], stats)  # walking around changes no relationship value
        self.assertEqual(M.view(s)["stage"]["background"]["id"], "background.hallway")


class Endings(unittest.TestCase):
    def test_each_ending_is_recorded_once_and_never_replaced(self):
        for key in M.ENDINGS:
            s = day1()
            M.end(s, key)
            self.assertEqual(s["ending"]["key"], key)
            for other in M.ENDINGS:
                M.end(s, other)
            self.assertEqual(s["ending"]["key"], key)
            v = M.view(s)
            self.assertEqual(v["ending"]["key"], key)
            self.assertEqual(v["choices"], [])
            self.assertFalse(M.move(s, "hallway")["ok"])
            self.assertFalse(M.examine(s, "roses")["ok"])

    def test_conditions(self):
        s = day1(); s["rel"]["trust"] = 1; M.apply(s, "threat")
        self.assertEqual(s["ending"]["key"], "failure_trust")
        s = day1(); s["clock"].update(day=7, phase="night", tick=2); s["rel"].update(trust=30, affection=30)
        M.advance(s, 1); self.assertEqual(s["ending"]["key"], "failure_judgment")
        for obsession, key in ((80, "failure_obsession"), (40, "escape_blessing")):
            s = day1(); s["clock"].update(day=7, phase="night", tick=2); s["rel"].update(trust=85, affection=85, obsession=obsession)
            M.advance(s, 1); self.assertTrue(s["awaiting_final"])
            M.final_decision(s, "ask_leave"); self.assertEqual(s["ending"]["key"], key)
        s = day1(); s["clock"].update(day=7, phase="night", tick=2); s["rel"].update(trust=85, affection=85)
        M.advance(s, 1); M.final_decision(s, "stay_forever"); self.assertEqual(s["ending"]["key"], "devotion")
        s = day1("foyer", "night"); s["inventory"] += ["bolt_cutters", "scratched_map"]
        M.attempt_escape(s, roll=0.99); self.assertEqual(s["ending"]["key"], "escape")


if __name__ == "__main__":
    unittest.main()
