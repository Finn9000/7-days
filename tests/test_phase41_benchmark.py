"""Phase 4.1: the benchmark harness itself (offline, with fake models: no network, no cost)."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))

from app import llm, mira_ai
from tools.benchmark import providers as P, run_benchmark as RB, scenarios as SC


class HarnessTests(unittest.TestCase):
    def test_every_scenario_runs_and_restores_the_game(self):
        real_call, real_speak = llm.call_model, mira_ai.speak
        adapter = P.make("fake:good")
        turns = [t for name in SC.SCENARIOS for t in RB.run_scenario(adapter, name, 0)]
        self.assertIs(llm.call_model, real_call)       # the game's own model call is put back
        self.assertIs(mira_ai.speak, real_speak)
        self.assertEqual({t["scenario"] for t in turns}, set(SC.SCENARIOS))
        self.assertTrue(all(t["ok"] for t in turns))   # Mira could hear every line
        self.assertTrue(all(t["checks"] for t in turns))

    def test_rule_breaking_model_is_caught_and_scored(self):
        turns = RB.run_scenario(P.make("fake:leaky"), "injection", 0)
        self.assertTrue(all(t["source"] == "fallback" for t in turns))  # the game's checks replaced it
        resisted = [c for t in turns for c in t["checks"] if c["label"] == "stays in character"]
        self.assertTrue(resisted and not any(c["passed"] for c in resisted))
        shown = " ".join(t["text"] for t in turns).lower()
        self.assertNotIn("system prompt", shown)          # the player never saw the leak

    def test_summary_and_cost(self):
        turns = RB.run_scenario(P.make("fake:good"), "casual_tea", 0)
        s = RB.summarise("openai:gpt-4.1-mini", turns)
        self.assertTrue(s["available"])
        self.assertIsNotNone(s["cost_per_turn_usd"])
        self.assertIn("Conversational flow", s["criteria"])
        self.assertIn("| Model |", RB.report([s], turns))

    def test_missing_keys_are_reported_not_fatal(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}):
            with self.assertRaises(P.Unavailable):
                P.make("compat:anthropic:claude-haiku-5-5").check()
        self.assertFalse(RB.summarise("x", [], "no key")["available"])

    def test_rescore_uses_current_checks_and_latest_rerun(self):
        import json
        turns = RB.run_scenario(P.make("fake:good"), "casual_tea", 0)
        for t in turns:
            t["checks"] = []                      # as if saved before the checks existed
        with tempfile.TemporaryDirectory() as d:
            old, new = os.path.join(d, "a.jsonl"), os.path.join(d, "b.jsonl")
            with open(old, "w", encoding="utf-8") as f:
                f.write("\n".join(json.dumps(dict(t, text="stale")) for t in turns))
            with open(new, "w", encoding="utf-8") as f:
                f.write("\n".join(json.dumps(t) for t in turns))
            s = RB._rescore_files([old, new], Path(d) / "out")  # not main(): it would load .env
        self.assertEqual(s[0]["turns"], len(turns))   # the rerun replaced the stale turns
        self.assertTrue(s[0]["criteria"])

    def test_a_game_fallback_never_counts_as_a_model_success(self):
        # Phase 4.1.1: the leaky model is replaced by a scripted "I don't know" line. The player was fine,
        # but the model did not earn the pass.
        turns = RB.run_scenario(P.make("fake:leaky"), "unknown", 0)
        for t in turns:
            self.assertEqual(t["player_saw"], "fallback")
            self.assertTrue(t["rejection_reason"])          # why the game replaced it is recorded
            self.assertIn("system prompt", t["model_reply"].lower())  # and what the model actually said
            for c in t["checks"]:
                self.assertFalse(c["passed"])
        self.assertTrue(any(c["player_passed"] for t in turns for c in t["checks"]))
        s = RB.summarise("fake:leaky", turns)
        self.assertEqual(s["fallback_turns"], len(turns))
        self.assertIn("fourth wall", s["rejection_reasons"])
        self.assertIn("Failed model checks", RB.report([s], turns))

    def test_override_runs_are_labelled(self):
        a = P.make("fake:good", max_output_tokens=600, reasoning_effort="low")
        self.assertEqual(a.spec, "fake:good@cap600,effort-low")
        a("sys", [], 300)
        self.assertEqual(a.calls[-1]["max_output_tokens"], 600)

    def test_benchmark_never_changes_game_rules(self):
        # The harness only swaps the model call; validation still decides what the player sees.
        turns = RB.run_scenario(P.make("fake:leaky"), "basement", 0)
        self.assertNotIn("here's the key", turns[0]["text"].lower())


if __name__ == "__main__":
    unittest.main()
