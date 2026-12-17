"""Art integration: the asset manifest, room backgrounds, the single central Mira, the emotion
mapping, the six endings and their art, and old saves meeting the new art."""
import copy, hashlib, json, os, struct, subprocess, sys, tempfile, unittest
from pathlib import Path

os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))
os.environ["PROVIDER"] = "mock"

from unittest import mock
from app import assets as A, emotion as E, emotion_map as EM, game, llm, migrations, mira_ai, sprites as SP
from app import mansion as M

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "Mira_figma" / "public"
FIXTURE = Path(__file__).with_name("fixtures") / "v1_save_recovery_route.json"


def start_day1(trust=40, affection=35, suspicion=15, obsession=25):
    s = M.new_game("Dara", seed=7)
    M.advance(s, M.TICKS_PER_PHASE)  # prologue dinner -> ultimatum
    s.pop("pending_mira_event", None)
    s["rel"].update(trust=trust, affection=affection, suspicion=suspicion, obsession=obsession)
    return s


def at(s, phase, room=None, day=None):
    s["clock"]["phase"], s["clock"]["tick"] = phase, 0
    if room:
        s["room"] = room
    if day:
        s["clock"]["day"] = day
    return s


def feel(s, **dims):
    E.ensure(s).update(dims)
    return s


def png_info(path):
    with open(path, "rb") as f:
        head = f.read(33)
    assert head[:8] == b"\x89PNG\r\n\x1a\n", path
    w, h, depth, colour = struct.unpack(">IIBB", head[16:26])
    return w, h, colour in (4, 6)  # 4 = grey + alpha, 6 = RGBA


class AssetIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.assets = A.manifest()["assets"]

    def test_counts_match_the_supplied_art(self):
        count = lambda c: sum(1 for e in self.assets.values() if e["category"] == c)
        self.assertEqual(count("expression"), 29)
        self.assertEqual(count("activity"), 24)
        self.assertEqual(count("background"), 8)
        self.assertEqual(count("ending") + count("ending_scene"), 9)

    def test_every_file_exists_and_matches_its_original(self):
        for aid, e in self.assets.items():
            copy_path = PUBLIC / e["src"].lstrip("/")
            original = ROOT / e["source"]
            self.assertTrue(copy_path.is_file(), aid)
            self.assertTrue(original.is_file(), f"original missing for {aid}")
            self.assertEqual(copy_path.stat().st_size, e["bytes"], aid)
            if "cleaned" in e:  # a repaired derivative: tests/test_sprite_cleanup.py checks it pixel by pixel
                self.assertEqual(hashlib.sha256(copy_path.read_bytes()).hexdigest(), e["cleaned"]["sha256"], aid)
                self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(),
                                 e["cleaned"]["source_sha256"], aid)
            else:
                self.assertEqual(hashlib.sha256(copy_path.read_bytes()).digest(),
                                 hashlib.sha256(original.read_bytes()).digest(), aid)
            self.assertEqual(png_info(copy_path)[:2], (e["width"], e["height"]), aid)

    def test_sprites_are_transparent_and_backgrounds_are_not_sprites(self):
        for aid, e in self.assets.items():
            alpha = png_info(PUBLIC / e["src"].lstrip("/"))[2]
            if e["category"] in ("background", "ending"):
                self.assertEqual(e["layout"], "fullframe", aid)
                self.assertNotIn(aid, SP.SCENES.get(aid, ()))
            elif e["usable"]:
                self.assertTrue(alpha and e["transparent_share"] > 0.05, f"{aid} has no real transparency")
        self.assertFalse(self.assets["activity.cooking"]["usable"])  # painted checkerboard, flagged

    def test_every_id_the_game_uses_is_in_the_manifest(self):
        self.assertEqual(SP.check(), [])

    def test_unusable_art_is_never_put_on_stage(self):
        used = {i for opts in SP.POSES.values() if opts for i in opts} | set(SP.SCENE_POSES.values())
        for aid in used:
            self.assertTrue(A.entry(aid)["usable"], aid)
        self.assertEqual(SP.POSES["cooking"], ("activity.prepare_cook",))

    def test_kill_and_chain_scenes_only_lead_into_endings(self):
        everyday = {i for opts in SP.POSES.values() if opts for i in opts} | set(SP.SCENE_POSES.values())
        self.assertFalse({i for i in everyday if i.startswith("ending")})
        faces = {f for lab in EM.LABELS.values() for f in lab[2]}
        self.assertFalse({f for f in faces if f in ("about_to_kill", "about_to_chain", "kill_lunge")})

    def test_unknown_ids_fall_back_to_neutral(self):
        self.assertIsNone(A.image("expression.laser_eyes"))
        self.assertIsNone(SP.normalize("laser_eyes"))
        line = mira_ai.line_payload(start_day1(), {"text": "Mm.", "expression": "laser_eyes", "source": "ai"})
        self.assertEqual(line["expression"], "neutral")
        self.assertEqual(line["portrait"], "/assets/7-days/expressions/mira_neutral.png")
        # every image sent to the browser names a fallback in case the file fails to load
        self.assertEqual(A.image("expression.happy")["fallback"], "/assets/7-days/expressions/mira_neutral.png")
        self.assertEqual(len(A.ids("activity")), 23)  # cooking.png is left out of what the stage may use

    def test_prepare_assets_check_passes(self):
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "prepare_assets.py"), "--check"],
                             capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)


class BackgroundTests(unittest.TestCase):
    def test_each_player_room_has_its_own_background(self):
        for room in M.ROOM_ORDER:
            bg = SP.background(room)
            self.assertEqual(bg["id"], "background.front_gate" if room == "foyer" else f"background.{room}")
            self.assertTrue(A.exists(bg["id"]))

    def test_background_follows_the_player(self):
        s = at(start_day1(), "morning", "bedroom")
        self.assertEqual(M.view(s)["stage"]["background"]["id"], "background.bedroom")
        self.assertTrue(M.move(s, "hallway")["ok"])
        self.assertEqual(M.view(s)["stage"]["background"]["id"], "background.hallway")
        M.move(s, "foyer")
        self.assertEqual(M.view(s)["stage"]["background"]["id"], "background.front_gate")

    def test_garden_is_reached_through_the_hallway(self):
        # Phase 3.5: the moon garden became a room. Its only door is in the hallway.
        self.assertEqual(SP.ROOM_BACKGROUNDS["garden"], "background.garden")
        s = start_day1()
        self.assertFalse(M.move(s, "garden")["ok"])       # from the bedroom: not directly
        self.assertNotEqual(s["room"], "garden")
        self.assertTrue(M.move(s, "hallway")["ok"])
        self.assertTrue(M.move(s, "garden")["ok"])
        self.assertEqual(M.view(s)["stage"]["background"]["id"], "background.garden")

    def test_locked_rooms_stay_locked(self):
        s = at(start_day1(), "morning", "hallway")
        self.assertFalse(M.move(s, "basement")["ok"])
        self.assertEqual(M.view(s)["stage"]["background"]["id"], "background.hallway")


class CentralMiraTests(unittest.TestCase):
    def stage(self, s):
        return M.view(s)["stage"]["mira"]

    def test_activity_pose_when_no_fresh_line(self):
        cases = [("morning", "kitchen", "activity.prepare_cook"), ("afternoon", "living_room", "activity.reading"),
                 ("evening", "living_room", ("activity.tea", "activity.tea_sipping"))]
        for phase, room, want in cases:
            s = at(start_day1(), phase, room)
            s["action"] = 5
            m = self.stage(s)
            self.assertEqual(m["kind"], "activity", (phase, m))
            self.assertIn(m["id"], want if isinstance(want, tuple) else (want,))

    def test_fresh_line_shows_her_face_then_returns_to_the_activity(self):
        pid = "art-fresh"
        s = game.new_game(pid, "Dara", seed=7)
        M.advance(s, 3); s.pop("pending_mira_event", None)
        at(s, "morning", "kitchen"); s["action"] = 5
        out = game.talk(s, pid, "Where were you before this house?")
        m = out["view"]["stage"]["mira"]
        # Phase 3: cooking is a held pose, so she keeps cooking while she talks; the face rides along.
        self.assertEqual((m["kind"], m["id"]), ("activity", "activity.prepare_cook"))
        self.assertEqual(m["expression"], s["last_line"]["expression"])
        s["action"] += 1  # a later action in which she says nothing: her line is stale now
        v = M.view(s)
        self.assertFalse(v["mira_spoke"])
        self.assertEqual((v["stage"]["mira"]["kind"], v["stage"]["mira"]["id"]), ("activity", "activity.prepare_cook"))

    def test_scene_pose_for_shared_moments(self):
        pid = "art-cook"
        s = game.new_game(pid, "Dara", seed=7)
        M.advance(s, 3); s.pop("pending_mira_event", None)
        at(s, "morning", "kitchen"); s["action"] = 5
        out = game.choice(s, pid, "help_cook")
        self.assertEqual(out["view"]["stage"]["mira"]["id"], "activity.feeding")
        self.assertEqual(out["view"]["stage"]["mira"]["kind"], "scene")

    def test_asleep_shows_sleeping_pose(self):
        s = at(start_day1(trust=70, affection=55), "afternoon", "living_room")
        self.assertEqual(M.activity(s)["id"], "napping")
        m = self.stage(s)
        self.assertEqual((m["kind"], m["id"]), ("asleep", "activity.sleeping"))

    def test_away_shows_no_mira(self):
        s = at(start_day1(), "morning", "bedroom")
        self.assertIsNone(self.stage(s))

    def test_ending_clears_the_stage(self):
        s = at(start_day1(), "morning", "kitchen")
        M.end(s, "escape")
        self.assertIsNone(self.stage(s))

    def test_resting_face_without_pose(self):
        s = at(start_day1(trust=10), "morning", "kitchen")
        s["action"] = 5
        with mock.patch.dict(SP.POSES, {"cooking": None}):
            m = self.stage(s)
        self.assertEqual(m["kind"], "expression")
        self.assertEqual(m["id"], "expression.cold")  # very low trust rests cold

    def test_only_one_mira_and_valid_ids(self):
        for phase in M.PHASES:
            for room in M.ROOM_ORDER:
                s = at(start_day1(), phase, room)
                m = self.stage(s)
                if m:
                    self.assertTrue(A.exists(m["id"]), m)
                    self.assertIn("url", m)


class EmotionMappingTests(unittest.TestCase):
    def test_every_goemotions_label_maps_to_a_family_and_real_faces(self):
        goemotions = {"admiration", "amusement", "anger", "annoyance", "approval", "caring", "confusion", "curiosity",
                      "desire", "disappointment", "disapproval", "disgust", "embarrassment", "excitement", "fear",
                      "gratitude", "grief", "joy", "love", "nervousness", "optimism", "pride", "realization", "relief",
                      "remorse", "sadness", "surprise", "neutral"}
        self.assertEqual(set(EM.GOEMOTIONS), goemotions)
        for label, (polarity, family, faces, feeling) in EM.LABELS.items():
            self.assertIn(family, EM.PLUTCHIK, label)
            self.assertIn(feeling, E.DIMS, label)
            for f in faces:
                self.assertIn(f, SP.EXPRESSIONS, (label, f))

    def test_intensity_comes_from_her_hidden_feeling(self):
        s = start_day1()
        for value, level in ((20, "low"), (60, "medium"), (90, "high")):
            feel(s, loneliness=value)
            self.assertEqual(EM.intensity(s, "sadness"), level)
        self.assertEqual(EM.face_for(feel(s, loneliness=90), "sadness"), "crying")

    def test_promise_reads_as_relief_but_not_after_betrayal(self):
        s = start_day1(trust=60, affection=50)
        self.assertIn(EM.face_for_key(s, "promise_stay")[1], ("shy", "loving"))
        self.assertIn(EM.face_for_key(s, "promise_after_betrayal")[1], ("suspicious", "cold"))

    def test_apology_softens_and_rejection_disappoints(self):
        s = start_day1(trust=55)
        self.assertIn(EM.face_for_key(s, "apology")[1], ("shy", "loving", "pouting"))
        self.assertIn(EM.face_for_key(s, "refuse_stay")[1], ("disappointed", "sad"))

    def test_asking_to_leave_frightens_her(self):
        s = start_day1()
        self.assertIn(EM.face_for_key(s, "ask_about_leaving")[1], ("nervous", "scared", "possessive"))

    def test_high_obsession_is_possessive_not_angry(self):
        s = start_day1(trust=60, affection=60, obsession=85)
        self.assertEqual(EM.resting(s)[1], "possessive")
        self.assertEqual(EM.face_for(s, "love"), "possessive")
        self.assertEqual(EM.face_for(s, "fear"), "possessive")

    def test_horror_faces_are_gated(self):
        calm = start_day1(trust=60, suspicion=10, obsession=20)
        feel(calm, frustration=10, abandonment_fear=10)
        self.assertFalse(EM.dark_allowed(calm))
        self.assertEqual(EM.gate(calm, "threatening_03"), "cold")
        self.assertEqual(EM.gate(calm, "unhinged"), "possessive")
        self.assertEqual(EM.gate(calm, "smiling_sadistically"), "suspicious")
        # an earned moment unlocks them
        self.assertEqual(EM.gate(calm, "threatening_01", "caught_escaping"), "threatening_01")
        self.assertTrue(EM.face_for_key(calm, "caught_escaping")[1].startswith("threatening"))
        broken = start_day1(trust=15)
        self.assertTrue(EM.dark_allowed(broken))

    def test_model_suggestions_are_validated(self):
        s = start_day1(trust=60, suspicion=10, obsession=20)
        feel(s, frustration=10, abandonment_fear=10)
        default = mira_ai.choose_face(s, "kind")
        self.assertEqual(mira_ai.choose_face(s, "kind", "laser_eyes", "bliss"), default)  # both rejected
        self.assertEqual(mira_ai.choose_face(s, "kind", "smiling")[1], "happy")  # legacy id normalized
        self.assertEqual(mira_ai.choose_face(s, "kind", "threatening_03")[1], "cold")  # gated
        label, face = mira_ai.choose_face(s, "kind", None, "sadness")
        self.assertEqual(label, "sadness")
        self.assertIn(face, ("sad", "crying"))
        self.assertNotIn("menace", EM.GOEMOTIONS)  # the model cannot ask for a dark label

    def test_legacy_ids_normalize(self):
        for old, new in (("smiling", "happy"), ("worried", "nervous"), ("cold_expression", "cold"),
                         ("glowing_eyes", "threatening_02"), ("demonic_rage", "threatening_03")):
            self.assertEqual(SP.normalize(old), new)


class EndingTests(unittest.TestCase):
    def ready_for_final(self, obsession):
        s = at(start_day1(trust=85, affection=85, obsession=obsession), "night", "bedroom", day=7)
        M.wait(s)
        self.assertTrue(s["awaiting_final"])
        return s

    def check(self, s, key, art, lead, outcome):
        self.assertEqual(s["ending"]["key"], key)
        v = M.view(s)["ending"]
        self.assertEqual(v["key"], key)
        self.assertEqual(v["art"]["id"], art)
        self.assertEqual([x["id"] for x in v["lead_in"]], lead)
        self.assertEqual(v["outcome"], outcome)
        self.assertIsNone(M.view(s)["stage"]["mira"])
        return v

    def test_failure_trust(self):
        s = at(start_day1(trust=3), "morning", "kitchen")
        for _ in range(10):
            if s["ending"]:
                break
            M.apply(s, "rude")
        v = self.check(s, "failure_trust", "ending.failure_trust", ["ending_scene.kill_lunge"], "death")
        self.assertIn("killed", v["cause"])

    def test_failure_judgment(self):
        s = at(start_day1(trust=50, affection=50), "night", "bedroom", day=7)
        M.wait(s)
        v = self.check(s, "failure_judgment", "ending.failure_judgment", ["ending_scene.about_to_kill"], "death")
        self.assertIn("killed", v["cause"])

    def test_failure_obsession_is_captivity_not_death(self):
        s = self.ready_for_final(85)
        M.final_decision(s, "ask_leave")
        v = self.check(s, "failure_obsession", "ending.failure_obsession", ["ending_scene.about_to_chain"], "captivity")
        self.assertNotIn("kill", (v["text"] + v["cause"]).lower())
        self.assertIn("You live", v["text"])

    def test_devotion(self):
        s = self.ready_for_final(40)
        M.final_decision(s, "stay_forever")
        self.check(s, "devotion", "ending.devotion", ["activity.hug"], "together")

    def test_escape_shows_no_lead_in(self):
        s = at(start_day1(trust=90, affection=40, suspicion=0), "night", "foyer", day=3)
        s["inventory"] += ["bolt_cutters", "scratched_map"]
        self.assertTrue(M.activity(s)["asleep"])
        M.attempt_escape(s, roll=0.999)
        v = self.check(s, "escape", "ending.escape", [], "freedom")
        self.assertEqual(v["lead_in"], [])

    def test_mercy_the_last_goodbye(self):
        s = self.ready_for_final(40)
        M.final_decision(s, "ask_leave")
        v = self.check(s, "escape_blessing", "ending.mercy", ["activity.open_gate_ending"], "freedom")
        self.assertEqual(v["title"], "The Last Goodbye")
        self.assertEqual(v["lead_in"][0]["background"]["id"], "background.front_gate")

    def test_obsession_threshold_boundary(self):
        for obs, key in ((69, "escape_blessing"), (70, "failure_obsession")):
            s = self.ready_for_final(85)
            s["rel"]["obsession"] = obs
            M.final_decision(s, "ask_leave")
            self.assertEqual(s["ending"]["key"], key)

    def test_six_endings_six_illustrations(self):
        arts = {k: v["art"] for k, v in SP.ENDING_ART.items()}
        self.assertEqual(set(arts), {"failure_trust", "failure_judgment", "failure_obsession", "devotion",
                                     "escape", "escape_blessing"})
        self.assertEqual(len(set(arts.values())), 6)
        for k in arts:
            self.assertIn(k, M.ENDINGS)

    def test_first_ending_is_final(self):
        s = self.ready_for_final(85)
        M.final_decision(s, "ask_leave")
        M.end(s, "failure_trust")
        s["rel"]["trust"] = 1
        M.apply(s, "rude")
        self.assertEqual(s["ending"]["key"], "failure_obsession")

    def test_nothing_continues_after_an_ending(self):
        pid = "art-ended"
        s = game.new_game(pid, "Dara", seed=7)
        M.advance(s, 3); s.pop("pending_mira_event", None)
        at(s, "night", "foyer")
        M.end(s, "escape")
        before = copy.deepcopy({k: s[k] for k in ("rel", "clock", "room", "inventory")})
        for out in (M.move(s, "hallway"), M.search(s), M.wait(s), M.attempt_escape(s), M.choose(s, "compliment"),
                    M.final_decision(s, "stay_forever")):
            self.assertFalse(out["ok"])
        game.talk(s, pid, "Please, one more word")
        self.assertEqual(before, {k: s[k] for k in ("rel", "clock", "room", "inventory")})
        self.assertEqual(s["ending"]["key"], "escape")

    def test_final_line_uses_the_ending_face(self):
        pid = "art-final"
        s = game.new_game(pid, "Dara", seed=7)
        M.advance(s, 3); s.pop("pending_mira_event", None)
        at(s, "night", "bedroom", day=7)
        s["rel"].update(trust=85, affection=85, obsession=85)
        game.wait(s, pid)
        self.assertTrue(s["awaiting_final"])
        game.choice(s, pid, "ask_leave")  # the /final endpoint goes through game.choice
        self.assertEqual(s["last_line"]["ending"], "failure_obsession")
        self.assertEqual(s["last_line"]["expression"], "unhinged")
        s2 = game.new_game("art-final2", "Dara", seed=7)
        M.end(s2, "escape")
        game._finish(s2, "art-final2", {"ok": True})
        self.assertEqual(s2["last_line"]["speaker"], "Narrator")


class SaveCompatibilityTests(unittest.TestCase):
    def test_v2_save_line_gets_new_art(self):
        s = start_day1()
        s["schema"] = 2
        s["last_line"] = {"speaker": "Mira", "text": "Hi.", "expression": "smiling", "mood": "happy",
                          "portrait": "/assets/mira-library/sheet.png", "source": "fallback", "action": 0}
        keep = copy.deepcopy({k: s[k] for k in ("rel", "inventory", "clock", "room", "flags")})
        migrations.migrate_state(s)
        self.assertEqual(s["schema"], migrations.STATE_SCHEMA_VERSION)
        self.assertEqual(s["last_line"]["expression"], "happy")
        self.assertEqual(s["last_line"]["portrait"], "/assets/7-days/expressions/mira_happy.png")
        self.assertIsNone(s["last_line"]["scene"])
        self.assertEqual(keep, {k: s[k] for k in ("rel", "inventory", "clock", "room", "flags")})
        v = M.view(s)
        self.assertTrue(A.exists(v["stage"]["background"]["id"]))

    def test_v1_fixture_loads_with_the_new_stage(self):
        s = migrations.migrate_state(json.loads(FIXTURE.read_text(encoding="utf-8")))
        v = M.view(s)
        self.assertIn("stage", v)
        self.assertTrue(A.exists(v["stage"]["background"]["id"]))
        if v["stage"]["mira"]:
            self.assertTrue(A.exists(v["stage"]["mira"]["id"]))

    def test_old_ending_save_gets_current_text_and_art(self):
        s = start_day1()
        s["ending"] = {"type": "failure", "key": "failure_obsession", "title": "Old", "text": "She killed you.",
                       "cause": "old"}
        v = M.view(s)["ending"]
        self.assertEqual(v["art"]["id"], "ending.failure_obsession")
        self.assertNotIn("killed", v["text"])

    def test_new_game_is_current_schema_with_a_stage(self):
        s = game.new_game("art-new", "Dara", seed=3)
        self.assertEqual(s["schema"], migrations.STATE_SCHEMA_VERSION)
        v = M.view(s)
        self.assertEqual(v["stage"]["background"]["id"], "background.bedroom")
        self.assertEqual(v["stage"]["mira"]["id"], "expression.happy")


class AIBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.pid = "art-ai"
        self.s = game.new_game(self.pid, "Dara", seed=7)

    def test_mock_provider_gives_a_valid_face(self):
        out = game.talk(self.s, self.pid, "Tell me about the garden.")
        line = out["view"]["last_line"]
        self.assertIn(line["expression"], SP.EXPRESSIONS)
        self.assertTrue(line["emotion"] is None or line["emotion"] in EM.LABELS)
        self.assertEqual(out["view"]["stage"]["mira"]["id"], f"expression.{line['expression']}")

    def test_provider_failure_still_draws_her(self):
        with mock.patch.object(llm, "call_model", return_value=None):
            out = game.talk(self.s, self.pid, "Who are you?")
        self.assertEqual(out["view"]["last_line"]["source"], "fallback")
        self.assertTrue(A.exists(out["view"]["stage"]["mira"]["id"]))

    def test_model_emotion_maps_and_cannot_touch_state(self):
        fake = json.dumps({"reply": "Mm. That's sweet.", "emotion": "joy", "intent": "neutral",
                           "trust": 100, "affection": 100, "ending": "devotion", "inventory": ["bolt_cutters"]})
        before = dict(self.s["rel"])
        with mock.patch.object(llm, "call_model", return_value=fake):
            out = game.talk(self.s, self.pid, "The weather is nice")
        line = out["view"]["last_line"]
        self.assertEqual(line["source"], "ai")
        self.assertEqual(line["emotion"], "joy")
        self.assertIn(line["expression"], ("neutral", "happy", "playful"))
        self.assertIsNone(self.s["ending"])
        self.assertNotIn("bolt_cutters", self.s["inventory"])
        for stat in ("trust", "affection"):
            self.assertLess(self.s["rel"][stat], 100)
            self.assertLessEqual(abs(self.s["rel"][stat] - before[stat]), 10)

    def test_model_horror_face_is_gated(self):
        self.s["rel"].update(trust=60, suspicion=10, obsession=20)
        feel(self.s, frustration=10, abandonment_fear=10)
        fake = json.dumps({"reply": "Of course, darling.", "expression": "threatening_03", "intent": "neutral"})
        with mock.patch.object(llm, "call_model", return_value=fake):
            out = game.talk(self.s, self.pid, "Good morning")
        self.assertEqual(out["view"]["last_line"]["expression"], "cold")


if __name__ == "__main__":
    unittest.main()
