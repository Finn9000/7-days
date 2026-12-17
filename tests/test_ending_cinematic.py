"""Ending presentation: exact titles, art and staging per ending key; returning to the menu keeps
the finished save; a finished playthrough cannot be resumed. The frontend renders the same views
in Mira_figma/tests/endings.test.mjs (npm run test:endings)."""
import os, subprocess, sys, tempfile, unittest, uuid
from pathlib import Path

os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))
os.environ["PROVIDER"] = "mock"

from fastapi import HTTPException
from app import main, sprites as SP
from app import mansion as M

ROOT = Path(__file__).resolve().parent.parent

TITLES = {"failure_trust": "Shattered Trust", "failure_judgment": "Seventh Midnight",
          "failure_obsession": "Never Leave", "devotion": "Forever, Together",
          "escape": "The Open Gate", "escape_blessing": "The Last Goodbye"}
ART = {"failure_trust": "ending.failure_trust", "failure_judgment": "ending.failure_judgment",
       "failure_obsession": "ending.failure_obsession", "devotion": "ending.devotion",
       "escape": "ending.escape", "escape_blessing": "ending.mercy"}
STAGING = {"failure_trust": "blood", "failure_judgment": "blood", "failure_obsession": "chains",
           "devotion": "embrace", "escape": "dawn", "escape_blessing": "farewell"}


def ended(key):
    s = M.new_game("Dara", seed=1)
    M.end(s, key)
    return M.view(s)["ending"]


class PresentationTests(unittest.TestCase):
    def test_exact_titles(self):
        for key, title in TITLES.items():
            self.assertEqual(ended(key)["title"], title)

    def test_exact_final_illustrations(self):
        for key, art in ART.items():
            self.assertEqual(ended(key)["art"]["id"], art)
            self.assertTrue(ended(key)["art"]["url"].endswith(".png"))

    def test_staging_by_exact_key(self):
        for key, staging in STAGING.items():
            self.assertEqual(ended(key)["presentation"], staging)
        self.assertEqual(set(SP.PRESENTATIONS), set(STAGING.values()))

    def test_kill_effect_only_where_she_kills(self):
        blood = {k for k, v in SP.ENDING_ART.items() if v["presentation"] == "blood"}
        self.assertEqual(blood, {"failure_trust", "failure_judgment"})
        self.assertEqual({k for k in blood if SP.ENDING_ART[k]["outcome"] != "death"}, set())
        self.assertNotEqual(ended("failure_obsession")["presentation"], "blood")
        self.assertEqual(ended("failure_obsession")["outcome"], "captivity")

    def test_kind_endings_are_distinct(self):
        kinds = [ended(k)["presentation"] for k in ("devotion", "escape", "escape_blessing")]
        self.assertEqual(len(set(kinds)), 3)
        self.assertNotIn("blood", kinds)
        self.assertNotIn("chains", kinds)

    def test_lead_ins(self):
        lead = {k: [x["id"] for x in ended(k)["lead_in"]] for k in TITLES}
        self.assertEqual(lead["failure_trust"], ["ending_scene.kill_lunge"])
        self.assertEqual(lead["failure_judgment"], ["ending_scene.about_to_kill"])
        self.assertEqual(lead["failure_obsession"], ["ending_scene.about_to_chain"])
        self.assertEqual(lead["devotion"], ["activity.hug"])
        self.assertEqual(lead["escape"], [])
        self.assertEqual(lead["escape_blessing"], ["activity.open_gate_ending"])

    def test_frontend_fixture_matches_backend(self):
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "export_endings.py"), "--check"],
                             capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)


class FinishedSaveTests(unittest.TestCase):
    """Through the real API handlers and SQLite save, as the browser uses them."""

    def finished(self, key):
        pid = f"cine-{uuid.uuid4().hex[:8]}"
        res = main.new_game(main.NewGame(player_id=pid, player_name="Dara"))
        sid = res["session_id"]
        state = main.SESSIONS[sid]["state"]
        M.end(state, key)
        main._save(sid, main.SESSIONS[sid], {})
        return pid, sid

    def test_return_to_menu_keeps_the_ending(self):
        for key in TITLES:
            pid, sid = self.finished(key)
            # The menu button only changes the screen; reloading the save shows the same ending.
            main.SESSIONS.clear()
            self.assertEqual(main.save_status(pid), {"exists": True, "ended": True, "ending_presented": False})
            again = main.resume(main.Resume(player_id=pid))
            self.assertEqual(again["view"]["ending"]["key"], key)
            self.assertEqual(again["view"]["ending"]["title"], TITLES[key])

    def test_no_gameplay_after_an_ending(self):
        pid, sid = self.finished("failure_obsession")
        main.SESSIONS.clear()
        for call in (lambda: main.wait(sid), lambda: main.search(sid), lambda: main.escape(sid),
                     lambda: main.move(sid, main.Move(room="hallway")),
                     lambda: main.choice(sid, main.Choice(choice_id="compliment")),
                     lambda: main.final(sid, main.Choice(choice_id="stay_forever"))):
            out = call()
            self.assertFalse(out["ok"])
            self.assertEqual(out["view"]["ending"]["key"], "failure_obsession")
        main.talk(sid, main.Talk(text="Let me go"))
        self.assertEqual(main.resume(main.Resume(player_id=pid))["view"]["ending"]["key"], "failure_obsession")

    def test_a_new_game_is_needed_for_another_playthrough(self):
        pid, sid = self.finished("escape")
        fresh = main.new_game(main.NewGame(player_id=pid, player_name="Dara"))
        self.assertNotEqual(fresh["session_id"], sid)
        self.assertIsNone(fresh["view"]["ending"])
        self.assertEqual(main.save_status(pid), {"exists": True, "ended": False, "ending_presented": False})

    def test_unknown_session_is_refused(self):
        with self.assertRaises(HTTPException):
            main.wait("no-such-session")


if __name__ == "__main__":
    unittest.main()
