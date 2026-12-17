"""Phase 2, Milestone 2: dynamic Mira behavior (schedule, speaking first, activities, continuity)."""
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))

from app import daily_life as DL, emotion as E, events as EV, game, initiative, llm, mansion as M, migrations
from app.memory import save_long_memory
from app.sprites import SCENES
from tests.test_phase2_memory import at_gate, fresh, only_offer, v1_state


def at(s, phase, tick=0):
    s["clock"]["phase"], s["clock"]["tick"] = phase, tick
    return s


def offline():
    return mock.patch.object(llm, "call_model", return_value=None)


class ServiceCase(unittest.TestCase):
    """A day-2 game beside Mira in the kitchen, with her opening lines allowed straight away."""
    pid = "behavior"

    def setUp(self):
        self.s = game.new_game(self.pid, "Dara", seed=11)
        for _ in range(3):
            game.wait(self.s, self.pid)
            if self.s["ultimatum_active"]:
                break
        self.s["clock"]["day"] = 2
        self.s["room"] = "kitchen"
        self.s["flags"].pop("initiative", None)

    def opened(self):
        line = self.s["last_line"] or {}
        return line.get("initiated") and line.get("action") == self.s["action"]


# --------------------------------------------------------------------------- schedule
class DynamicScheduleTests(unittest.TestCase):
    def test_a_hurtful_quarrel_sends_her_away_for_a_phase(self):
        s = fresh()
        s["emotion"]["frustration"] = 55
        M.apply_talk(s, "rude", "Go away, you monster.")
        a = M.activity(s)
        self.assertEqual(a["id"], "sulking")
        self.assertTrue(a["away"])
        self.assertFalse(M.mira_can_see(s))
        M.advance(s, DL.AVOID_TICKS)
        self.assertNotEqual(M.activity(s)["id"], "sulking")

    def test_a_mild_disagreement_does_not(self):
        s = fresh()
        s["emotion"]["frustration"] = 10
        M.apply_talk(s, "refuse_stay", "I never agreed to stay.")
        self.assertNotEqual(M.activity(s)["id"], "sulking")

    def test_a_calm_mira_shrugs_off_one_rude_remark(self):
        s = fresh()
        M.apply_talk(s, "rude", "Go away.")
        self.assertNotEqual(M.activity(s)["id"], "sulking")
        for text in ("You're a monster.", "I hate you.", "Leave me alone."):
            M.apply_talk(s, "rude", text)
        self.assertEqual(M.activity(s)["id"], "sulking")  # sustained cruelty does drive her away

    def test_fear_of_abandonment_keeps_her_awake_at_night(self):
        s = at(fresh(), "night")
        s["rel"].update(trust=60, suspicion=20)
        self.assertEqual(M.activity(s)["id"], "sleeping")
        calm_risk = M.escape_outlook(s)["risk"]
        s["emotion"]["abandonment_fear"] = 75
        self.assertEqual(M.activity(s)["id"], "pacing")
        self.assertGreater(M.escape_outlook(s)["risk"], calm_risk)

    def test_a_caught_escape_changes_the_following_nights(self):
        s = at_gate(fresh(), trust=80)
        M.attempt_escape(s, roll=0.0)
        s["rel"]["trust"], s["rel"]["suspicion"] = 60, 30
        s["clock"]["day"] += 1
        at(s, "night")
        self.assertEqual(M.activity(s)["id"], "pacing")  # the night after, she is too afraid to sleep
        s["clock"]["day"] += 1
        for _ in range(8):
            E.drift(s)
        self.assertEqual(M.activity(s)["id"], "sleeping")  # ...until the fear fades

    def test_suspicion_sends_her_to_inspect_the_disturbed_room(self):
        s = fresh()
        s["rel"]["suspicion"] = 45
        EV.record(s, "tampering_suspected", "suspected", target="hallway", room="hallway")
        a = M.activity(at(s, "afternoon"))
        self.assertEqual((a["id"], a["room"]), ("inspecting", "hallway"))
        s["rel"]["suspicion"] = 20
        self.assertNotEqual(M.activity(s)["id"], "inspecting")

    def test_inspection_happens_only_the_afternoon_after(self):
        s = fresh()
        s["rel"]["suspicion"] = 45
        EV.record(s, "tampering_suspected", "suspected", target="hallway", room="hallway")
        s["clock"]["day"] += 2
        self.assertNotEqual(M.activity(at(s, "afternoon"))["id"], "inspecting")

    def test_loneliness_makes_her_seek_the_player(self):
        s = at(fresh(), "evening")
        s["emotion"]["loneliness"] = 70
        a = M.activity(s)
        self.assertEqual((a["id"], a["room"]), ("seeking", "with_player"))
        self.assertIn("keep_company", [c["id"] for c in M.available_choices(s)])

    def test_sharing_time_eases_loneliness(self):
        s = at(fresh(), "evening")
        s["emotion"]["loneliness"] = 70
        M.choose(s, only_offer(s, "keep_company"))
        self.assertLess(s["emotion"]["loneliness"], 65)
        self.assertNotEqual(M.activity(s)["id"], "seeking")

    def test_a_calm_happy_mira_spends_afternoons_in_her_garden(self):
        s = at(fresh(), "afternoon")
        s["rel"].update(trust=60, affection=40)
        s["emotion"].update(calm=65, happiness=60)
        a = M.activity(s)
        self.assertEqual(a["id"], "garden")
        self.assertTrue(a["away"])
        s["rel"].update(trust=70, affection=60)
        self.assertEqual(M.activity(s)["id"], "napping")  # the v1 rule still comes first

    def test_story_overrides_still_win(self):
        s = fresh()
        s["emotion"]["loneliness"] = 90
        s["flags"]["watch_day"] = s["clock"]["day"]
        self.assertEqual(M.activity(s)["id"], "watching")
        s["flags"]["watch_day"] = None
        s["rel"]["suspicion"] = 75
        self.assertEqual(M.activity(at(s, "afternoon"))["id"], "following")

    def test_every_new_activity_has_a_scene(self):
        for act in ("sulking", "pacing", "inspecting", "seeking", "garden"):
            self.assertIn(act, SCENES)


# --------------------------------------------------------------------------- speaking first
class InitiativeTests(ServiceCase):
    def test_she_greets_the_player_once_a_morning(self):
        self.s["room"] = "bedroom"
        with offline():
            game.move(self.s, self.pid, "kitchen")
        self.assertTrue(self.opened())
        self.assertIn("?", self.s["last_line"]["text"])  # she asks something back
        self.s["flags"]["initiative"]["last_tick"] = -99
        with offline():
            game.move(self.s, self.pid, "hallway")
            game.move(self.s, self.pid, "kitchen")
        self.assertFalse(self.opened())

    def test_cooldown_and_daily_limit(self):
        f = initiative._flags(self.s)
        f["last_tick"] = self.s["clock"]["total_ticks"]
        self.assertIsNone(initiative.choose(self.s, "cooking"))
        f["last_tick"] = -99
        f["per_day"][str(self.s["clock"]["day"])] = initiative.MAX_PER_DAY
        self.assertIsNone(initiative.choose(self.s, "cooking"))

    def test_a_new_day_resets_the_cooldown_but_not_the_daily_limit(self):
        f = initiative._flags(self.s)
        f["last_tick"], f["last_day"] = self.s["clock"]["total_ticks"], self.s["clock"]["day"] - 1
        self.assertIsNotNone(initiative.choose(self.s, "cooking"))
        f["per_day"][str(self.s["clock"]["day"])] = initiative.MAX_PER_DAY
        self.assertIsNone(initiative.choose(self.s, "cooking"))

    def test_story_choices_are_never_crowded_out(self):
        self.s["flags"]["unlocked"] = ["childhood_dish"]
        self.s["flags"]["used_choices"] = []
        self.s["rel"]["suspicion"] = 45  # apology is on offer too
        offered = [c["id"] for c in M.available_choices(self.s)]
        self.assertIn("promise_stay", offered)
        self.assertIn("apologize", offered)
        self.assertLessEqual(sum(c in DL.CONFIDES for c in offered), 1)

    def test_she_does_not_speak_first_every_turn(self):
        self.s["rel"]["trust"] = 55
        openers = 0
        with offline():
            for i in range(24):
                if self.s["ending"]:
                    break
                game.wait(self.s, self.pid)
                target = M.mira_room(self.s)
                if target in M.ROOMS and target != self.s["room"] and not M.is_locked(self.s, target):
                    game.move(self.s, self.pid, target)
                openers += bool(self.opened())
        self.assertGreater(openers, 0)
        self.assertLessEqual(openers, 10)

    def test_she_confronts_a_broken_promise_and_only_once(self):
        with offline():
            game.choice(self.s, self.pid, only_offer(self.s, "promise_stay"))
            at_gate(self.s, trust=75)
            caught = M.attempt_escape
            with mock.patch.object(M, "attempt_escape", lambda s: caught(s, roll=0.0)):
                game.escape(self.s, self.pid)
            initiative._flags(self.s)["last_tick"] = -99
            game.wait(self.s, self.pid)  # she is watching them all day: she is right there
        self.assertTrue(self.opened())
        self.assertIn("promised", self.s["last_line"]["text"])
        self.assertIn("?", self.s["last_line"]["text"])
        choices = [c for c in initiative.candidates(self.s, "watching") if c[0] == "betrayal"]
        key = initiative._once_key("betrayal", "event", self.s, choices[0][1])
        self.assertIn(key, self.s["flags"]["initiative"]["done"])

    def test_suspicion_opener_asks_without_claiming_to_have_seen(self):
        EV.record(self.s, "tampering_suspected", "suspected", target="hallway", room="hallway")
        chosen = initiative.choose(self.s, "cooking")
        self.assertEqual(chosen["topic"], "suspicion")
        self.assertIn("did NOT see", chosen["context"])
        line = initiative.TOPICS["suspicion"][0][0].format(target="hallway")
        self.assertNotRegex(line.lower(), r"\bi saw\b")
        self.assertIn("?", line)

    def test_follow_up_on_something_the_player_said_this_playthrough(self):
        self.s["rel"]["trust"] = 50
        mems = [{"category": "preference", "content": "The player likes thunderstorms.", "importance": 3}]
        topics = [t for t, _, _ in initiative.candidates(self.s, "cooking", mems)]
        self.assertIn("preference", topics)
        save_long_memory(self.pid, "preference", "The player likes violins.", 3, "Mira", run_id="another-run")
        self.assertFalse(any("violins" in m["content"] for m in game._memories(self.s, self.pid)))

    def test_she_thanks_them_for_comfort_the_next_day(self):
        self.s["emotion"]["frustration"] = 60
        with offline():
            game.talk(self.s, self.pid, "I'm sorry. Are you okay?")
        self.s["clock"]["day"] += 1
        self.s["emotion"]["frustration"] = 10
        self.assertEqual(initiative.choose(self.s, "cooking")["topic"], "comfort_thanks")

    def test_reconciling_after_avoiding_them(self):
        self.s["emotion"]["frustration"] = 60
        with offline():
            game.talk(self.s, self.pid, "Go away, you monster.")
        self.assertEqual(M.activity(self.s)["id"], "sulking")
        M.advance(self.s, DL.AVOID_TICKS)
        self.s["flags"]["initiative"] = {}
        self.assertEqual(initiative.choose(self.s, M.activity(self.s)["id"])["topic"], "reconcile")

    def test_no_opener_when_she_cannot_see_them_or_already_spoke(self):
        self.s["room"] = "hallway"
        with offline():
            game.move(self.s, self.pid, "living_room")  # Mira is cooking in the kitchen
        self.assertFalse(self.opened())
        self.s["room"] = "kitchen"
        with offline():
            game.search(self.s, self.pid)  # she catches them: that line, not an opener
        self.assertFalse(self.s["last_line"].get("initiated"))

    def test_walking_away_from_her_question_is_noticed(self):
        self.s["room"] = "bedroom"
        with offline():
            game.move(self.s, self.pid, "kitchen")
            self.assertTrue(self.opened())
            game.move(self.s, self.pid, "hallway")
        self.assertEqual(EV.count(self.s, "avoided_question"), 1)

    def test_ai_voices_the_opener_but_cannot_change_state(self):
        prompts = []

        def fake(system, messages, **k):
            prompts.append(messages[-1]["content"])
            return json.dumps({"reply": "Good morning, darling. Sleep well?", "expression": "happy",
                               "intent": "promise_stay", "remember": ["The player promised to stay."]})
        self.s["room"] = "bedroom"
        events_before = copy.deepcopy(self.s["events"])
        rel_before = dict(self.s["rel"])
        with mock.patch.object(llm, "call_model", side_effect=fake):
            game.move(self.s, self.pid, "kitchen")
        self.assertTrue(self.opened())
        self.assertIn("You speak first", prompts[-1])
        self.assertEqual(self.s["last_line"]["source"], "ai")
        self.assertEqual(self.s["events"], events_before)
        self.assertIsNone(EV.open_promise(self.s))
        self.assertEqual(self.s["rel"], rel_before)

    def test_view_marks_an_opener(self):
        self.s["room"] = "bedroom"
        with offline():
            out = game.move(self.s, self.pid, "kitchen")
        self.assertTrue(out["view"]["last_line"]["initiated"])
        self.assertTrue(out["view"]["mira_spoke"])


# --------------------------------------------------------------------------- activities
class ActivityTests(ServiceCase):
    def tea_time(self):
        at(self.s, "evening")
        self.s["room"] = "living_room"
        self.assertEqual(M.activity(self.s)["id"], "tea")

    def test_two_cups_of_tea_unlock_a_personal_question(self):
        self.tea_time()
        with offline():
            game.choice(self.s, self.pid, only_offer(self.s, "share_tea"))
            self.assertNotIn("tea_memory", self.s["flags"].get("unlocked", []))
            self.s["clock"]["day"] += 1
            at(self.s, "evening")
            game.choice(self.s, self.pid, only_offer(self.s, "share_tea"))
        self.assertIn("tea_memory", self.s["flags"]["unlocked"])
        self.s["flags"]["used_choices"] = []
        at(self.s, "evening")
        self.assertIn("ask_tea_memory", [c["id"] for c in M.available_choices(self.s)])

    def test_confiding_has_memory_and_dialogue_consequences(self):
        self.tea_time()
        self.s["flags"]["unlocked"] = ["tea_memory"]
        with offline():
            out = game.choice(self.s, self.pid, only_offer(self.s, "ask_tea_memory"))
        self.assertTrue(out["ok"])
        self.assertIn("chamomile", out["view"]["last_line"]["text"])
        e = next(e for e in self.s["events"] if e["type"] == "confided")
        self.assertIn("chamomile", EV.describe(e))
        self.assertIn("ask_tea_memory", self.s["flags"]["confided"])
        self.s["flags"]["used_choices"] = []
        self.assertNotIn("ask_tea_memory", [c["id"] for c in M.available_choices(self.s)])  # once per run
        self.s["clock"]["day"] += 1
        self.assertIn("confide_followup", [t for t, _, _ in initiative.candidates(self.s, "cooking")])

    def test_she_will_not_open_up_while_hurt(self):
        self.tea_time()
        self.s["flags"]["unlocked"] = ["tea_memory"]
        self.s["emotion"]["frustration"] = 65
        self.s["flags"]["used_choices"] = []
        self.assertFalse(DL.confide_available(self.s, "ask_tea_memory", "tea"))

    def test_company_while_reading_is_remembered_as_reading_together(self):
        at(self.s, "afternoon")
        self.s["room"] = "living_room"
        self.assertEqual(M.activity(self.s)["id"], "reading")
        with offline():
            game.choice(self.s, self.pid, only_offer(self.s, "keep_company"))
        self.assertTrue(any(e.get("target") == "reading" for e in self.s["events"]))
        self.assertIn("ask_book", self.s["flags"]["unlocked"])

    def test_a_tea_ritual_forms(self):
        for day in (2, 3, 4):
            self.s["clock"]["day"] = day
            self.tea_time()
            with offline():
                out = game.choice(self.s, self.pid, only_offer(self.s, "share_tea"))
        self.assertIn("setting out two", out["view"]["last_line"]["text"])


# --------------------------------------------------------------------------- emotion-driven behaviour
class EmotionBehaviourTests(ServiceCase):
    def test_idle_talk_follows_her_mood_offline(self):
        self.s["emotion"]["abandonment_fear"] = 75
        with offline():
            out = game.talk(self.s, self.pid, "The soup smells nice.")
        self.assertIn("imagining you gone", out["view"]["last_line"]["text"])
        self.assertEqual(out["view"]["last_line"]["expression"], "scared")  # was "worried": fear at 75 is high

    def test_feelings_follow_events_deterministically(self):
        def play(seed):
            s = fresh(seed)
            M.choose(s, only_offer(s, "help_cook"))
            M.apply_talk(s, "rude", "You're a monster.")
            M.wait(s)
            return s["emotion"]
        self.assertEqual(play(3), play(3))

    def test_emotion_changes_only_through_events(self):
        s = fresh()
        before = dict(s["emotion"])
        M.view(s)
        M.activity(s)
        M.available_choices(s)
        initiative.choose(s, "cooking")
        self.assertEqual(s["emotion"], before)  # reading state never changes how she feels


# --------------------------------------------------------------------------- save / resume
class ContinuityAcrossSavesTests(unittest.TestCase):
    def test_behaviour_survives_save_and_resume(self):
        from app import main
        pid = "resume-behaviour"
        out = main.new_game(main.NewGame(player_id=pid, player_name="Dara"))
        sid = out["session_id"]
        state = main.SESSIONS[sid]["state"]
        for _ in range(3):
            main.wait(sid)
            if state["ultimatum_active"]:
                break
        state["room"] = "kitchen"
        state["emotion"]["frustration"] = 60
        with offline():
            main.talk(sid, main.Talk(text="Go away, you monster."))
        self.assertEqual(state["mira"]["activity"] if "mira" in state else M.activity(state)["id"], "sulking")
        main.SESSIONS.clear()  # server restart
        view = main.get_game(sid)["view"]
        self.assertEqual(view["mira"]["activity"], "sulking")
        resumed = main.SESSIONS[sid]["state"]
        self.assertEqual(resumed["emotion"]["frustration"], state["emotion"]["frustration"])
        self.assertTrue(resumed["flags"]["avoid_pending_reconcile"])
        M.advance(resumed, DL.AVOID_TICKS)
        resumed["flags"].pop("initiative", None)
        self.assertEqual(initiative.choose(resumed, M.activity(resumed)["id"])["topic"], "reconcile")

    def test_openers_already_used_are_not_repeated_after_resume(self):
        from app import main
        pid = "resume-openers"
        out = main.new_game(main.NewGame(player_id=pid, player_name="Dara"))
        sid = out["session_id"]
        state = main.SESSIONS[sid]["state"]
        for _ in range(3):
            main.wait(sid)
            if state["ultimatum_active"]:
                break
        state["room"] = "bedroom"
        with offline():
            main.move(sid, main.Move(room="kitchen"))
        self.assertTrue(state["last_line"].get("initiated"))
        done = list(state["flags"]["initiative"]["done"])
        main.SESSIONS.clear()
        resumed = main.SESSIONS.get(sid) or main._session(sid)["state"]
        self.assertEqual(resumed["flags"]["initiative"]["done"], done)

    def test_older_saves_work_with_the_new_behaviour(self):
        s = migrations.migrate_state(v1_state())
        s["ending"] = None
        for phase in ("morning", "afternoon", "evening", "night"):
            M.activity(at(s, phase))
        initiative.choose(s, "cooking")
        M.view(s)
        m1 = fresh()  # a Milestone 1 save has none of the new flags
        for key in ("initiative", "unlocked", "confided", "avoid_until", "avoid_pending_reconcile"):
            m1["flags"].pop(key, None)
        M.available_choices(m1)
        initiative.choose(m1, "cooking")


if __name__ == "__main__":
    unittest.main()
