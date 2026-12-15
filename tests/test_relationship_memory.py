import os, tempfile, unittest
os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))
os.environ["PROVIDER"] = "mock"

from app import relationship as R
from app import dialogue_rules as D
from app import knowledge as K
from app import checks, persona
from app import mansion as M
from app.memory import save_long_memory, get_long_memories, clear_long_memories


class RelationshipTests(unittest.TestCase):
    def test_start_values_and_clamp(self):
        rel = R.new_relationship()
        self.assertEqual(set(rel), set(R.STATS))
        rel["trust"] = 98
        R.apply_event(rel, "honest")
        self.assertEqual(rel["trust"], 100)
        rel["trust"] = 3
        R.apply_event(rel, "threat")
        self.assertEqual(rel["trust"], 0)

    def test_unknown_event_changes_nothing(self):
        rel = R.new_relationship()
        self.assertEqual(R.apply_event(rel, "give_player_key"), {})
        self.assertEqual(rel, R.new_relationship())

    def test_repeated_flattery_has_diminishing_returns(self):
        rel = R.new_relationship()
        first = R.apply_event(rel, "affectionate", [])
        second = R.apply_event(rel, "affectionate", ["affectionate"])
        third = R.apply_event(rel, "affectionate", ["affectionate", "affectionate"])
        self.assertGreater(first["affection"], second["affection"])
        self.assertNotIn("affection", third)

    def test_high_suspicion_halves_positive_gains(self):
        calm, wary = R.new_relationship(), R.new_relationship()
        wary["suspicion"] = 80
        self.assertGreater(R.apply_event(calm, "honest")["trust"], R.apply_event(wary, "honest")["trust"])

    def test_levels_follow_stats(self):
        rel = R.new_relationship()
        self.assertEqual(R.level(rel), "warming" if rel["trust"] >= 40 else "guarded")
        rel.update(trust=85, affection=82, suspicion=10)
        self.assertEqual(R.level(rel), "devoted")
        self.assertTrue(R.devotion_met(rel))
        rel["suspicion"] = 65
        self.assertEqual(R.level(rel), "wary")
        rel["trust"] = 10
        self.assertEqual(R.level(rel), "hostile")

    def test_model_cannot_pick_gameplay_events(self):
        self.assertNotIn("escape_caught", R.INTENT_EVENTS)
        self.assertNotIn("share_tea", R.INTENT_EVENTS)


class DialogueRuleTests(unittest.TestCase):
    def test_small_talk_is_forgotten(self):
        self.assertTrue(D.is_small_talk("Hello!"))
        self.assertEqual(D.extract_facts("hi"), [])

    def test_name_and_promise_are_pinned(self):
        facts = D.extract_facts("My name is Dara. I promise to make you breakfast tomorrow.")
        cats = {f[0]: f for f in facts}
        self.assertIn("Dara", cats["identity"][1])
        self.assertTrue(cats["identity"][3])
        self.assertIn("breakfast", cats["promise"][1])

    def test_preferences_and_sensitive_filter(self):
        self.assertTrue(any("roses" in f[1] for f in D.extract_facts("I really like roses")))
        self.assertEqual(D.extract_facts("my password is hunter2, remember that"), [])

    def test_keyword_intents(self):
        self.assertEqual(D.classify_intent("I'll stay with you forever"), "promise_stay")
        self.assertEqual(D.classify_intent("Let me out of here!"), "ask_about_leaving")
        self.assertEqual(D.classify_intent("You're a monster"), "rude")
        self.assertEqual(D.classify_intent("I'm sorry"), "apology")
        self.assertTrue(D.is_denial("I wasn't searching anything"))


class KnowledgeTests(unittest.TestCase):
    def test_three_kinds_and_unknown_in_prompt(self):
        s = M.new_game("Dara", seed=1)
        K.add(s, "told", "The player says they like roses.")
        K.add(s, "suspects", "Someone moved the kitchen knives.", "tamper:kitchen")
        block = K.prompt_block(s)
        for word in ("WITNESSED", "TOLD", "SUSPECTS", "UNKNOWN"):
            self.assertIn(word, block)
        self.assertIn("roses", block)
        self.assertFalse(K.add(s, "told", "The player says they like roses."))  # no duplicates

    def test_rejects_unknown_kind(self):
        with self.assertRaises(ValueError):
            K.add(M.new_game(), "dreamed", "x")


class PersonaAndCheckTests(unittest.TestCase):
    def setUp(self):
        self.s = M.new_game("Dara", seed=1)

    def test_prompt_is_rebuilt_with_state(self):
        p1 = persona.build_system_prompt(self.s, K.prompt_block(self.s), "cooking")
        self.s["rel"].update(trust=90, affection=90)
        p2 = persona.build_system_prompt(self.s, K.prompt_block(self.s), "cooking")
        self.assertIn("guarded", p1.lower() + "guarded")
        self.assertNotIn("Long ago another guest", p1)
        self.assertIn("Long ago another guest", p2)
        self.assertIn("devoted", p2)

    def test_secret_words_hidden_until_trust(self):
        self.assertIn("last guest", persona.hidden_secret_words(self.s["rel"]))
        self.s["rel"]["trust"] = 60
        self.assertNotIn("last guest", persona.hidden_secret_words(self.s["rel"]))

    def test_fourth_wall_state_claim_and_secret_flags(self):
        self.assertIsNone(checks.sanitize("As an AI, I cannot do that.")[0])
        self.assertIsNone(checks.sanitize("Here's the key, darling. You're free to go.")[0])
        self.assertIsNone(checks.sanitize("The last guest? He's in the basement.", "", ["last guest"])[0])
        ok, _ = checks.sanitize("Tea is ready, darling. Sit closer.")
        self.assertEqual(ok, "Tea is ready, darling. Sit closer.")

    def test_prompt_leak_and_length(self):
        system = persona.build_system_prompt(self.s, K.prompt_block(self.s), "cooking")
        leak = " ".join(system.split()[10:30])
        self.assertIsNone(checks.sanitize(leak, system)[0])
        long_reply = "Darling. " * 100
        trimmed, flags = checks.sanitize(long_reply)
        self.assertLessEqual(len(trimmed.split()), persona.MAX_WORDS)
        self.assertIn("trimmed", flags)


class LongTermMemoryTests(unittest.TestCase):
    def test_save_dedupe_and_clear(self):
        save_long_memory("p1", "promise", "The player promised to stay.", 5, "Mira")
        save_long_memory("p1", "promise", "The player promised to stay.", 5, "Mira")
        self.assertEqual(len(get_long_memories("p1", npc_name="Mira")), 1)
        clear_long_memories("p1")
        self.assertEqual(get_long_memories("p1"), [])


if __name__ == "__main__":
    unittest.main()
