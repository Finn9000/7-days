"""Quality/balance pass: legitimate playthroughs, schedule response, save/resume, AI fallback, sprites."""
import os, tempfile, unittest
from pathlib import Path
os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))
os.environ["PROVIDER"] = "mock"

from unittest import mock
from app import game, llm, mansion as M, relationship as R
from app.sprites import SCENES
from tests import bots

PUBLIC = Path(__file__).resolve().parent.parent / "Mira_figma" / "public"


class LegitimateEndingTests(unittest.TestCase):
    """Every ending reached only through real player actions: no stat edits, no debug calls."""

    def test_devotion_through_play(self):
        s, trace = bots.play_devotion("pt-devotion", seed=3)
        self.assertEqual(s["ending"]["key"], "devotion")

    def test_escape_through_play(self):
        endings = [bots.play_escape(f"pt-escape-{seed}", seed=seed)["ending"]["key"] for seed in range(1, 9)]
        self.assertIn("escape", endings)

    def test_caught_escape_recovery_route(self):
        s, steps = bots.play_recovery("pt-recovery")
        self.assertIn("iron_key", s["inventory"])
        self.assertIn("search:basement", steps)
        self.assertIn("escape_attempt", steps)
        self.assertIsNotNone(s["ending"])

    def test_failure_by_neglect(self):
        self.assertEqual(bots.play_neglect("pt-neglect")["ending"]["key"], "failure_judgment")

    def test_failure_by_cruelty(self):
        self.assertEqual(bots.play_hostile("pt-hostile")["ending"]["key"], "failure_trust")


class BalanceTests(unittest.TestCase):
    def test_affection_never_outruns_trust(self):
        _, trace = bots.play_devotion("bal-1", seed=4)
        for day, rel in trace.items():
            self.assertLessEqual(rel["affection"], rel["trust"] + R.AFFECTION_LEAD, f"day {day}: {rel}")

    def test_affection_80_not_before_day_5_even_for_perfect_play(self):
        _, trace = bots.play_devotion("bal-2", seed=5)
        early = [d for d, rel in trace.items() if rel["affection"] >= 80]
        self.assertTrue(early)
        self.assertGreaterEqual(min(early), 5)

    def test_affection_cap_rule(self):
        rel = {"trust": 40, "affection": 54, "suspicion": 10, "obsession": 20}
        R.apply_event(rel, "affectionate")
        self.assertEqual(rel["affection"], 55)  # capped at trust + 15

    def test_no_escape_on_day_one(self):
        for seed in range(1, 9):
            s = bots.play_escape(f"bal-early-{seed}", seed=seed)
            if s["ending"] and s["ending"]["type"] == "escape":
                self.assertGreaterEqual(s["clock"]["day"], 2)

    def test_escape_requires_map_and_cutters(self):
        s = game.new_game("bal-prep", "Bot", seed=1)
        M.advance(s, 3)
        s["room"] = "foyer"
        s["inventory"].append("bolt_cutters")
        self.assertIn("hidden route", " ".join(M.escape_outlook(s)["blockers"]))
        self.assertFalse(M.attempt_escape(s, roll=0.99)["ok"])
        self.assertIsNone(s["ending"])

    def test_waiting_for_trust_makes_escape_safer(self):
        s = game.new_game("bal-wait", "Bot", seed=1)
        M.advance(s, 3)
        s["inventory"] += ["bolt_cutters", "scratched_map"]
        s["clock"]["phase"] = "night"
        s["rel"]["trust"] = 55
        early = M.escape_outlook(s)["risk"]
        s["rel"]["trust"] = 80
        later = M.escape_outlook(s)["risk"]
        s["flags"]["tea_day"] = s["clock"]["day"]
        with_tea = M.escape_outlook(s)["risk"]
        self.assertGreater(early, 0.25)  # a day-2 attempt is a real gamble
        self.assertLess(later, early)
        self.assertLessEqual(with_tea, later)

    def test_daytime_escape_while_mira_awake_is_very_risky(self):
        s = game.new_game("bal-day", "Bot", seed=1)
        M.advance(s, 3)
        s["inventory"] += ["bolt_cutters", "scratched_map"]
        s["clock"]["phase"] = "afternoon"
        self.assertGreater(M.escape_outlook(s)["risk"], 0.5)


class ScheduleResponseTests(unittest.TestCase):
    def setUp(self):
        self.s = game.new_game("sched", "Bot", seed=1)
        M.advance(self.s, 3)

    def at(self, phase, **rel):
        self.s["clock"]["phase"] = phase
        self.s["rel"].update(rel)
        return M.activity(self.s)["id"]

    def test_trust_unlocks_nap_bath_and_sleep(self):
        self.assertEqual(self.at("afternoon", trust=50, affection=50, suspicion=10), "reading")
        self.assertEqual(self.at("afternoon", trust=70, affection=55, suspicion=10), "napping")
        self.assertEqual(self.at("evening", trust=80, affection=40, suspicion=10), "bathing")
        self.assertEqual(self.at("night", trust=45, suspicion=10), "vigil")
        self.assertEqual(self.at("night", trust=55, suspicion=10), "sleeping")

    def test_affection_changes_her_evening(self):
        self.assertEqual(self.at("evening", trust=50, affection=40, suspicion=10), "tea")
        self.assertEqual(self.at("evening", trust=50, affection=60, suspicion=10), "window")

    def test_affection_needed_for_nap(self):
        self.assertEqual(self.at("afternoon", trust=70, affection=40, suspicion=10), "reading")

    def test_suspicion_makes_her_follow_and_stay_awake(self):
        self.assertEqual(self.at("afternoon", trust=50, affection=40, suspicion=56), "following")
        self.assertEqual(self.at("morning", trust=50, suspicion=75), "following")
        self.assertEqual(self.at("night", trust=90, affection=90, suspicion=65), "vigil")

    def test_opportunity_flag_tracks_schedule(self):
        self.s["inventory"] += ["bolt_cutters", "scratched_map"]
        self.at("night", trust=45, suspicion=10)
        self.assertFalse(M.escape_outlook(self.s)["opportunity"])
        self.at("night", trust=60, suspicion=10)
        self.assertTrue(M.escape_outlook(self.s)["opportunity"])


class SaveResumeAndMemoryTests(unittest.TestCase):
    def test_save_resume_after_restart(self):
        from app import main
        out = main.new_game(main.NewGame(player_id="resume-player", player_name="Dara"))
        sid = out["session_id"]
        main.talk(sid, main.Talk(text="My name is Dara. I promise to bring you roses."))
        main.wait(sid)
        before = main.get_game(sid)["view"]
        main.SESSIONS.clear()  # simulate a server restart
        after = main.get_game(sid)["view"]
        self.assertEqual(before["clock"], after["clock"])
        self.assertEqual(before["stats"], after["stats"])
        self.assertEqual(before["knowledge"], after["knowledge"])
        main.SESSIONS.clear()
        resumed = main.resume(main.Resume(player_id="resume-player"))
        self.assertEqual(resumed["session_id"], sid)
        mems = main.memories(sid)["long_term"]
        self.assertTrue(any("Dara" in m["content"] for m in mems))
        self.assertTrue(any("roses" in m["content"] for m in mems))

    def test_resumed_view_does_not_replay_stale_line(self):
        from app import main
        out = main.new_game(main.NewGame(player_id="stale-line", player_name="Dara"))
        sid = out["session_id"]
        self.assertTrue(out["view"]["mira_spoke"])  # opening line
        main.talk(sid, main.Talk(text="Hello Mira, how are you?"))
        self.assertTrue(main.get_game(sid)["view"]["mira_spoke"])
        main.move(sid, main.Move(room="kitchen"))  # an action where Mira says nothing
        main.SESSIONS.clear()
        self.assertFalse(main.get_game(sid)["view"]["mira_spoke"])

    def test_save_status_has_no_404_for_new_players(self):
        from app import main
        self.assertEqual(main.save_status("never-played"), {"exists": False, "ended": False, "ending_presented": False})
        main.new_game(main.NewGame(player_id="status-player", player_name="Dara"))
        self.assertEqual(main.save_status("status-player"), {"exists": True, "ended": False, "ending_presented": False})

    def test_unknown_session_is_404(self):
        from app import main
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            main.get_game("does-not-exist")

    def test_new_game_clears_old_memories(self):
        from app import main
        out = main.new_game(main.NewGame(player_id="mem-reset", player_name="Dara"))
        main.talk(out["session_id"], main.Talk(text="My name is Dara."))
        out2 = main.new_game(main.NewGame(player_id="mem-reset", player_name="Dara"))
        self.assertEqual(main.memories(out2["session_id"])["long_term"], [])


class AIFallbackTests(unittest.TestCase):
    def test_provider_exception_returns_none_and_records_error(self):
        class Boom:
            def __init__(self, *a, **k):
                raise ConnectionError("network down")
        with mock.patch.dict(os.environ, {"PROVIDER": "openai", "OPENAI_API_KEY": "sk-test"}), \
                mock.patch("openai.OpenAI", Boom):
            self.assertIsNone(llm.call_model("sys", [{"role": "user", "content": "hi"}]))
        self.assertIn("ConnectionError", llm.LAST_ERROR["message"])

    def test_game_keeps_working_when_provider_fails(self):
        s = game.new_game("fallback", "Dara", seed=2)
        with mock.patch.object(llm, "call_model", side_effect=lambda *a, **k: None):
            out = game.talk(s, "fallback", "You look lovely today")
        self.assertTrue(out["ok"])
        self.assertEqual(out["view"]["last_line"]["source"], "fallback")
        self.assertGreater(out["view"]["stats"]["affection"], 35)

    def test_garbage_model_output_falls_back(self):
        s = game.new_game("garbage", "Dara", seed=2)
        with mock.patch.object(llm, "call_model", return_value="not json at all"):
            out = game.talk(s, "garbage", "Who are you?")
        self.assertEqual(out["view"]["last_line"]["source"], "fallback")


class RegressionTests(unittest.TestCase):
    def test_sqlite_connections_are_closed(self):
        import warnings
        from app.memory import save_long_memory, get_long_memories, delete_long_memory, list_long_memories
        with warnings.catch_warnings():
            warnings.simplefilter("error", ResourceWarning)
            save_long_memory("leak", "choice", "The player chose tea.", 3, "Mira")
            mid = list_long_memories("leak")[0]["id"]
            self.assertTrue(get_long_memories("leak"))
            self.assertTrue(delete_long_memory("leak", mid))  # delete still commits
            self.assertEqual(get_long_memories("leak"), [])
            import gc; gc.collect()

    def test_you_look_lovely_is_affectionate(self):
        from app.dialogue_rules import classify_intent
        self.assertEqual(classify_intent("You look lovely today"), "affectionate")
        self.assertEqual(classify_intent("you're so cute"), "affectionate")


class SpriteTests(unittest.TestCase):
    def test_every_sprite_id_is_in_the_manifest(self):
        from app import sprites
        self.assertEqual(sprites.check(), [])

    def test_title_screen_mood_sprites_still_exist(self):
        # The title screen keeps its own art; line["mood"] is still one of the five old moods.
        from app import sprites
        for mood in sprites.MOOD_OF:
            self.assertTrue((PUBLIC / "assets" / f"mira-{mood}.png").is_file(), mood)

    def test_every_activity_has_a_presentation(self):
        s = game.new_game("scenes", "Bot", seed=1)
        M.advance(s, 3)
        seen = set()
        for phase in M.PHASES:
            for t, a, su in [(30, 30, 10), (60, 60, 10), (80, 60, 10), (50, 40, 58), (50, 40, 75)]:
                s["clock"]["phase"] = phase
                s["rel"].update(trust=t, affection=a, suspicion=su)
                seen.add(M.activity(s)["id"])
        self.assertEqual(seen - set(SCENES), set())


if __name__ == "__main__":
    unittest.main()
