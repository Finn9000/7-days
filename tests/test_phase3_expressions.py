"""Phase 3, part A: Mira's face comes from one decision that reconciles her inner feeling, the emotion of the
line and what she has seen. Faces were audited from the artwork (emotion_map.FACES)."""
import os, tempfile, unittest
from unittest import mock

os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))
os.environ["PROVIDER"] = "mock"

from app import mansion as M, sprites as SP, emotion as E, emotion_map as EM, events as EV, mira_ai, assets as A
from tests.test_art_integration import start_day1, at, feel


def calm():
    s = start_day1(trust=60, affection=50, suspicion=10, obsession=20)
    feel(s, frustration=10, abandonment_fear=10, possessiveness=20, happiness=40, loneliness=30, calm=50)
    return s


class InventoryTests(unittest.TestCase):
    def test_every_expression_has_an_audited_entry_and_a_real_file(self):
        self.assertEqual(set(EM.FACES), set(SP.EXPRESSIONS))
        self.assertEqual(len(EM.FACES), 29)
        for face, (shows, means, level, use, avoid, fallback, delivery) in EM.FACES.items():
            self.assertTrue(A.exists(f"expression.{face}"), face)
            self.assertIn(level, EM.LEVELS)
            self.assertIn(fallback, EM.FACES, face)
            self.assertTrue(shows and means and use and avoid, face)
        self.assertEqual(SP.check(), [])

    def test_every_label_and_event_maps_to_real_faces(self):
        for label, (_, _, faces, _) in EM.LABELS.items():
            for f in faces:
                self.assertIn(f, EM.FACES, (label, f))
        for key, (label, level) in EM.EVENT_EMOTION.items():
            self.assertIn(label, EM.LABELS, key)
            self.assertIn(EM.face_for_key(calm(), key)[1], EM.FACES, key)

    def test_model_cannot_invent_expressions(self):
        s = calm()
        label, face = mira_ai.choose_face(s, "neutral", "devil_grin", "rapture")
        self.assertIn(face, EM.FACES)
        self.assertIn(label, EM.LABELS)


class SituationTests(unittest.TestCase):
    """The brief's table of situations, one by one."""
    def face(self, s, key):
        return EM.face_for_key(s, key)[1]

    def test_table(self):
        self.assertIn(self.face(calm(), "neutral"), ("neutral", "happy", "shy", "loving"))
        self.assertIn(self.face(calm(), "affectionate"), ("shy", "blushing_deeply"))
        self.assertIn(self.face(calm(), "keep_company"), ("loving",))
        self.assertIn(self.face(calm(), "curious"), ("curious",))
        self.assertIn(self.face(calm(), "apology"), ("shy", "loving"))
        self.assertIn(self.face(calm(), "refuse_stay"), ("disappointed", "cold", "sad"))
        self.assertIn(self.face(calm(), "promise_after_betrayal"), ("suspicious", "cold"))
        self.assertIn(self.face(calm(), "lie_detected"), ("suspicious", "angry"))
        self.assertIn(self.face(calm(), "threat"), ("angry", "threatening_01", "threatening_03"))
        self.assertTrue(self.face(calm(), "caught_escaping").startswith("threatening"))
        self.assertIn(self.face(calm(), "caught_escaping_promise"), ("disappointed", "cold", "possessive"))

    def test_repeated_escapes_make_her_possessive_or_obsessive(self):
        s = start_day1(trust=40, obsession=75)
        EV.record(s, "escape_caught", "witnessed")
        self.assertIn(self.face(s, "leave_after_escape"), ("possessive", "obsessive"))

    def test_high_obsession_and_rejection_is_possessive_not_unhinged(self):
        s = start_day1(trust=50, obsession=85)
        for key in ("refuse_stay", "rude", "ask_about_leaving"):
            self.assertEqual(self.face(s, key), "possessive", key)

    def test_horror_needs_context_not_just_obsession(self):
        s = start_day1(trust=50, obsession=90, suspicion=80)
        self.assertFalse(EM.dark_allowed(s))  # high numbers, but nothing she has witnessed
        self.assertEqual(EM.gate(s, "unhinged"), "possessive")
        EV.record(s, "escape_caught", "witnessed")
        self.assertTrue(EM.dark_allowed(s))  # an escape she caught earns it
        self.assertTrue(EM.dark_allowed(start_day1(trust=10)))  # trust gone

    def test_she_only_reacts_to_what_she_knows(self):
        s = start_day1(trust=50, obsession=80)
        EV.record(s, "tampering_suspected", "inferred")  # not a betrayal she saw
        self.assertFalse(EM.dark_allowed(s))


class DecisionTests(unittest.TestCase):
    def test_threatening_words_never_get_a_happy_face(self):
        s = calm()
        d = EM.decide(s, "neutral", "joy", "happy", "If you try that again, you'll regret it.", "ai")
        self.assertEqual(d["label"], "menace")
        self.assertNotIn(d["face"], EM.WARM_FACES)
        self.assertEqual(d["delivery"], EM.FACES[d["face"]][6])

    def test_examples_from_the_brief(self):
        d = EM.decide(calm(), "neutral", "neutral", "neutral", "You're home. I was beginning to worry.", "ai")
        self.assertEqual(d["label"], "caring")
        d = EM.decide(calm(), "neutral", "neutral", "neutral", "Why were you in the basement?", "ai")
        self.assertEqual((d["label"], d["face"], d["delivery"]), ("suspicion", "suspicious", "suspicious"))
        d = EM.decide(calm(), "neutral", "neutral", "neutral", "You promised you wouldn't leave me.", "ai")
        self.assertEqual((d["label"], d["face"], d["delivery"]), ("possessiveness", "possessive", "possessive"))

    def test_a_caring_line_from_a_suspicious_mira_stays_caring(self):
        s = start_day1(trust=50, suspicion=60)
        d = EM.decide(s, "neutral", "caring", "loving", "Are you alright? You look pale.", "ai")
        self.assertEqual(d["label"], "caring")
        self.assertEqual(d["face"], "loving")

    def test_negative_label_cannot_wear_a_warm_face(self):
        d = EM.decide(calm(), "rude", "sadness", "playful", "That was unkind.", "ai")
        self.assertNotIn(d["face"], EM.WARM_FACES)


class ContinuityTests(unittest.TestCase):
    def test_a_strong_reaction_lingers_then_fades(self):
        s = calm()
        first = EM.decide(s, "lie_detected", *EM.face_for_key(s, "lie_detected"))
        self.assertEqual(first["label"], "suspicion")
        faces = [EM.decide(s, "small_talk", "joy", "happy")["face"] for _ in range(5)]
        self.assertEqual(faces[:3], ["suspicious"] * 3)  # still wary for a few lines
        self.assertEqual(faces[3:], ["happy", "happy"])  # then her face recovers
        self.assertEqual(s["face_memory"], {})

    def test_kindness_speeds_recovery(self):
        s = calm()
        EM.decide(s, "lie_detected", *EM.face_for_key(s, "lie_detected"))
        EM.decide(s, "apology", *EM.face_for_key(s, "apology"))
        self.assertEqual(EM.decide(s, "small_talk", "joy", "happy")["face"], "suspicious")
        self.assertEqual(EM.decide(s, "small_talk", "joy", "happy")["face"], "happy")

    def test_an_ordinary_line_changes_her_face_not_her_feelings(self):
        s = calm()
        before = dict(E.ensure(s))
        EM.decide(s, "neutral", "amusement", "playful", "Ha, you're silly.", "ai")
        self.assertEqual(E.ensure(s), before)

    def test_escape_has_a_lasting_effect(self):
        s = start_day1(trust=40)
        EV.record(s, "escape_caught", "witnessed", react=False)
        E.react(s, "escape_caught")  # as mansion.apply does when she catches you at the gate
        self.assertGreaterEqual(E.ensure(s)["abandonment_fear"], 50)
        for _ in range(2):
            M.advance(s, M.TICKS_PER_PHASE)
        self.assertGreater(E.ensure(s)["abandonment_fear"], E.baseline(s["rel"])["abandonment_fear"])

    def test_old_saves_without_face_memory_still_work(self):
        s = calm()
        s.pop("face_memory", None)
        self.assertIn(EM.decide(s, "neutral", "neutral", "neutral")["face"], EM.FACES)


class PriorityTests(unittest.TestCase):
    def line(self, s, face):
        s["action"] = 5
        s["last_line"] = {"speaker": "Mira", "text": "...", "expression": face, "emotion": None, "action": 5}

    def test_held_activity_keeps_its_pose_while_she_talks(self):
        for phase, room, ids in (("morning", "kitchen", ("activity.prepare_cook",)),
                                 ("afternoon", "living_room", ("activity.reading",)),
                                 ("evening", "living_room", ("activity.tea", "activity.tea_sipping"))):
            s = at(start_day1(), phase, room)
            self.line(s, "loving")
            m = M.view(s)["stage"]["mira"]
            self.assertEqual(m["kind"], "activity", phase)
            self.assertIn(m["id"], ids)
            self.assertEqual(m["expression"], "loving")

    def test_a_shock_breaks_the_held_pose(self):
        s = at(start_day1(), "morning", "kitchen")
        self.line(s, "shocked")
        m = M.view(s)["stage"]["mira"]
        self.assertEqual((m["kind"], m["id"]), ("expression", "expression.shocked"))

    def test_no_face_sticks_after_the_line(self):
        s = at(start_day1(), "morning", "kitchen")
        self.line(s, "shocked")
        s["action"] = 7  # a later action: the line is stale
        self.assertEqual(M.view(s)["stage"]["mira"]["id"], "activity.prepare_cook")

    def test_sleeping_and_absent(self):
        s = at(start_day1(trust=70, affection=55), "afternoon", "living_room")
        self.line(s, "angry")
        self.assertEqual(M.view(s)["stage"]["mira"]["kind"], "asleep")
        s = at(start_day1(), "morning", "bedroom")
        self.assertIsNone(M.view(s)["stage"]["mira"])

    def test_scripted_scene_beats_dialogue(self):
        s = at(start_day1(), "morning", "kitchen")
        self.line(s, "neutral")
        s["last_line"]["scene"] = "cook_together"
        self.assertEqual(M.view(s)["stage"]["mira"]["kind"], "scene")


if __name__ == "__main__":
    unittest.main()


class Phase35ExpressionTests(unittest.TestCase):
    def test_she_hides_jealousy_behind_a_polite_face(self):
        s = calm()
        feel(s, jealousy=80)
        d = EM.decide(s, "kind", "joy", "happy", "How lovely of you.", "ai")
        self.assertTrue(d["masked"])
        self.assertEqual(d["label"], "joy")                    # her words stay warm
        self.assertNotIn(d["face"], ("happy", "playful"))       # her face doesn't beam
        self.assertEqual(d["feeling"], "jealousy")              # and her inner feeling is kept apart

    def test_genuine_affection_is_not_obsessive(self):
        s = start_day1(trust=70, affection=70, obsession=30)
        self.assertIn(EM.face_for(s, "love"), ("longing", "loving"))
        self.assertNotIn(EM.face_for(s, "love"), ("possessive", "obsessive"))

    def test_ordinary_talk_is_subtle_but_not_blank(self):
        s = start_day1(trust=60, affection=65, suspicion=10)
        feel(s, curiosity=40)
        self.assertEqual(EM.face_for(s, "neutral"), "shy")
        feel(s, curiosity=70)
        self.assertEqual(EM.face_for(s, "neutral"), "curious")

    def test_positive_emotions_do_not_share_one_face(self):
        s = calm()
        faces = {EM.face_for(s, l, "low") for l in ("admiration", "amusement", "caring", "gratitude", "joy", "love",
                                                    "excitement", "desire", "relief")}
        self.assertGreaterEqual(len(faces), 4)

    def test_strong_events_get_strong_faces(self):
        s = calm()
        self.assertIn(EM.FACES[EM.face_for_key(s, "caught_escaping")[1]][2], ("high",))
        self.assertEqual(EM.FACES[EM.face_for_key(s, "small_talk")[1]][2] in ("low", "medium", "high"), True)

    def test_conversation_lines_have_emotions(self):
        for key in EM.EVENT_EMOTION:
            if key.startswith("convo_"):
                self.assertIn(EM.face_for_key(calm(), key)[1], EM.FACES, key)


class Phase35Consistency(unittest.TestCase):
    def test_no_suspicious_face_on_proud_words_without_a_reason(self):
        s = calm()
        d = EM.decide(s, "curious", "pride", "suspicious", "Every petal bears my touch, darling.", "ai")
        self.assertNotIn(d["face"], EM.WARY_FACES)

    def test_suspicion_still_allows_a_wary_face(self):
        s = calm()
        s["rel"]["suspicion"] = 70
        d = EM.decide(s, "curious", "curiosity", "suspicious", "And where were you this morning?", "ai")
        self.assertEqual(d["face"], "suspicious")
