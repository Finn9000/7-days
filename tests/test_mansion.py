import unittest
from app import mansion as M
from app import knowledge as K


def start_day1(trust=40, affection=35, suspicion=15, obsession=25):
    s = M.new_game("Dara", seed=7)
    M.advance(s, M.TICKS_PER_PHASE)  # prologue dinner -> ultimatum
    s["rel"].update(trust=trust, affection=affection, suspicion=suspicion, obsession=obsession)
    return s


def set_phase(s, phase):
    s["clock"]["phase"], s["clock"]["tick"] = phase, 0


class TimeAndUltimatumTests(unittest.TestCase):
    def test_prologue_ends_with_ultimatum(self):
        s = M.new_game("Dara", seed=1)
        self.assertFalse(s["ultimatum_active"])
        M.advance(s, 3)
        self.assertTrue(s["ultimatum_active"])
        self.assertEqual((s["clock"]["day"], s["clock"]["phase"]), (1, "morning"))
        self.assertTrue(K.has_tag(s, "witnessed", "ultimatum"))

    def test_phases_and_days_advance(self):
        s = start_day1()
        M.advance(s, 3)
        self.assertEqual(s["clock"]["phase"], "afternoon")
        M.advance(s, 9)
        self.assertEqual((s["clock"]["day"], s["clock"]["phase"]), (2, "morning"))

    def test_sleeping_at_night_moves_to_next_morning(self):
        s = start_day1()
        set_phase(s, "night")
        M.wait(s)
        self.assertEqual((s["clock"]["day"], s["clock"]["phase"], s["room"]), (2, "morning", "bedroom"))


class ScheduleTests(unittest.TestCase):
    def test_low_trust_keeps_vigil_high_trust_sleeps(self):
        s = start_day1(trust=30)
        set_phase(s, "night")
        self.assertEqual(M.activity(s)["id"], "vigil")
        s["rel"]["trust"] = 60
        self.assertEqual(M.activity(s)["id"], "sleeping")

    def test_more_trust_creates_more_opportunities(self):
        low, high = start_day1(trust=40, affection=40), start_day1(trust=80, affection=70)
        for phase in ("afternoon", "evening"):
            set_phase(low, phase); set_phase(high, phase)
            self.assertGreater(M.activity(low)["attention"], M.activity(high)["attention"])

    def test_tea_makes_her_sleep_deeper(self):
        s = start_day1(trust=60)
        set_phase(s, "night")
        normal = M.activity(s)["attention"]
        s["flags"]["tea_day"] = s["clock"]["day"]
        self.assertLess(M.activity(s)["attention"], normal)


class ExplorationTests(unittest.TestCase):
    def test_locked_rooms_need_keys(self):
        s = start_day1()
        self.assertFalse(M.move(s, "storage_room")["ok"])
        s["inventory"].append("silver_key")
        set_phase(s, "afternoon")  # Mira is reading in the living room
        self.assertTrue(M.move(s, "storage_room")["ok"])

    def test_search_unseen_finds_item_then_mira_suspects(self):
        s = start_day1()
        set_phase(s, "afternoon")  # Mira reads in the living room
        M.move(s, "kitchen")
        r = M.search(s)
        self.assertTrue(r["ok"])
        self.assertIn("silver_key", s["inventory"])
        self.assertFalse(K.witnessed_today(s, "caught"))  # she did not see it
        set_phase(s, "night"); M.wait(s)  # next morning she cooks in the kitchen
        self.assertTrue(K.has_tag(s, "suspects", "tamper:kitchen"))

    def test_search_in_front_of_mira_is_witnessed_and_blocked(self):
        s = start_day1()
        M.move(s, "kitchen")  # morning: she is cooking here
        before = s["rel"]["suspicion"]
        r = M.search(s)
        self.assertFalse(r["ok"])
        self.assertNotIn("silver_key", s["inventory"])
        self.assertGreater(s["rel"]["suspicion"], before)
        self.assertTrue(K.witnessed_today(s, "caught:search"))

    def test_mira_blocks_forbidden_room_when_following(self):
        s = start_day1(suspicion=75)
        s["inventory"].append("silver_key")
        r = M.move(s, "storage_room")
        self.assertFalse(r["ok"])
        self.assertEqual(r["mira_event"], "forbidden_blocked")

    def test_ai_cannot_unlock_or_grant_items(self):
        s = start_day1()
        r = M.choose(s, "give_me_the_key")
        self.assertFalse(r["ok"])
        self.assertEqual(s["inventory"], [])


class EscapeTests(unittest.TestCase):
    def ready(self, trust=60):
        s = start_day1(trust=trust)
        s["inventory"] += ["bolt_cutters", "scratched_map"]
        s["room"] = "foyer"
        set_phase(s, "night")
        return s

    def test_cannot_escape_without_cutters(self):
        s = start_day1()
        s["room"] = "foyer"
        r = M.attempt_escape(s, roll=0.99)
        self.assertFalse(r["ok"])
        self.assertIsNone(s["ending"])

    def test_must_be_at_gate(self):
        s = self.ready()
        s["room"] = "bedroom"
        self.assertFalse(M.attempt_escape(s, roll=0.99)["ok"])

    def test_successful_escape_ending(self):
        s = self.ready()
        r = M.attempt_escape(s, roll=0.99)
        self.assertTrue(r["ok"])
        self.assertEqual(s["ending"]["type"], "escape")

    def test_caught_escape_penalties(self):
        s = self.ready(trust=60)
        before = dict(s["rel"])
        r = M.attempt_escape(s, roll=0.0)
        self.assertFalse(r["ok"])
        self.assertEqual(r["mira_event"], "caught_escaping")
        self.assertLessEqual(s["rel"]["trust"], before["trust"] - 25)
        self.assertGreater(s["rel"]["suspicion"], before["suspicion"])
        self.assertNotIn("bolt_cutters", s["inventory"])
        self.assertIn("bolt_cutters", s["room_items"]["basement"])
        self.assertIn("basement", r["message"].lower())  # the player is told where the cutters went
        self.assertTrue(K.has_tag(s, "witnessed", "caught:escape"))
        self.assertEqual(M.activity(s)["id"], "watching")

    def test_risk_lower_when_asleep_and_with_map(self):
        s = self.ready(trust=60)
        asleep = M.escape_outlook(s)["risk"]
        s["inventory"].append("ritual_diary")
        self.assertLess(M.escape_outlook(s)["risk"], asleep)
        s["rel"]["trust"] = 30  # vigil instead of sleep
        self.assertGreater(M.escape_outlook(s)["risk"], asleep)


class EndingTests(unittest.TestCase):
    def test_trust_zero_is_death(self):
        s = start_day1(trust=5)
        s["room"] = "foyer"; s["inventory"] += ["bolt_cutters", "scratched_map"]
        M.attempt_escape(s, roll=0.0)
        self.assertEqual(s["ending"]["key"], "failure_trust")

    def test_judgment_failure(self):
        s = start_day1(trust=50, affection=50)
        s["clock"]["day"] = 7; set_phase(s, "night")
        M.wait(s)
        self.assertEqual(s["ending"]["key"], "failure_judgment")

    def test_judgment_devotion(self):
        s = start_day1(trust=85, affection=85, obsession=40)
        s["clock"]["day"] = 7; set_phase(s, "night")
        M.wait(s)
        self.assertIsNone(s["ending"])
        self.assertTrue(s["awaiting_final"])
        self.assertEqual([c["id"] for c in M.available_choices(s)], ["stay_forever", "ask_leave"])
        # Regression: at the judgment Mira must be with the player, not shown asleep elsewhere.
        self.assertTrue(M.view(s)["mira"]["present"])
        M.choose(s, "stay_forever")
        self.assertEqual(s["ending"]["type"], "devotion")

    def test_leaving_with_high_obsession_fails(self):
        s = start_day1(trust=85, affection=85, obsession=90)
        s["clock"]["day"] = 7; set_phase(s, "night")
        M.wait(s)
        M.choose(s, "ask_leave")
        self.assertEqual(s["ending"]["key"], "failure_obsession")

    def test_leaving_with_blessing_escapes(self):
        s = start_day1(trust=85, affection=85, obsession=30)
        s["clock"]["day"] = 7; set_phase(s, "night")
        M.wait(s)
        M.choose(s, "ask_leave")
        self.assertEqual(s["ending"]["key"], "escape_blessing")

    def test_no_actions_after_ending(self):
        s = start_day1(trust=5)
        M.apply(s, "threat")
        self.assertTrue(s["ending"])
        self.assertFalse(M.move(s, "kitchen")["ok"])


class DialogueEffectTests(unittest.TestCase):
    def test_choice_must_be_offered(self):
        s = start_day1()
        M.move(s, "kitchen")
        ids = [c["id"] for c in M.available_choices(s)]
        self.assertIn("help_cook", ids)  # morning: cooking
        before = s["rel"]["trust"]
        self.assertTrue(M.choose(s, "help_cook")["ok"])
        self.assertGreater(s["rel"]["trust"], before)
        self.assertNotIn("help_cook", [c["id"] for c in M.available_choices(s)])

    def test_no_choices_when_mira_absent(self):
        s = start_day1()
        M.move(s, "hallway")
        self.assertEqual(M.available_choices(s), [])

    def test_lie_about_witnessed_search_is_detected(self):
        s = start_day1()
        M.move(s, "kitchen"); M.search(s)  # caught
        before = s["rel"]["trust"]
        r = M.apply_talk(s, "honest", "I wasn't searching anything!", denial=True)
        self.assertEqual(r["event"], "lie_detected")
        self.assertLess(s["rel"]["trust"], before)

    def test_invalid_intent_becomes_neutral(self):
        s = start_day1()
        before = dict(s["rel"])
        r = M.apply_talk(s, "escape_caught", "hello there")
        self.assertEqual(r["event"], "neutral")
        self.assertEqual(s["rel"], before)


if __name__ == "__main__":
    unittest.main()
