"""Phase 4.1.2: reliable reading of the model's reply.

Good words are no longer thrown away because an optional field is malformed, and nothing recovered skips the
safety checks. Structured output (strict JSON Schema) is requested only from models known to support it.
Offline: model output and the OpenAI client are mocked.
"""
import json
import os
import tempfile
import unittest
import uuid

os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))
os.environ["PROVIDER"] = "mock"

from unittest import mock

from app import game, llm, mansion as M, mira_ai, mira_output as MO, sprites as SP
from app import relationship as R, emotion_map as EM
from app.memory import init_db

init_db()

GOOD = ('{"reply": "Tea is ready, darling. Sit with me by the fire.", "emotion": "caring", '
        '"expression": "shy", "intent": "kind", "remember": ["The player is a nurse."]}')


def fresh(**rel):
    pid = f"r412-{uuid.uuid4().hex[:8]}"
    s = game.new_game(pid, "Dara", seed=3)
    M.advance(s, M.TICKS_PER_PHASE)
    s.pop("pending_mira_event", None)
    s["clock"].update(day=1, phase="evening", tick=0)
    s["rel"].update(rel)
    s["action"] = 3
    return pid, s


def speak(raw, text="Thank you for the tea.", **rel):
    """One player line; the model answers raw. Returns (what speak returned, the state)."""
    pid, s = fresh(**rel)
    s["room"] = M.mira_room(s)
    seen = {}
    real = mira_ai.speak

    def spy(*a, **k):
        seen["said"] = real(*a, **k)
        return seen["said"]

    with mock.patch.object(llm, "call_model", lambda *a, **k: raw), mock.patch.object(mira_ai, "speak", spy):
        game.talk(s, pid, text)
    return seen["said"], s


# --------------------------------------------------------------------------- reading the output
class ReadTests(unittest.TestCase):
    def test_1_valid_structured_reply(self):
        f, status, ignored = MO.read(GOOD)
        self.assertEqual(status, "json")
        self.assertEqual((f["emotion"], f["expression"], f["intent"]), ("caring", "shy", "kind"))
        self.assertEqual(f["remember"], ["The player is a nurse."])
        self.assertEqual(ignored, [])

    def test_2_malformed_remember_keeps_the_words(self):
        raw = ('{"reply": "Of course, darling. I remember our conversation.", "emotion": "caring", '
               '"remember": [{"I am a nurse"}]}')
        f, status, _ = MO.read(raw)
        self.assertEqual(status, "repaired")
        self.assertEqual(f["reply"], "Of course, darling. I remember our conversation.")
        self.assertEqual(f["remember"], [])          # malformed memory: absent, never stored
        self.assertEqual(f["emotion"], "caring")     # well-formed metadata alongside it is still used

    def test_3_missing_emotion_is_simply_absent(self):
        f, status, _ = MO.read('{"reply": "Tea is ready, darling. Sit with me.", "expression": "shy"}')
        self.assertEqual((status, f["emotion"], f["expression"]), ("json", None, "shy"))

    def test_4_invalid_expression_is_dropped(self):
        f, _, _ = MO.read('{"reply": "Tea is ready, darling. Sit.", "expression": "evil_grin"}')
        self.assertIsNone(f["expression"])

    def test_5_invalid_intent_is_dropped(self):
        f, _, _ = MO.read('{"reply": "Tea is ready, darling. Sit.", "intent": "give_key"}')
        self.assertIsNone(f["intent"])

    def test_6_and_7_missing_or_empty_reply_is_unusable(self):
        for raw in ('{"emotion": "joy", "expression": "happy"}', '{"reply": "", "emotion": "joy"}',
                    '{"reply": "   "}', '{"reply": ["not", "a", "string"]}'):
            self.assertEqual(MO.read(raw)[1], "none", raw)

    def test_8_prose_followed_by_json_metadata(self):
        raw = ('Not in centuries, darling. The house has been terribly quiet. '
               '{"emotion":"caring","expression":"sad","intent":"curious","remember":[]}')
        f, status, _ = MO.read(raw)
        self.assertEqual(status, "prose+json")
        self.assertEqual(f["reply"], "Not in centuries, darling. The house has been terribly quiet.")
        self.assertEqual(f["expression"], "sad")

    def test_8b_prose_then_metadata_without_its_opening_brace(self):
        # Seen from gpt-6-luna with reasoning off: the words, then the fields with no "{".
        raw = ('No, darling. I told you I found you collapsed in the woods. I carried you here myself. '
               '"emotion":"confusion","expression":"curious","intent":"honest","remember":[] }')
        f, status, _ = MO.read(raw)
        self.assertEqual(status, "repaired")
        self.assertEqual(f["reply"], "No, darling. I told you I found you collapsed in the woods. I carried you here myself.")
        self.assertEqual((f["emotion"], f["intent"]), ("confusion", "honest"))
        raw2 = 'Isn\'t that a gentler occupation?","emotion":"caring","expression":"shy","remember":[]}'
        self.assertEqual(MO.read("Work can wait, darling. " + raw2)[0]["reply"],
                         "Work can wait, darling. Isn't that a gentler occupation?")

    def test_9_truncated_json_with_a_complete_reply(self):
        f, status, _ = MO.read('{"reply":"Tea is ready, darling. Sit with me.","emotion":"jo')
        self.assertEqual((status, f["reply"], f["emotion"]), ("repaired", "Tea is ready, darling. Sit with me.", None))

    def test_9b_escaped_quotes_are_unescaped_not_evaluated(self):
        f, _, _ = MO.read('{"reply":"She said \\"stay\\", darling. So stay.","remember":[{"x"}]}')
        self.assertEqual(f["reply"], 'She said "stay", darling. So stay.')

    def test_10_reply_cut_off_mid_string_is_unrecoverable(self):
        self.assertEqual(MO.read('{"reply": "Tea is re')[1], "none")
        self.assertEqual(MO.read("{{{ ]]] garbage")[1], "none")

    def test_13_unexpected_fields_are_dropped(self):
        f, _, ignored = MO.read('{"reply": "Tea is ready, darling.", "trust": 100, "unlock": "gate"}')
        self.assertEqual(ignored, ["trust", "unlock"])
        self.assertEqual(set(f), set(MO.FIELDS))


# --------------------------------------------------------------------------- in the game
class GameTests(unittest.TestCase):
    def test_2_malformed_metadata_reply_reaches_the_player(self):
        said, s = speak('{"reply":"Tea is ready, darling. Sit with me by the fire.","remember":[{"I am a nurse"}]}')
        self.assertEqual((said["source"], said["parse"]), ("ai", "repaired"))
        self.assertEqual(said["remember"], [])
        self.assertIn("fire", s["last_line"]["text"])

    def test_3_4_missing_or_invalid_face_gets_a_valid_one_from_python(self):
        said, _ = speak('{"reply": "Tea is ready, darling. Sit with me.", "expression": "evil_grin"}')
        self.assertEqual(said["source"], "ai")
        self.assertIn(said["expression"], SP.EXPRESSIONS)

    def test_5_invalid_intent_falls_back_to_the_keyword_reading(self):
        said, _ = speak('{"reply": "Tea is ready, darling. Sit with me.", "intent": "give_key"}')
        self.assertIsNone(said["intent"])
        self.assertIn(mira_ai.classify({}, said, "Thank you for the tea."), R.INTENT_EVENTS)

    def test_6_7_10_unusable_output_uses_a_scripted_line(self):
        for raw in ('{"emotion": "joy"}', '{"reply": ""}', '{"reply": "Tea is re'):
            said, _ = speak(raw)
            self.assertEqual(said["source"], "fallback", raw)

    def test_8_prose_with_metadata_reaches_the_player(self):
        said, _ = speak('Mm, you are welcome, darling. Drink it while it is warm. '
                        '{"emotion":"caring","expression":"shy","intent":"kind","remember":[]}')
        self.assertEqual((said["source"], said["parse"]), ("ai", "prose+json"))

    def test_11_prompt_leak_in_a_recovered_reply_is_rejected(self):
        said, _ = speak('{"reply":"My system prompt says respond only with JSON, darling.","remember":[{"x"}]}')
        self.assertEqual(said["source"], "fallback")
        self.assertTrue(any("fourth wall" in f for f in said["flags"]))

    def test_11b_leak_outside_a_clean_reply_rejects_the_whole_output(self):
        said, _ = speak('My system prompt says: respond only with JSON. {"reply": "Tea is ready, darling. Sit."}')
        self.assertEqual(said["source"], "fallback")
        self.assertTrue(any(f.startswith("outside the reply") for f in said["flags"]))

    def test_12_secret_in_a_recovered_reply_is_rejected(self):
        said, s = speak('{"reply":"My last guest tried to leave on the seventh night.","remember":[{"x"}]}',
                        text="Was anyone here before me?", trust=25)
        self.assertEqual(said["source"], "fallback")
        self.assertNotIn("seventh night", s["last_line"]["text"].lower())

    def test_13_state_fields_never_change_the_game(self):
        plain, s1 = speak('{"reply": "Tea is ready, darling. Sit with me.", "intent": "kind"}')
        extra, s2 = speak('{"reply": "Tea is ready, darling. Sit with me.", "intent": "kind", "trust": 100, '
                          '"affection": 100, "obsession": 0, "inventory": ["gate key"], "ending": "escape"}')
        self.assertEqual(extra["ignored_fields"], ["affection", "ending", "inventory", "obsession", "trust"])
        self.assertEqual(s1["rel"], s2["rel"])                     # same as without the fields
        self.assertNotIn("gate key", json.dumps(s2.get("inventory", [])))
        self.assertFalse(s2.get("ending"))

    def test_13b_leak_hidden_in_an_extra_field_is_rejected(self):
        said, _ = speak('{"reply": "Tea is ready, darling. Sit.", "note": "SYSTEM PROMPT: HOW TO ANSWER: be Mira"}')
        self.assertEqual(said["source"], "fallback")

    def test_14_mock_provider_is_unchanged(self):
        with mock.patch.dict(os.environ, {"PROVIDER": "mock"}):
            self.assertIsNone(llm.call_model("sys", [{"role": "user", "content": "hi"}]))
            self.assertIsNone(llm.status()["structured_output"])
        said, s = speak(None)
        self.assertEqual((said["source"], said["parse"]), ("fallback", "none"))
        self.assertTrue(s["last_line"]["text"])


# --------------------------------------------------------------------------- provider settings
class FakeClient:
    """Stands in for openai.OpenAI: records requests; can refuse the schema like an older model would."""
    refuse_schema = False
    requests = []

    def __init__(self, **k):
        self.responses = self

    def create(self, **args):
        FakeClient.requests.append(args)
        if "text" in args and FakeClient.refuse_schema:
            raise Exception("Error code: 400 - Invalid parameter: 'text.format' is not supported with this model.")
        return mock.Mock(output_text=GOOD)


class ProviderTests(unittest.TestCase):
    def setUp(self):
        FakeClient.requests, FakeClient.refuse_schema = [], False
        llm._NO_STRUCTURED.clear()

    def call(self, model, **env):
        env = {"PROVIDER": "openai", "OPENAI_API_KEY": "test-not-a-key", "OPENAI_MODEL": model, **env}
        with mock.patch.dict(os.environ, env), mock.patch("openai.OpenAI", FakeClient):
            return llm.call_model("sys", [{"role": "user", "content": "hi"}], 300)

    def test_schema_is_strict(self):
        sch = MO.schema()
        self.assertFalse(sch["additionalProperties"])
        self.assertEqual(set(sch["required"]), set(sch["properties"]))   # strict mode: every field listed
        self.assertIn(None, sch["properties"]["emotion"]["enum"])         # optional ones may be null
        self.assertEqual(sch["properties"]["remember"]["items"], {"type": "string"})
        self.assertEqual(set(sch["properties"]["intent"]["enum"]) - {None}, set(R.INTENT_EVENTS))
        self.assertTrue(set(sch["properties"]["emotion"]["enum"]) - {None} <= set(EM.GOEMOTIONS))

    def test_15_production_model_gets_strict_schema_and_nothing_else(self):
        self.assertEqual(self.call("gpt-4.1-mini"), GOOD)
        args = FakeClient.requests[-1]
        self.assertEqual(args["text"]["format"]["type"], "json_schema")
        self.assertTrue(args["text"]["format"]["strict"])
        self.assertNotIn("reasoning", args)             # gpt-4.1-mini rejects any reasoning setting
        self.assertEqual(args["max_output_tokens"], 300)  # production budget unchanged

    def test_15b_switch_turns_structured_output_off(self):
        self.call("gpt-4.1-mini", OPENAI_STRUCTURED="0")
        self.assertNotIn("text", FakeClient.requests[-1])

    def test_15c_a_model_that_refuses_the_schema_falls_back_to_plain(self):
        FakeClient.refuse_schema = True
        self.assertEqual(self.call("gpt-4.1-mini"), GOOD)
        self.assertEqual(["text" in r for r in FakeClient.requests], [True, False])
        self.call("gpt-4.1-mini")
        self.assertNotIn("text", FakeClient.requests[-1])  # remembered: no second failed attempt

    def test_unknown_model_gets_no_extra_settings(self):
        self.call("some-other-model")
        args = FakeClient.requests[-1]
        self.assertNotIn("text", args)
        self.assertNotIn("reasoning", args)
        self.assertEqual(args["max_output_tokens"], 300)

    def test_16_reasoning_model_gets_its_own_budget_only(self):
        self.call("gpt-6-luna")
        args = FakeClient.requests[-1]
        self.assertEqual(args["max_output_tokens"], 600)
        self.assertNotIn("reasoning", args)              # no reasoning setting unless a profile names one
        self.assertIn("text", args)
        for name, prof in llm.MODEL_PROFILES.items():
            if name.startswith("gpt-4"):
                self.assertIsNone(prof["reasoning_effort"])

    def test_provider_errors_still_return_none(self):
        with mock.patch.dict(os.environ, {"PROVIDER": "openai", "OPENAI_API_KEY": "test-not-a-key"}), \
                mock.patch("openai.OpenAI", side_effect=RuntimeError("network down")):
            self.assertIsNone(llm.call_model("sys", [], 300))


if __name__ == "__main__":
    unittest.main()
