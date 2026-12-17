"""Phase 3.5: the moon garden is a real place. Reached only through the hallway, it has its own background,
Mira's gardening poses, things to look at, and the existing escape and endings are unchanged."""
import os, tempfile, unittest, uuid

os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))
os.environ["PROVIDER"] = "mock"

from app import game, mansion as M, emotion as E, sprites as SP, migrations, events as EV


def day1(room="hallway"):
    s = M.new_game("Dara", seed=11)
    M.advance(s, 3)
    s.pop("pending_mira_event", None)
    s["room"] = room
    s["action"] = 1
    return s


def gardening(room="garden"):
    s = day1(room)
    s["rel"].update(trust=60, affection=40, suspicion=10)
    s["emotion"] = {**E.baseline(s["rel"]), "calm": 80, "happiness": 75}
    s["clock"]["phase"], s["clock"]["tick"] = "afternoon", 0
    return s


class Navigation(unittest.TestCase):
    def test_only_the_hallway_door(self):
        s = day1("kitchen")
        self.assertFalse(M.move(s, "garden")["ok"])
        v = {r["id"]: r for r in M.view(s)["rooms"]}
        self.assertFalse(v["garden"]["reachable"])
        self.assertEqual(v["garden"]["via"], "hallway")
        M.move(s, "hallway")
        self.assertTrue({r["id"]: r for r in M.view(s)["rooms"]}["garden"]["reachable"])
        self.assertTrue(M.move(s, "garden")["ok"])
        # from the garden, only back to the hallway
        self.assertFalse(M.move(s, "kitchen")["ok"])
        self.assertEqual(s["room"], "garden")
        self.assertTrue(M.move(s, "hallway")["ok"])

    def test_other_rooms_still_connect_freely(self):
        s = day1("bedroom")
        for r in ("kitchen", "living_room", "foyer", "bedroom", "hallway"):
            self.assertTrue(M.move(s, r)["ok"], r)

    def test_garden_is_not_a_way_out(self):
        s = gardening()
        s["inventory"] += ["bolt_cutters", "scratched_map"]
        self.assertFalse(M.attempt_escape(s)["ok"])
        self.assertIsNone(s["ending"])

    def test_old_saves_without_a_garden_still_load(self):
        s = day1()
        del s["room_items"]["garden"]
        s["schema"] = 2
        migrations.migrate_state(s)
        M.view(s)
        M.move(s, "garden")
        self.assertTrue(M.search(s)["ok"])
        self.assertIn("rusted_locket", s["inventory"])


class WithMira(unittest.TestCase):
    def test_she_is_drawn_gardening_and_you_can_talk(self):
        s = gardening()
        v = M.view(s)
        self.assertEqual(v["stage"]["background"]["id"], "background.garden")
        self.assertIn(v["stage"]["mira"]["id"], SP.POSES["garden"])
        self.assertTrue(v["mira"]["can_talk"])
        ids = [c["id"] for c in v["choices"]]
        self.assertIn("help_garden", ids)
        self.assertIn("ask_garden", ids)

    def test_helping_her_is_remembered(self):
        s = gardening()
        r = M.choose(s, "help_garden")
        self.assertTrue(r["ok"])
        self.assertEqual(r["scene"], "garden_together")
        e = [e for e in s["events"] if e["type"] == "shared_activity"][-1]
        self.assertEqual(e["target"], "garden")
        self.assertIn("roses", EV.describe(e) if hasattr(EV, "describe") else e["memory"])

    def test_talking_in_the_garden(self):
        pid = f"g-{uuid.uuid4().hex[:6]}"
        s = gardening()
        game.talk(s, pid, "Tell me about your roses")
        self.assertEqual(s["last_line"]["speaker"], "Mira")
        self.assertEqual(s["convo"]["topic"], "garden")

    def test_no_talk_when_she_is_elsewhere(self):
        s = day1("garden")  # morning: she is cooking
        self.assertFalse(M.view(s)["mira"]["can_talk"])
        self.assertEqual(M.view(s)["choices"], [])
        self.assertIsNone(M.view(s)["stage"]["mira"])


class Examining(unittest.TestCase):
    def test_features_take_time_and_give_clues(self):
        s = day1("garden")
        names = {f["id"] for f in M.view(s)["features"]}
        self.assertEqual(names, {"roses", "moon_flowers", "fountain", "bench", "walls"})
        ticks = s["clock"]["total_ticks"]
        r = M.examine(s, "fountain")
        self.assertTrue(r["ok"])
        self.assertIn("Seven days", r["message"])
        self.assertEqual(s["clock"]["total_ticks"], ticks + 1)
        self.assertTrue(next(f for f in M.view(s)["features"] if f["id"] == "fountain")["seen"])

    def test_unseen_looking_changes_nothing_she_knows(self):
        s = day1("garden")
        before = dict(s["rel"])
        M.examine(s, "moon_flowers")
        self.assertEqual(s["rel"], before)
        self.assertFalse([e for e in s["events"] if e["type"] == "garden_secret_noticed"])

    def test_she_notices_the_secret_bed(self):
        s = gardening()
        before = s["rel"]["suspicion"]
        r = M.examine(s, "moon_flowers")
        self.assertEqual(r["mira_event"], "garden_secret")
        self.assertGreater(s["rel"]["suspicion"], before)
        self.assertTrue([e for e in s["events"] if e["type"] == "garden_secret_noticed" and e["source"] == "witnessed"])
        # only once
        again = M.examine(s, "moon_flowers")
        self.assertIsNone(again["mira_event"])

    def test_her_reaction_line(self):
        pid = f"g-{uuid.uuid4().hex[:6]}"
        s = gardening()
        game.examine(s, pid, "moon_flowers")
        self.assertEqual(s["last_line"]["speaker"], "Mira")
        self.assertNotIn(s["last_line"]["expression"], ("unhinged", "threatening_01", "threatening_02"))

    def test_mood_hint_matches_her_reaction(self):
        pid = f"g-{uuid.uuid4().hex[:6]}"
        s = gardening()
        self.assertEqual(M.view(s)["mira"]["feeling"], E.HINTS["happiness"])  # calm, happy gardening
        game.examine(s, pid, "moon_flowers")
        hint = M.view(s)["mira"]["feeling"]
        self.assertNotIn("humming", hint, s["last_line"]["expression"])
        # once she moves on, the hint follows her feelings again
        s["action"] += 1
        self.assertEqual(M.view(s)["mira"]["feeling"], E.hint(s))

    def test_unknown_feature(self):
        s = day1("kitchen")
        self.assertFalse(M.examine(s, "fountain")["ok"])
        self.assertEqual(M.view(s)["features"], [])

    def test_the_locket_is_a_clue_only(self):
        s = day1("garden")
        M.search(s)
        self.assertIn("rusted_locket", s["inventory"])
        self.assertEqual(M.ITEMS["rusted_locket"]["kind"], "clue")
        self.assertTrue(M.escape_outlook(s)["blockers"])  # it opens nothing


class EndingsUnchanged(unittest.TestCase):
    def test_six_endings_and_their_conditions(self):
        self.assertEqual(set(M.ENDINGS), {"escape", "escape_blessing", "devotion", "failure_trust",
                                          "failure_judgment", "failure_obsession"})
        self.assertNotIn("garden", [k for k in SP.ENDING_ART if SP.ENDING_ART[k].get("place") == "garden"])


if __name__ == "__main__":
    unittest.main()
