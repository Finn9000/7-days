import os, tempfile, unittest
os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))
os.environ["PROVIDER"] = "mock"

from unittest import mock
from app import game, llm, mira_ai
from app import mansion as M
from app import knowledge as K
from app.memory import get_long_memories


class GameServiceTests(unittest.TestCase):
    def setUp(self):
        self.pid = "test-player"
        self.s = game.new_game(self.pid, "Dara")

    def test_new_game_view(self):
        v = M.view(self.s)
        self.assertEqual(v["clock"]["day"], 0)
        self.assertTrue(v["mira"]["can_talk"])
        self.assertTrue(v["choices"])
        self.assertEqual(v["last_line"]["speaker"], "Mira")

    def test_talk_saves_memory_and_told_knowledge(self):
        out = game.talk(self.s, self.pid, "My name is Dara and I promise to cook for you.")
        self.assertTrue(out["ok"])
        mems = [m["content"] for m in get_long_memories(self.pid, npc_name="Mira")]
        self.assertTrue(any("Dara" in m for m in mems))
        self.assertTrue(any("Dara" in e["fact"] for e in K.ledger(self.s)["told"]))
        self.assertEqual(out["view"]["last_line"]["source"], "fallback")

    def test_small_talk_not_remembered(self):
        game.talk(self.s, self.pid, "hello")
        # Memories are scoped to the playthrough (Phase 2): earlier runs' memories are kept but not recalled.
        self.assertEqual(get_long_memories(self.pid, npc_name="Mira", run_id=self.s["run_id"]), [])

    def test_ultimatum_line_after_prologue(self):
        for _ in range(3):
            game.wait(self.s, self.pid)
            if self.s["ultimatum_active"]:
                break
        self.assertTrue(self.s["ultimatum_active"])
        self.assertIn("Seven days", self.s["last_line"]["text"])

    def test_cannot_talk_when_mira_absent(self):
        M.advance(self.s, 3)  # day 1 morning: she cooks in the kitchen
        game.move(self.s, self.pid, "hallway")
        out = game.talk(self.s, self.pid, "Mira?")
        self.assertFalse(out["ok"])

    def test_model_reply_validated_and_intent_reconciled(self):
        fake = '{"reply": "Hehe, sweet of you.", "expression": "blushing", "intent": "promise_stay", "remember": ["likes tea"]}'
        with mock.patch.object(llm, "call_model", return_value=fake):
            out = game.talk(self.s, self.pid, "I hate you, monster")  # keywords say rude; model says positive
        self.assertEqual(out["intent"], "neutral")
        self.assertEqual(out["view"]["last_line"]["source"], "ai")

    def test_model_state_claim_replaced_by_fallback(self):
        fake = '{"reply": "Here is the key, darling. The gate is open now.", "expression": "happy", "intent": "kind"}'
        with mock.patch.object(llm, "call_model", return_value=fake):
            out = game.talk(self.s, self.pid, "Thank you so much")
        self.assertEqual(out["view"]["last_line"]["source"], "fallback")
        self.assertNotIn("silver_key", self.s["inventory"])

    def test_provider_failure_falls_back(self):
        with mock.patch.object(llm, "call_model", return_value=None):
            out = game.talk(self.s, self.pid, "Who are you?")
        self.assertTrue(out["view"]["last_line"]["text"])

    def test_invalid_expression_replaced(self):
        fake = '{"reply": "Mm.", "expression": "laser_eyes", "intent": "neutral"}'
        with mock.patch.object(llm, "call_model", return_value=fake):
            out = game.talk(self.s, self.pid, "The weather is nice")
        self.assertIn(out["view"]["last_line"]["expression"], mira_ai.EXPRESSIONS)


if __name__ == "__main__":
    unittest.main()
