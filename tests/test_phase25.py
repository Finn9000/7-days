"""Phase 2.5: an ending reached, its cinematic completed, and the ending recorded are three different
states; the moon garden is visible from the hallway window without becoming a room; the bath stays
private. Browser behaviour was checked separately in Chrome (see the Phase 2.5 report)."""
import os, tempfile, unittest, uuid

os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))
os.environ["PROVIDER"] = "mock"

from fastapi import HTTPException
from app import main, mansion as M, sprites as SP, emotion as E

KEYS = ("failure_trust", "failure_judgment", "failure_obsession", "devotion", "escape", "escape_blessing")


def finished_session(key):
    pid = f"p25-{uuid.uuid4().hex[:8]}"
    res = main.new_game(main.NewGame(player_id=pid, player_name="Dara"))
    sid = res["session_id"]
    M.end(main.SESSIONS[sid]["state"], key)
    main._save(sid, main.SESSIONS[sid], {})
    return pid, sid


class EndingStates(unittest.TestCase):
    def test_reached_is_recorded_but_not_yet_presented(self):
        for key in KEYS:
            pid, sid = finished_session(key)
            self.assertEqual(main.save_status(pid), {"exists": True, "ended": True, "ending_presented": False})
            self.assertFalse(main.resume(main.Resume(player_id=pid))["view"]["ending"]["presented"])

    def test_presenting_is_recorded_once_and_changes_nothing_else(self):
        for key in KEYS:
            pid, sid = finished_session(key)
            before = dict(main.SESSIONS[sid]["state"]["ending"])
            out = main.ending_presented(sid)
            self.assertTrue(out["ok"])
            self.assertTrue(out["view"]["ending"]["presented"])
            after = main.SESSIONS[sid]["state"]["ending"]
            self.assertEqual({k: v for k, v in after.items() if k != "presented"}, before, key)
            main.ending_presented(sid)  # a second report (a rerender) is harmless
            self.assertEqual(main.SESSIONS[sid]["state"]["ending"]["key"], key)

    def test_presented_survives_a_restart(self):
        pid, sid = finished_session("failure_trust")
        main.ending_presented(sid)
        main.SESSIONS.clear()
        self.assertEqual(main.save_status(pid), {"exists": True, "ended": True, "ending_presented": True})
        view = main.resume(main.Resume(player_id=pid))["view"]
        self.assertEqual(view["ending"]["key"], "failure_trust")
        self.assertTrue(view["ending"]["presented"])

    def test_reload_during_the_cinematic_never_reopens_gameplay(self):
        for key in KEYS:
            pid, sid = finished_session(key)
            main.SESSIONS.clear()  # the page reloaded before the final screen
            sid = main.resume(main.Resume(player_id=pid))["session_id"]
            for call in (lambda: main.wait(sid), lambda: main.search(sid),
                         lambda: main.move(sid, main.Move(room="hallway")),
                         lambda: main.choice(sid, main.Choice(choice_id="compliment"))):
                try:
                    res = call()
                except HTTPException:
                    continue
                self.assertFalse(res["ok"], key)
            self.assertEqual(main.SESSIONS[sid]["state"]["ending"]["key"], key)

    def test_nothing_to_present_without_an_ending(self):
        pid = f"p25-{uuid.uuid4().hex[:8]}"
        sid = main.new_game(main.NewGame(player_id=pid, player_name="Dara"))["session_id"]
        self.assertFalse(main.ending_presented(sid)["ok"])
        self.assertIsNone(main.SESSIONS[sid]["state"]["ending"])

    def test_old_saves_without_the_flag_still_load(self):
        s = M.new_game("Dara", seed=3)
        M.end(s, "devotion")
        s["ending"].pop("presented", None)
        self.assertFalse(M.view(s)["ending"]["presented"])
        self.assertEqual(M.view(s)["ending"]["title"], "Forever, Together")

    def test_the_first_ending_still_wins(self):
        s = M.new_game("Dara", seed=3)
        M.end(s, "escape")
        M.mark_ending_presented(s)
        M.end(s, "failure_trust")
        self.assertEqual(s["ending"]["key"], "escape")


def garden_state(room):
    s = M.new_game("Dara", seed=11)
    M.advance(s, 3)
    s.pop("pending_mira_event", None)
    s["rel"].update(trust=60, affection=40, suspicion=10)
    s["emotion"] = {**E.baseline(s["rel"]), "calm": 80, "happiness": 75}
    s["clock"]["phase"], s["clock"]["tick"], s["room"] = "afternoon", 0, room
    s["action"] = 5
    return s


class GardenAndBath(unittest.TestCase):
    def test_she_gardens_on_a_peaceful_afternoon(self):
        self.assertEqual(M.activity(garden_state("hallway"))["id"], "garden")

    def test_visible_through_the_hallway_window(self):
        v = M.view(garden_state("hallway"))
        self.assertEqual(v["stage"]["background"]["id"], "background.garden")
        self.assertEqual(v["stage"]["mira"]["kind"], "glimpse")
        self.assertIn(v["stage"]["mira"]["id"], SP.POSES["garden"])
        self.assertEqual(v["stage"]["through"]["room"], "hallway")
        self.assertIn("Mira", v["stage"]["through"]["caption"])

    def test_the_view_is_not_a_visit(self):
        s = garden_state("hallway")
        v = M.view(s)
        self.assertEqual(v["room"]["id"], "hallway")       # the player is still in the hallway
        self.assertFalse(v["mira"]["present"])
        self.assertFalse(v["mira"]["can_talk"])            # she cannot hear you from the garden
        self.assertEqual(v["choices"], [])
        # Phase 3.5: the garden door is right there; walking through it is a visit
        self.assertTrue(M.move(s, "garden")["ok"])
        self.assertTrue(M.view(s)["mira"]["can_talk"])

    def test_no_view_from_rooms_without_that_window(self):
        for room in ("kitchen", "bedroom", "living_room", "storage_room"):
            v = M.view(garden_state(room))
            self.assertIsNone(v["stage"]["mira"], room)
            self.assertNotIn("through", v["stage"], room)

    def test_the_bath_is_never_shown(self):
        s = garden_state("hallway")
        s["clock"]["phase"] = "evening"
        s["rel"].update(trust=80)
        self.assertEqual(M.activity(s)["id"], "bathing")
        for room in M.ROOM_ORDER:
            s["room"] = room
            stage = M.view(s)["stage"]
            self.assertIsNone(stage["mira"], room)
            self.assertNotIn("through", stage, room)
        used = {a for v in SP.SCENES.values() if v for a in v} | set(SP.SCENE_POSES.values())
        self.assertNotIn("activity.showering", used)
        for rooms in SP.GARDEN_VIEWS.values():
            for poses in rooms.values():
                self.assertNotIn("activity.showering", poses)

    def test_present_activities_always_draw_her(self):
        s = garden_state("living_room")
        for phase, rel, room in (("morning", {}, "kitchen"), ("afternoon", {"trust": 40}, "living_room"),
                                 ("evening", {"trust": 40, "affection": 40}, "living_room"),
                                 ("evening", {"trust": 60, "affection": 60}, "hallway")):
            s["clock"]["phase"], s["room"] = phase, room
            s["rel"].update(rel)
            s["emotion"] = E.baseline(s["rel"])
            if M.mira_present(s):
                self.assertIsNotNone(M.view(s)["stage"]["mira"], (phase, rel))


if __name__ == "__main__":
    unittest.main()
