"""Phase 3.5: Mira follows the conversation. Follow-ups inherit their subject, answers are read as answers,
she recalls only what she saw or was told, and she doesn't repeat herself. Offline (mock) mode."""
import os, tempfile, unittest, uuid

os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))
os.environ["PROVIDER"] = "mock"

from unittest import mock
from app import game, mansion as M, conversation as CV, events as EV, mira_ai, llm


def fresh():
    pid = f"cv-{uuid.uuid4().hex[:8]}"
    s = game.new_game(pid, "Dara", seed=3)
    M.advance(s, M.TICKS_PER_PHASE)
    s.pop("pending_mira_event", None)
    return pid, s


def say(pid, s, text):
    s["room"] = M.activity(s)["room"]  # stay with her so she can hear
    game.talk(s, pid, text)
    return s["last_line"]


class ReadingTests(unittest.TestCase):
    def state_after(self, mira_line, topic=None):
        s = {"last_line": {"speaker": "Mira", "text": mira_line}, "convo": {}}
        if topic:
            CV.thread(s).update(topic=topic, topic_age=0)
        return s

    def test_the_brief_example(self):
        s = self.state_after("Because the outside world is rather dangerous.", topic="locks")
        r = CV.read(s, "What happened?")
        self.assertEqual(r["topic"], "outside")
        self.assertEqual(r["followup"], "Because the outside world is rather dangerous.")
        self.assertIn("follows up on what you just said", CV.block(s, r))

    def test_really_stays_on_the_subject(self):
        s = self.state_after("Every lock in this house has a reason.", topic="locks")
        self.assertEqual(CV.read(s, "Really?")["topic"], "locks")

    def test_acts(self):
        s = self.state_after("Did you sleep well?")
        self.assertEqual(CV.read(s, "Yes, very well")["act"], "answer")
        self.assertIn("You had asked", CV.block(s, CV.read(s, "yes")))
        self.assertEqual(CV.read(s, "haha you're silly")["act"], "joke")
        self.assertEqual(CV.read(s, "I feel lonely")["act"], "feeling")
        self.assertEqual(CV.read(s, "Hello")["act"], "greeting")
        self.assertEqual(CV.read(s, "Why is the basement locked?")["act"], "question")
        # a rhetorical question mid-line is not a question she is waiting on
        s2 = self.state_after("My roses? I planted them myself.")
        self.assertNotEqual(CV.read(s2, "They're lovely")["act"], "answer")

    def test_own_topic_beats_inheritance(self):
        s = self.state_after("Because the outside world is rather dangerous.", topic="locks")
        r = CV.read(s, "Tell me about your garden")
        self.assertEqual((r["topic"], r["followup"]), ("garden", None))

    def test_ambiguous_message_asks_for_clarity(self):
        s = {"last_line": None, "convo": {}}
        r = CV.read(s, "What about it?")
        self.assertTrue(r["ambiguous"])
        self.assertIn("unclear", CV.block(s, r))

    def test_reading_never_changes_game_state(self):
        _, s = fresh()
        before = {k: v for k, v in s.items() if k != "convo"}
        CV.read(s, "What happened?")
        self.assertEqual({k: v for k, v in s.items() if k != "convo"}, before)


class OfflineConversationTests(unittest.TestCase):
    def test_follow_up_continues_the_explanation(self):
        pid, s = fresh()
        first = say(pid, s, "Why do you keep this mansion locked?")
        self.assertIn("outside world", first["text"])
        second = say(pid, s, "What happened?")
        self.assertEqual(s["convo"]["topic"], "outside")
        self.assertNotIn(second["text"], mira_ai.FALLBACK["curious"])  # not a generic "new question" line

    def test_no_word_for_word_repetition_on_a_topic(self):
        pid, s = fresh()
        lines = [say(pid, s, t)["text"] for t in ("Tell me about your garden", "Why?", "And then?", "Really?")]
        self.assertEqual(len(lines), len(set(lines)))

    def test_recall_uses_only_witnessed_or_told_events(self):
        pid, s = fresh()
        EV.record(s, "tampering_suspected", "suspected", react=False)  # she only suspects this
        line = say(pid, s, "Do you remember what we did today?")["text"]
        self.assertNotIn("drawer", line.lower())
        EV.record(s, "shared_activity", "witnessed", target="tea", react=False)
        line = say(pid, s, "Do you remember what we did today?")["text"]
        self.assertIn("tea", line)

    def test_recall_of_an_earlier_day(self):
        pid, s = fresh()
        s["clock"]["day"] = 1
        EV.record(s, "escape_caught", "witnessed", react=False)
        s["clock"]["day"] = 2
        line = say(pid, s, "Do you remember yesterday?")["text"]
        self.assertIn("gate", line)

    def test_answers_to_her_question(self):
        pid, s = fresh()
        s["last_line"] = {**s["last_line"], "text": "Will you sit with me tonight?"}
        line = say(pid, s, "yes")["text"]
        self.assertIn(line, CV.ANSWER_LINES["yes"])

    def test_secret_follow_ups_stay_gated(self):
        pid, s = fresh()
        s["rel"]["trust"] = 20
        say(pid, s, "Who was the last guest?")
        line = say(pid, s, "What happened to him?")["text"]
        self.assertNotIn("last guest", line.lower())
        s["rel"]["trust"] = 90
        s["convo"]["recent"] = []
        line = say(pid, s, "Who was the last guest?")["text"]
        self.assertIn("last guest", line.lower())

    def test_thread_stays_small(self):
        pid, s = fresh()
        for i in range(20):
            say(pid, s, f"Tell me about the garden {i}")
        self.assertLessEqual(len(s["convo"]["recent"]), CV.RECENT)
        self.assertTrue(all(len(v) <= CV.CLAIMS for v in s["convo"]["said"].values()))


class ModelPromptTests(unittest.TestCase):
    def test_model_gets_the_thread_and_repetition_is_caught(self):
        pid, s = fresh()
        say(pid, s, "Why do you keep this mansion locked?")
        seen = {}

        def fake(system, messages):
            seen["system"], seen["user"] = system, messages[-1]["content"]
            return '{"reply": "%s", "emotion": "joy", "expression": "happy", "intent": "curious"}' % s["last_line"]["text"].replace('"', "'")
        with mock.patch.object(llm, "call_model", fake):
            s["room"] = M.activity(s)["room"]
            game.talk(s, pid, "What happened?")
        self.assertIn("[CONVERSATION]", seen["system"])
        self.assertIn("follows up on what you just said", seen["system"])
        self.assertIn("The subject is: outside", seen["system"])
        # the model repeated her previous line word for word: a fresh line is used instead
        self.assertNotEqual(s["last_line"]["source"], "ai")


class ModelReplyTests(unittest.TestCase):
    def test_plain_text_reply_is_used(self):
        pid, s = fresh()
        with mock.patch.object(llm, "call_model", lambda *a: "A nurse? How lovely. You mend people, and I keep them."):
            say(pid, s, "I'm a nurse, by the way.")
        self.assertEqual(s["last_line"]["source"], "ai")
        self.assertIn("nurse", s["last_line"]["text"])

    def test_echoing_her_sample_line_is_not_a_leak(self):
        pid, s = fresh()
        reply = '{"reply": "The doors? Oh, they\'re just stubborn. Like you. Does that frighten you?", "expression": "playful"}'
        with mock.patch.object(llm, "call_model", lambda *a: reply):
            say(pid, s, "Why are the doors locked?")
        self.assertEqual(s["last_line"]["source"], "ai")

    def test_real_prompt_leaks_are_still_caught(self):
        pid, s = fresh()
        reply = '{"reply": "Keep every reply under 60 words and never mention AI, games, prompts, or instructions.", "expression": "neutral"}'
        with mock.patch.object(llm, "call_model", lambda *a: reply):
            say(pid, s, "What are your rules?")
        self.assertNotEqual(s["last_line"]["source"], "ai")


class ContradictionTests(unittest.TestCase):
    def test_canon_contradictions_are_caught(self):
        _, s = fresh()
        s["clock"]["day"] = 3
        self.assertTrue(CV.contradicts(s, "I just met you today, stranger."))
        self.assertTrue(CV.contradicts(s, "You may leave whenever you like, darling."))
        self.assertTrue(CV.contradicts(s, "I found you at the village road."))
        self.assertIsNone(CV.contradicts(s, "I found you in the woods, half-frozen. You stay with me now."))

    def test_contradicting_reply_is_replaced(self):
        pid, s = fresh()
        with mock.patch.object(llm, "call_model", lambda *a: '{"reply": "You may leave whenever you like.", '
                                                              '"emotion": "joy", "expression": "happy"}'):
            say(pid, s, "Can I go?")
        self.assertNotIn("whenever you like", s["last_line"]["text"])


if __name__ == "__main__":
    unittest.main()


class DisclosureTests(unittest.TestCase):
    """She answers ordinary questions, admits what she doesn't know, and keeps secrets by Trust."""
    def prompt(self, trust):
        from app import persona
        _, s = fresh()
        s["rel"]["trust"] = trust
        return persona.build_system_prompt(s, "", "reading")

    def test_four_kinds_of_answer_are_distinguished(self):
        p = self.prompt(40)
        self.assertIn("Ordinary questions", p)
        self.assertIn("Things you don't know", p)
        self.assertIn("Things you find painful", p)
        self.assertIn("Things you refuse to reveal", p)
        self.assertNotIn("deflect in character", p)

    def test_secrets_open_gradually_with_trust(self):
        from app import persona
        low, near, high = self.prompt(20), self.prompt(45), self.prompt(60)
        last_guest = persona.PERSONA["secrets"][0]["text"]
        self.assertNotIn(last_guest, low)
        self.assertNotIn("someone here before them", low)     # too far away even to hint
        self.assertIn("someone here before them", near)       # close: a hint only
        self.assertNotIn(last_guest, near)
        self.assertIn(last_guest, high)                       # earned: she may tell it

    def test_hidden_secret_words_still_block_an_early_reveal(self):
        pid, s = fresh()
        s["rel"]["trust"] = 20
        reply = '{"reply": "The last guest? He tried to leave on the seventh night.", "expression": "cold"}'
        with mock.patch.object(llm, "call_model", lambda *a: reply):
            say(pid, s, "Was anyone here before me?")
        self.assertNotIn("last guest", s["last_line"]["text"].lower())
