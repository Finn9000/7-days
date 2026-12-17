"""Phase 2, Milestone 1: migrations, event memory, emotion, recall, promises and continuity."""
import copy
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))

from app import checks, emotion as E, events as EV, game, llm, mansion as M, migrations, persona, recall
from app import relationship as R
from app import knowledge as K
from app.memory import (adopt_legacy_memories, forget_in_run, get_long_memories, list_long_memories,
                        save_long_memory, save_expedition)

FIXTURE = Path(__file__).with_name("fixtures") / "v1_save_recovery_route.json"


def v1_state():
    """A real save written by version 1.0 (from the browser playthrough of the recovery route)."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def fresh(seed=1):
    s = M.new_game("Dara", seed=seed)
    for _ in range(3):
        M.wait(s)  # past the prologue: day 1, ultimatum active
        if s["ultimatum_active"]:
            break
    s.pop("pending_mira_event", None)
    s["room"] = "kitchen"  # morning: Mira is cooking here, so she can see and talk
    return s


def only_offer(s, choice_id):
    """At most four choices are offered at once (v1 rule). Mark the others used so this one is on the list."""
    s["flags"]["used_choices"] = [c[0] for c in M.CHOICES if c[0] != choice_id]
    return choice_id


def at_gate(s, trust=60):
    s["inventory"] += ["bolt_cutters", "scratched_map"]
    s["rel"]["trust"] = trust
    s["room"] = "foyer"
    return s


# --------------------------------------------------------------------------- database migration
class DatabaseMigrationTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.db = Path(self.dir) / "seven_days.db"

    def make_v1_db(self):
        con = sqlite3.connect(self.db)
        con.execute("""CREATE TABLE player_memories (id TEXT PRIMARY KEY, player_id TEXT NOT NULL, category TEXT NOT NULL,
            content TEXT NOT NULL, importance INTEGER NOT NULL DEFAULT 3, npc_name TEXT, created_at TEXT NOT NULL,
            last_seen TEXT NOT NULL, UNIQUE(player_id, category, content, npc_name))""")
        con.execute("CREATE TABLE player_saves (player_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, state_json TEXT NOT NULL, updated_at TEXT NOT NULL)")
        con.execute("INSERT INTO player_memories VALUES('m1','p1','identity','The player''s name is Dara.',5,'Mira','t','t')")
        con.execute("INSERT INTO player_saves VALUES('p1','s1',?, 't')", (json.dumps(v1_state()),))
        con.commit()
        con.close()

    def tables(self):
        con = sqlite3.connect(self.db)
        try:
            return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            con.close()

    def test_v1_database_is_backed_up_then_upgraded(self):
        self.make_v1_db()
        backup = migrations.migrate_db(self.db)
        self.assertIsNotNone(backup)
        self.assertTrue(backup.exists())
        self.assertIn("pre-v2", backup.name)
        self.assertIn(backup.parent.name, "backups")
        con = sqlite3.connect(backup)
        self.assertEqual(con.execute("SELECT count(*) FROM player_memories").fetchone()[0], 1)  # backup holds the old data
        self.assertIsNone(con.execute("SELECT 1 FROM sqlite_master WHERE name='memory_runs'").fetchone())
        con.close()
        self.assertTrue({"player_memories", "player_saves", "memory_runs", "schema_meta"} <= self.tables())
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT content FROM player_memories").fetchone()[0], "The player's name is Dara.")
        self.assertEqual(con.execute("SELECT value FROM schema_meta WHERE key='db_version'").fetchone()[0], "2")
        con.close()

    def test_migration_is_idempotent_and_backs_up_once(self):
        self.make_v1_db()
        migrations.migrate_db(self.db)
        tables = self.tables()
        self.assertIsNone(migrations.migrate_db(self.db))
        self.assertIsNone(migrations.migrate_db(self.db))
        self.assertEqual(self.tables(), tables)
        self.assertEqual(len(list((Path(self.dir) / "backups").iterdir())), 1)

    def test_brand_new_database_needs_no_backup(self):
        self.assertIsNone(migrations.migrate_db(self.db))
        self.assertFalse((Path(self.dir) / "backups").exists())
        self.assertIn("memory_runs", self.tables())

    def test_migration_never_drops_tables_or_rows(self):
        self.make_v1_db()
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE npc_relationships (player_id TEXT, npc_name TEXT)")
        con.execute("INSERT INTO npc_relationships VALUES('p1','Mira')")
        con.commit()
        con.close()
        before = self.tables()
        migrations.migrate_db(self.db)
        self.assertTrue(before <= self.tables())
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT count(*) FROM npc_relationships").fetchone()[0], 1)
        self.assertEqual(con.execute("SELECT count(*) FROM player_saves").fetchone()[0], 1)
        con.close()


# --------------------------------------------------------------------------- save migration
class SaveMigrationTests(unittest.TestCase):
    def test_real_v1_save_upgrades(self):
        s = migrations.migrate_state(v1_state())
        self.assertEqual(s["schema"], migrations.STATE_SCHEMA_VERSION)
        self.assertEqual(s["run_id"], migrations.LEGACY_RUN)
        self.assertEqual(set(s["emotion"]), set(E.DIMS))
        types = [e["type"] for e in s["events"]]
        self.assertIn("escape_caught", types)  # rebuilt from her witnessed ledger
        self.assertIn("ultimatum", types)
        self.assertEqual(sum(t == "tampering_suspected" for t in types), 3)
        caught = next(e for e in s["events"] if e["type"] == "escape_caught")
        self.assertEqual((caught["day"], caught["source"]), (2, "witnessed"))
        self.assertTrue(all(e["source"] == "suspected" for e in s["events"] if e["type"] == "tampering_suspected"))
        self.assertEqual(s["inventory"], v1_state()["inventory"])  # nothing existing is touched
        self.assertEqual(s["knowledge"], v1_state()["knowledge"])
        M.view(s)  # the frontend view still builds

    def test_state_migration_is_idempotent(self):
        once = migrations.migrate_state(v1_state())
        twice = migrations.migrate_state(copy.deepcopy(once))
        self.assertEqual(once, twice)

    def test_v1_promise_then_escape_backfills_as_broken(self):
        s = v1_state()
        K.add(s, "told", "The player promised to stay with Mira.")
        s["knowledge"]["told"][-1].update(day=1, phase="evening")
        migrations.migrate_state(s)
        promise = next(e for e in s["events"] if e["type"] == "promise_made")
        self.assertEqual(promise["status"], "broken")
        self.assertIn("promise_broken", [e["type"] for e in s["events"]])

    def test_new_games_start_at_current_schema(self):
        s = M.new_game("Dara", seed=3)
        self.assertEqual(s["schema"], migrations.STATE_SCHEMA_VERSION)
        self.assertNotEqual(s["run_id"], migrations.LEGACY_RUN)
        self.assertIs(migrations.migrate_state(s), s)

    def test_v1_save_resumes_through_the_api_with_its_memories(self):
        from app import main
        pid = "legacy-player"
        save_long_memory(pid, "identity", "The player's name is Ren.", 5, "Mira")  # written before run scopes existed
        save_expedition(pid, "legacy-session", v1_state())
        out = main.resume(main.Resume(player_id=pid))
        self.assertTrue(out["ok"])
        mems = [m["content"] for m in main.memories(out["session_id"])["long_term"]]
        self.assertIn("The player's name is Ren.", mems)
        main.SESSIONS.clear()
        self.assertTrue(main.get_game("legacy-session")["ok"])  # also loads after a server restart


# --------------------------------------------------------------------------- playthrough memory scope
class MemoryScopeTests(unittest.TestCase):
    def test_new_game_keeps_old_memories_but_does_not_recall_them(self):
        from app import main
        pid = "scope-player"
        a = main.new_game(main.NewGame(player_id=pid, player_name="Dara"))
        main.talk(a["session_id"], main.Talk(text="My name is Dara."))
        self.assertTrue(main.memories(a["session_id"])["long_term"])
        b = main.new_game(main.NewGame(player_id=pid, player_name="Dara"))
        self.assertEqual(main.memories(b["session_id"])["long_term"], [])
        self.assertTrue(any("Dara" in m["content"] for m in get_long_memories(pid)))  # the record still exists

    def test_same_fact_in_two_runs_is_shared_not_duplicated(self):
        save_long_memory("shared", "identity", "The player's name is Ana.", 5, "Mira", run_id="run-a")
        save_long_memory("shared", "identity", "The player's name is Ana.", 5, "Mira", run_id="run-b")
        self.assertEqual(len(get_long_memories("shared")), 1)
        self.assertEqual(len(get_long_memories("shared", run_id="run-a")), 1)
        self.assertEqual(len(get_long_memories("shared", run_id="run-b")), 1)

    def test_forget_hides_memory_in_one_run_only_and_keeps_the_record(self):
        save_long_memory("forget", "preference", "The player likes rain.", 3, "Mira", run_id="r1")
        save_long_memory("forget", "preference", "The player likes rain.", 3, "Mira", run_id="r2")
        mid = list_long_memories("forget", run_id="r1")[0]["id"]
        self.assertTrue(forget_in_run("forget", mid, "r1"))
        self.assertEqual(list_long_memories("forget", run_id="r1"), [])
        self.assertEqual(len(list_long_memories("forget", run_id="r2")), 1)
        self.assertEqual(len(get_long_memories("forget")), 1)
        self.assertFalse(forget_in_run("someone-else", mid, "r2"))  # can't touch another player's memories

    def test_legacy_adoption_is_idempotent(self):
        save_long_memory("adopt", "identity", "The player's name is Kai.", 5, "Mira")
        self.assertEqual(adopt_legacy_memories("adopt", migrations.LEGACY_RUN), 1)
        self.assertEqual(adopt_legacy_memories("adopt", migrations.LEGACY_RUN), 0)
        self.assertEqual(len(get_long_memories("adopt", run_id=migrations.LEGACY_RUN)), 1)


# --------------------------------------------------------------------------- event memory
class EventMemoryTests(unittest.TestCase):
    def test_invalid_events_are_rejected(self):
        s = fresh()
        self.assertIsNone(EV.record(s, "made_up_event", "witnessed"))
        self.assertIsNone(EV.record(s, "comforted", "dreamed"))

    def test_repeats_are_counted_and_certainty_only_rises(self):
        s = fresh()
        e = EV.record(s, "tampering_suspected", "suspected", target="kitchen")
        EV.record(s, "tampering_suspected", "witnessed", target="kitchen")
        EV.record(s, "tampering_suspected", "told", target="kitchen")
        self.assertEqual(e["count"], 3)
        self.assertEqual(e["source"], "witnessed")
        self.assertEqual(len([x for x in s["events"] if x["type"] == "tampering_suspected"]), 1)

    def test_trim_keeps_important_events_and_open_promises(self):
        s = fresh()
        EV.make_promise(s, "I'll stay.")
        EV.record(s, "escape_caught", "witnessed")
        for day in range(80):
            s["clock"]["day"] = day
            EV.record(s, "avoided_question", "witnessed")
        self.assertLessEqual(len(s["events"]), EV.MAX_EVENTS)
        types = [e["type"] for e in s["events"]]
        self.assertIn("promise_made", types)
        self.assertIn("escape_caught", types)

    def test_unseen_search_is_not_a_memory_until_she_notices(self):
        s = fresh()
        s["clock"]["phase"], s["clock"]["tick"] = "night", 0
        s["rel"]["trust"] = 60  # she sleeps at night
        s["room"] = "kitchen"
        self.assertFalse(M.mira_can_see(s))
        M.search(s)
        self.assertFalse([e for e in s["events"] if e.get("target") == "kitchen"])
        s["disturbed"] = ["kitchen"]
        s["clock"]["phase"] = "morning"  # she cooks in the kitchen
        M._check_tampering(s)
        e = next(e for e in s["events"] if e["type"] == "tampering_suspected")
        self.assertEqual(e["source"], "suspected")
        self.assertIn("only suspect", EV.describe(e))

    def test_search_in_front_of_her_is_witnessed(self):
        s = fresh()
        s["room"] = "kitchen"  # morning: she is cooking here
        M.search(s)
        e = next(e for e in s["events"] if e["type"] == "caught_searching")
        self.assertEqual((e["source"], e["target"]), ("witnessed", "kitchen"))

    def test_shared_activities_and_portrait_questions_are_remembered(self):
        s = fresh()
        s["inventory"].append("family_portrait")
        M.choose(s, only_offer(s, "help_cook"))
        self.assertEqual(EV.count(s, "shared_activity"), 1)
        M.choose(s, only_offer(s, "ask_portrait"))
        self.assertEqual(EV.count(s, "portrait_interest"), 1)

    def test_ultimatum_is_an_event(self):
        self.assertIn("ultimatum", [e["type"] for e in fresh()["events"]])


# --------------------------------------------------------------------------- promises and betrayal
class PromiseTests(unittest.TestCase):
    def promised(self):
        s = fresh()
        s["clock"]["day"] = 2  # the promise choice opens on day 2
        self.assertTrue(M.choose(s, only_offer(s, "promise_stay"))["ok"])
        return s

    def test_choice_promise_opens_a_promise(self):
        s = self.promised()
        self.assertEqual(EV.open_promise(s)["status"], "open")

    def test_caught_escape_breaks_the_promise_with_an_extra_cost(self):
        s = at_gate(self.promised(), trust=70)
        before = s["rel"]["trust"]
        r = M.attempt_escape(s, roll=0.0)
        self.assertIsNone(EV.open_promise(s))
        self.assertEqual(len(EV.broken_promises(s)), 1)
        self.assertIn("promise_broken", [e["type"] for e in s["events"]])
        self.assertEqual(before - s["rel"]["trust"], 35)  # escape_caught 30 + promise_broken 5
        self.assertEqual(r["deltas"]["trust"], -35)

    def test_caught_escape_without_a_promise_costs_the_v1_amount(self):
        s = at_gate(fresh(), trust=70)
        M.attempt_escape(s, roll=0.0)
        self.assertEqual(s["rel"]["trust"], 40)
        self.assertNotIn("promise_broken", [e["type"] for e in s["events"]])

    def test_promising_again_after_betrayal_is_worth_less(self):
        s = at_gate(self.promised(), trust=70)
        M.attempt_escape(s, roll=0.0)
        s["flags"]["watch_day"] = None
        s["room"] = "kitchen"
        trust = s["rel"]["trust"]
        r = M.choose(s, only_offer(s, "promise_stay"))
        self.assertTrue(r["ok"])
        self.assertEqual(r["event"], "promise_stay_doubted")
        self.assertLess(s["rel"]["trust"] - trust, R.EVENTS["promise_stay"]["trust"])
        new = EV.open_promise(s)
        self.assertEqual(new["ref"], EV.broken_promises(s)[-1]["id"])  # linked to the promise she remembers

    def test_free_text_promise_is_read_from_the_players_words(self):
        s = fresh()
        M.apply_talk(s, "neutral", "I promise I'll stay with you forever.")
        self.assertIsNotNone(EV.open_promise(s))

    def test_model_label_alone_cannot_create_a_promise(self):
        s = fresh()
        M.apply_talk(s, "promise_stay", "The weather is grey today.")  # model said promise; the words don't
        self.assertIsNone(EV.open_promise(s))

    def test_staying_at_the_end_keeps_the_promise(self):
        s = self.promised()
        s["awaiting_final"] = True
        M.final_decision(s, "stay_forever")
        self.assertEqual([e["status"] for e in s["events"] if e["type"] == "promise_made"], ["kept"])

    def test_model_cannot_return_promise_events_as_intents(self):
        for event in ("promise_broken", "promise_stay_doubted", "escape_caught"):
            self.assertNotIn(event, R.INTENT_EVENTS)


# --------------------------------------------------------------------------- emotion
class EmotionTests(unittest.TestCase):
    def test_unknown_events_change_nothing(self):
        s = fresh()
        before = dict(s["emotion"])
        self.assertEqual(E.react(s, "opened_the_gate"), {})
        self.assertEqual(s["emotion"], before)

    def test_values_stay_in_range(self):
        s = fresh()
        for _ in range(20):
            E.react(s, "escape_caught")
        self.assertTrue(all(0 <= v <= 100 for v in s["emotion"].values()))

    def test_caught_escape_frightens_her_and_shapes_tone_and_face(self):
        s = at_gate(fresh(), trust=70)
        M.attempt_escape(s, roll=0.0)
        self.assertEqual(E.dominant(s), "abandonment_fear")
        self.assertIn("frightened", E.tone(s))
        self.assertEqual(E.expression(s), "nervous")  # new art: "worried" is now "nervous"
        self.assertTrue(E.upset(s))

    def test_feelings_fade_toward_baseline(self):
        s = fresh()
        E.react(s, "escape_caught")
        peak = s["emotion"]["abandonment_fear"]
        for _ in range(8):
            E.drift(s)
        base = E.baseline(s["rel"])["abandonment_fear"]
        self.assertLess(abs(s["emotion"]["abandonment_fear"] - base), abs(peak - base))

    def test_each_phase_drifts(self):
        s = fresh()
        s["emotion"]["frustration"] = 90
        M.wait(s)
        self.assertLess(s["emotion"]["frustration"], 90)

    def test_a_hurt_mira_guards_her_secrets(self):
        s = fresh()
        s["rel"].update(trust=58, affection=40)
        self.assertTrue(persona.revealed_secrets(s["rel"], E.secret_trust_shift(s)))
        s["emotion"]["frustration"] = 70
        self.assertEqual(persona.revealed_secrets(s["rel"], E.secret_trust_shift(s)), [])
        self.assertIn("last guest", persona.hidden_secret_words(s["rel"], E.secret_trust_shift(s)))

    def test_emotion_is_hidden_from_the_view_except_a_hint(self):
        s = at_gate(fresh(), trust=70)
        M.attempt_escape(s, roll=0.0)
        v = M.view(s)
        self.assertNotIn("emotion", v)
        self.assertEqual(set(v["stats"]), set(R.STATS))  # still only the four stats
        self.assertEqual(v["mira"]["feeling"], E.HINTS["abandonment_fear"])


# --------------------------------------------------------------------------- recall
class RecallTests(unittest.TestCase):
    def setUp(self):
        self.s = fresh()
        self.s["clock"]["day"] = 3
        EV.record(self.s, "shared_activity", "witnessed", target="tea")
        EV.record(self.s, "caught_searching", "witnessed", target="kitchen")
        EV.record(self.s, "portrait_interest", "witnessed")
        EV.make_promise(self.s, "I'll stay.")

    def test_topics(self):
        self.assertEqual(recall.topics_for("I promise I won't leave"), {"promise", "leave"})
        self.assertIn("trust", recall.topics_for("Why don't you trust me?"))

    def test_promise_question_recalls_the_promise_first(self):
        chosen = recall.relevant_events(self.s, recall.topics_for("I promise I won't leave", "promise_stay"))
        self.assertEqual(chosen[0]["type"], "promise_made")
        self.assertNotIn("shared_activity", [e["type"] for e in chosen])

    def test_trust_question_recalls_what_she_saw(self):
        chosen = recall.relevant_events(self.s, recall.topics_for("Why don't you trust me?"))
        self.assertIn("caught_searching", [e["type"] for e in chosen])

    def test_at_most_a_few_events_reach_the_prompt(self):
        for i in range(15):
            EV.record(self.s, "forbidden_room", "witnessed", target=f"room {i}")
        self.assertLessEqual(len(recall.relevant_events(self.s, {"trust", "rooms"})), recall.MAX_EVENTS)

    def test_major_events_are_never_forgotten(self):
        EV.record(self.s, "escape_caught", "witnessed")
        chosen = recall.relevant_events(self.s, recall.topics_for("Do you like the rain?"))
        self.assertIn("escape_caught", [e["type"] for e in chosen])

    def test_facts_pinned_plus_relevant(self):
        mems = [{"category": "identity", "content": "The player's name is Dara.", "importance": 5},
                {"category": "preference", "content": "The player likes tea.", "importance": 3},
                {"category": "preference", "content": "The player likes swords.", "importance": 3}]
        picked = [m["content"] for m in recall.relevant_facts(mems, recall.topics_for("Shall we have tea?"))]
        self.assertIn("The player's name is Dara.", picked)
        self.assertIn("The player likes tea.", picked)
        self.assertNotIn("The player likes swords.", picked)

    def test_mind_block_marks_certainty_and_mood(self):
        EV.record(self.s, "tampering_suspected", "suspected", target="hallway")
        block = recall.mind_block(self.s, "Why don't you trust me? I was in the hallway.")
        self.assertIn("ON YOUR MIND", block)
        self.assertIn("you saw this", block)
        self.assertIn("you only suspect this", block)
        self.assertIn("YOUR MOOD", block)

    def test_habits_are_noticed(self):
        for day in (1, 2, 3):
            self.s["clock"]["day"] = day
            EV.record(self.s, "shared_activity", "witnessed", target="company")
        self.assertTrue(any("spend time with you" in p for p in recall.patterns(self.s)))


# --------------------------------------------------------------------------- continuity through the service
class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.pid = "continuity"
        self.s = game.new_game(self.pid, "Dara", seed=5)
        for _ in range(3):
            game.wait(self.s, self.pid)
            if self.s["ultimatum_active"]:
                break
        self.s["clock"]["day"] = 2
        self.s["room"] = "kitchen"  # with Mira, who is cooking

    def betray(self):
        out = game.choice(self.s, self.pid, only_offer(self.s, "promise_stay"))
        self.assertTrue(out["ok"], out.get("message"))
        at_gate(self.s, trust=75)
        return game.escape(self.s, self.pid)

    def test_offline_mira_remembers_the_broken_promise(self):
        with mock.patch.object(llm, "call_model", return_value=None):
            out = self.betray()
            self.assertIn("promised", out["view"]["last_line"]["text"])
            self.s["flags"]["watch_day"] = None
            self.s["room"] = "kitchen"  # back beside Mira
            self.s["rel"]["suspicion"] = 30
            out = game.talk(self.s, self.pid, "I promise I'll stay with you, Mira.")
            self.assertTrue(out["ok"], out.get("message"))
        line = out["view"]["last_line"]["text"]
        self.assertIn("day 2", line.lower())  # she names the day she caught them
        self.assertIn("promise_stay_doubted", self.s["recent_events"])

    def test_prompt_carries_relevant_memories_and_mood(self):
        prompts = []

        def fake(system, messages, **k):
            prompts.append(system)
            return json.dumps({"reply": "Mm. We'll see, darling.", "expression": "narrowed_eyes", "intent": "neutral", "remember": []})
        with mock.patch.object(llm, "call_model", side_effect=fake):
            self.betray()
            self.s["flags"]["watch_day"] = None
            self.s["room"] = "kitchen"  # back beside Mira
            game.talk(self.s, self.pid, "I promise I won't leave you again.")
        last = prompts[-1]
        self.assertIn("ON YOUR MIND", last)
        self.assertIn("broke that promise", last)
        self.assertIn("frightened they will leave you", last)

    def test_model_output_cannot_create_or_change_events(self):
        reply = {"reply": "I remember everything, darling.", "expression": "smiling", "intent": "promise_stay",
                 "remember": ["The player escaped and was forgiven.", "Mira handed over the iron key."],
                 "events": [{"type": "promise_kept"}], "emotion": {"happiness": 100}}
        with mock.patch.object(llm, "call_model", return_value=json.dumps(reply)):
            before = copy.deepcopy(self.s["events"])
            game.talk(self.s, self.pid, "Nice weather.")
        self.assertEqual(self.s["events"], before)
        self.assertLess(self.s["emotion"]["happiness"], 100)
        self.assertIsNone(EV.open_promise(self.s))

    def test_retelling_a_memory_is_not_a_prompt_leak(self):
        self.betray()
        self.s["flags"]["watch_day"] = None
        self.s["room"] = "kitchen"  # back beside Mira
        memory_text = "You caught them at the front gate trying to escape."
        with mock.patch.object(llm, "call_model", return_value=json.dumps(
                {"reply": f"Don't pretend. {memory_text} I remember the cold.", "expression": "cold_expression",
                 "intent": "neutral", "remember": []})):
            out = game.talk(self.s, self.pid, "Why are you so cold to me?")
        self.assertEqual(out["view"]["last_line"]["source"], "ai")

    def test_claiming_to_have_seen_an_unwitnessed_act_is_blocked(self):
        with mock.patch.object(llm, "call_model", return_value=json.dumps(
                {"reply": "I saw you sneaking into the basement last night.", "expression": "angry_glare",
                 "intent": "neutral", "remember": []})):
            out = game.talk(self.s, self.pid, "Good morning, Mira.")
        self.assertEqual(out["view"]["last_line"]["source"], "fallback")
        self.assertTrue(checks.auto_flags("I saw you sneaking around.", can_claim_sight=False))
        self.assertFalse(checks.auto_flags("I saw you sneaking around.", can_claim_sight=True))

    def test_comforting_an_upset_mira_is_remembered(self):
        self.s["emotion"]["frustration"] = 70
        with mock.patch.object(llm, "call_model", return_value=None):
            out = game.talk(self.s, self.pid, "I'm sorry. Are you okay?")
        self.assertEqual(EV.count(self.s, "comforted"), 1)
        self.assertIn("needed that", out["view"]["last_line"]["text"])

    def test_dodging_her_questions_is_noticed(self):
        with mock.patch.object(llm, "call_model", return_value=None):
            for _ in range(2):
                self.s["last_line"] = {**self.s["last_line"], "text": "Where did you go this afternoon, darling?"}
                game.talk(self.s, self.pid, "Hmm, nice curtains.")
        self.assertEqual(EV.count(self.s, "avoided_question"), 2)
        self.assertTrue(any("avoiding your questions" in p for p in recall.patterns(self.s)))

    def test_her_mind_panel_lists_moments(self):
        self.betray()
        texts = [m["text"] for m in M.view(self.s)["memories"]]
        self.assertTrue(any("front gate" in t for t in texts))


if __name__ == "__main__":
    unittest.main()
