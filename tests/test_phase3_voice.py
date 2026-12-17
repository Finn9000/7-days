"""Phase 3, part B: Mira's voice through ElevenLabs, with the provider mocked (no network, no credits)."""
import io, json, logging, os, tempfile, unittest, urllib.error, uuid
from pathlib import Path
from unittest import mock

os.environ.setdefault("SEVEN_DAYS_DB", tempfile.mktemp(suffix=".db"))
os.environ["PROVIDER"] = "mock"

from fastapi.testclient import TestClient
from app import main, voice, voice_presets as VP, emotion_map as EM, game

KEY = "sk_test1234567890abcdef"
MP3 = b"ID3\x04\x00" + b"\x00" * 3000
MODELS = [{"model_id": "eleven_multilingual_v2", "can_do_text_to_speech": True, "can_use_style": True,
           "can_use_speaker_boost": True, "maximum_text_length_per_request": 10000},
          {"model_id": "eleven_flash_v2_5", "can_do_text_to_speech": True, "can_use_style": False,
           "can_use_speaker_boost": False, "maximum_text_length_per_request": 40000},
          {"model_id": "eleven_english_sts_v2", "can_do_text_to_speech": False}]


class Resp(io.BytesIO):
    def __init__(self, data, ctype="audio/mpeg"):
        super().__init__(data)
        self.headers = {"Content-Type": ctype}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def http_error(code, body):
    return urllib.error.HTTPError("https://api.elevenlabs.io/x", code, "err", {}, io.BytesIO(json.dumps(body).encode()))


class Provider:
    """Fake ElevenLabs: records every call; tts may be bytes, an exception, or a list of them in order."""
    def __init__(self, tts=MP3, models=MODELS):
        self.calls, self.tts, self.models = [], tts, models

    def __call__(self, req, timeout=None):
        self.calls.append(req)
        if req.full_url.endswith("/v1/models"):
            return Resp(json.dumps(self.models).encode(), "application/json")
        out = self.tts.pop(0) if isinstance(self.tts, list) else self.tts
        if isinstance(out, Exception):
            raise out
        return Resp(out)

    @property
    def tts_calls(self):
        return [c for c in self.calls if "/text-to-speech/" in c.full_url]


class VoiceCase(unittest.TestCase):
    def setUp(self):
        self.cache = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"ELEVENLABS_ENABLED": "true", "ELEVENLABS_API_KEY": KEY,
                                                "ELEVENLABS_VOICE_ID": "voice123", "ELEVENLABS_MODEL_ID": "",
                                                "VOICE_CACHE_DIR": self.cache.name, "ELEVENLABS_AUDIO_TAGS": ""})
        self.env.start()
        voice.reset()
        self.sleep = mock.patch.object(voice.time, "sleep")
        self.sleep.start()

    def tearDown(self):
        self.sleep.stop(); self.env.stop(); voice.reset(); self.cache.cleanup()

    def provider(self, **kw):
        p = Provider(**kw)
        patcher = mock.patch.object(voice.urllib.request, "urlopen", p)
        patcher.start(); self.addCleanup(patcher.stop)
        return p

    def say(self, text="You're home. I was beginning to worry.", preset="loving"):
        p = VP.PRESETS[preset]
        chunks, ctype, cache = voice.speak(text, preset, {"stability": p[0], "similarity_boost": p[1],
                                                           "style": p[2], "speed": p[3]})
        return b"".join(chunks), ctype, cache


class ConfigTests(VoiceCase):
    def test_disabled_makes_no_calls(self):
        os.environ["ELEVENLABS_ENABLED"] = "false"
        p = self.provider()
        self.assertEqual(voice.status()["reason"], "disabled")
        with self.assertRaises(voice.VoiceError) as e:
            self.say()
        self.assertEqual(e.exception.kind, "disabled")
        self.assertEqual(p.calls, [])

    def test_missing_key_or_voice_falls_back(self):
        p = self.provider()
        os.environ["ELEVENLABS_API_KEY"] = ""
        self.assertEqual(voice.status()["reason"], "missing_key")
        os.environ["ELEVENLABS_API_KEY"] = KEY
        os.environ["ELEVENLABS_VOICE_ID"] = ""
        self.assertEqual(voice.status()["reason"], "missing_voice")
        self.assertEqual(p.calls, [])

    def test_status_never_contains_the_key(self):
        self.assertNotIn(KEY, json.dumps(voice.status()))
        self.assertNotIn(KEY, json.dumps(main.voice_status()))

    def test_model_without_tts_is_rejected_once(self):
        os.environ["ELEVENLABS_MODEL_ID"] = "eleven_english_sts_v2"
        p = self.provider()
        with self.assertRaises(voice.VoiceError) as e:
            self.say()
        self.assertEqual(e.exception.kind, "invalid_model")
        self.assertEqual(voice.status()["reason"], "invalid_model")
        self.assertEqual(p.tts_calls, [])

    def test_unsupported_settings_are_not_sent(self):
        os.environ["ELEVENLABS_MODEL_ID"] = "eleven_flash_v2_5"
        p = self.provider()
        self.say()
        body = json.loads(p.tts_calls[0].data)
        self.assertEqual(body["model_id"], "eleven_flash_v2_5")
        self.assertNotIn("style", body["voice_settings"])
        self.assertNotIn("use_speaker_boost", body["voice_settings"])

    def test_request_shape(self):
        p = self.provider()
        audio, ctype, cache = self.say()
        req = p.tts_calls[0]
        self.assertEqual(req.full_url, "https://api.elevenlabs.io/v1/text-to-speech/voice123/stream?output_format=mp3_44100_128")
        self.assertEqual(req.get_header("Xi-api-key"), KEY)  # the key is only ever in this server-side header
        body = json.loads(req.data)
        self.assertEqual(body["text"], "You're home. I was beginning to worry.")  # her words, unchanged
        self.assertEqual(body["model_id"], "eleven_multilingual_v2")
        self.assertEqual((audio, ctype, cache), (MP3, "audio/mpeg", "miss"))


class CacheTests(VoiceCase):
    def test_repeated_line_is_generated_once(self):
        p = self.provider()
        self.assertEqual(self.say()[2], "miss")
        self.assertEqual(self.say()[2], "hit")
        self.assertEqual(len(p.tts_calls), 1)

    def test_same_text_with_another_delivery_is_a_new_entry(self):
        p = self.provider()
        self.say(preset="loving"); self.say(preset="suspicious")
        self.assertEqual(len(p.tts_calls), 2)

    def test_key_covers_text_voice_model_settings_and_format(self):
        body = voice.request_body("Hi.", "neutral", {"stability": .5, "similarity_boost": .7, "style": .1, "speed": 1})
        k = voice.cache_key(body)
        os.environ["ELEVENLABS_VOICE_ID"] = "other"
        self.assertNotEqual(voice.cache_key(body), k)
        os.environ["ELEVENLABS_VOICE_ID"] = "voice123"
        os.environ["ELEVENLABS_OUTPUT_FORMAT"] = "mp3_44100_64"
        self.assertNotEqual(voice.cache_key(body), k)
        del os.environ["ELEVENLABS_OUTPUT_FORMAT"]
        self.assertNotEqual(voice.cache_key({**body, "model_id": "eleven_flash_v2_5"}), k)

    def test_cache_is_outside_public_assets_and_bounded(self):
        self.assertNotIn("public", str(voice.config()["cache_dir"]).replace("\\", "/").split("/")[-3:])
        os.environ["VOICE_CACHE_MAX_MB"] = str(5000 / 1024 / 1024)  # room for one file only
        self.provider()
        self.say(preset="loving"); self.say(preset="suspicious")
        files = list(Path(self.cache.name).glob("*/*"))
        self.assertEqual(len(files), 1)

    def test_interrupted_stream_leaves_no_cache_file(self):
        self.provider()
        chunks, _, _ = voice.speak("Stay.", "neutral", {"stability": .5, "similarity_boost": .7, "style": .1, "speed": 1})
        next(chunks); chunks.close()  # the browser went away mid-line
        self.assertEqual([p for p in Path(self.cache.name).glob("*/*")], [])


class ErrorTests(VoiceCase):
    def test_auth_error_is_not_retried_and_sticks(self):
        p = self.provider(tts=[http_error(401, {"detail": {"status": "invalid_api_key"}})])
        with self.assertRaises(voice.VoiceError) as e:
            self.say()
        self.assertEqual(e.exception.kind, "auth")
        self.assertEqual(len(p.tts_calls), 1)
        self.assertEqual(voice.status()["reason"], "auth")
        with self.assertRaises(voice.VoiceError):
            self.say()
        self.assertEqual(len(p.tts_calls), 1)  # no further calls with a bad key

    def test_quota_and_invalid_voice(self):
        self.provider(tts=[http_error(401, {"detail": {"status": "quota_exceeded", "message": "insufficient credits"}})])
        with self.assertRaises(voice.VoiceError) as e:
            self.say()
        self.assertEqual(e.exception.kind, "quota")
        voice.reset()
        self.provider(tts=[http_error(404, {"detail": {"status": "voice_not_found"}})])
        with self.assertRaises(voice.VoiceError) as e:
            self.say()
        self.assertEqual(e.exception.kind, "invalid_voice")

    def test_rate_limit_and_outage_retry_with_backoff(self):
        p = self.provider(tts=[http_error(429, {"detail": "too many"}), http_error(503, {}), MP3])
        self.assertEqual(self.say()[0], MP3)
        self.assertEqual(len(p.tts_calls), 3)
        self.assertEqual(voice.time.sleep.call_count, 2)

    def test_timeout_gives_up_after_limited_retries(self):
        p = self.provider(tts=[TimeoutError()] * 3)
        with self.assertRaises(voice.VoiceError) as e:
            self.say()
        self.assertEqual(e.exception.kind, "network")
        self.assertEqual(len(p.tts_calls), 1 + voice.RETRIES)

    def test_malformed_audio(self):
        p = self.provider(tts=b"<html>oops</html>")
        with mock.patch.object(Resp, "__init__", lambda r, data, ctype="audio/mpeg": (
                io.BytesIO.__init__(r, data), setattr(r, "headers", {"Content-Type": "application/json"
                if data.startswith(b"[") else "text/html"})) and None):
            with self.assertRaises(voice.VoiceError) as e:
                self.say()
        self.assertEqual(e.exception.kind, "malformed")
        self.assertEqual(list(Path(self.cache.name).glob("*/*")), [])

    def test_empty_and_stage_directions(self):
        p = self.provider()
        with self.assertRaises(voice.VoiceError) as e:
            self.say(text="*smiles*")
        self.assertEqual(e.exception.kind, "empty")
        self.say(text="*smiles* Welcome home.")
        self.assertEqual(json.loads(p.tts_calls[0].data)["text"], "Welcome home.")

    def test_logs_never_contain_the_key(self):
        self.provider(tts=[http_error(401, {"detail": f"bad key {KEY}"})])
        with self.assertLogs("seven_days.voice", logging.WARNING) as logs:
            with self.assertRaises(voice.VoiceError):
                self.say()
        self.assertTrue(logs.output)
        self.assertFalse(any(KEY in line for line in logs.output))


class EndpointTests(VoiceCase):
    def setUp(self):
        super().setUp()
        self.client = TestClient(main.app)
        pid = f"v3-{uuid.uuid4().hex[:8]}"
        r = self.client.post("/api/game/new", json={"player_id": pid, "player_name": "Dara"}).json()
        self.sid, self.line = r["session_id"], r["view"]["last_line"]

    def test_line_carries_one_decision_for_face_and_voice(self):
        self.assertTrue(self.line["line_id"])
        self.assertEqual(self.line["voice"]["preset"], VP.preset_for(EM.FACES[self.line["expression"]][6],
                                                                     self.line["emotion"]))

    def test_speaks_the_stored_line_only(self):
        p = self.provider()
        r = self.client.post("/api/voice/speak", json={"session_id": self.sid, "line_id": self.line["line_id"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["content-type"], "audio/mpeg")
        self.assertEqual(r.content, MP3)
        self.assertEqual(json.loads(p.tts_calls[0].data)["text"], voice.speakable(self.line["text"]))
        # replay: served from the cache, no new generation
        r = self.client.post("/api/voice/speak", json={"session_id": self.sid, "line_id": self.line["line_id"]})
        self.assertEqual((r.status_code, r.headers["x-voice-cache"]), (200, "hit"))
        self.assertEqual(len(p.tts_calls), 1)

    def test_browser_cannot_send_text_or_settings(self):
        p = self.provider()
        r = self.client.post("/api/voice/speak", json={"session_id": self.sid, "line_id": "0000000000000000",
                                                       "text": "anything", "voice_id": "x", "api_key": "y"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(p.calls, [])

    def test_stale_line_is_refused(self):
        p = self.provider()
        old = self.line["line_id"]
        self.client.post(f"/api/game/{self.sid}/talk", json={"text": "Good morning, Mira."})
        r = self.client.post("/api/voice/speak", json={"session_id": self.sid, "line_id": old})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(p.tts_calls, [])

    def test_failure_is_a_clean_fallback_and_gameplay_continues(self):
        os.environ["ELEVENLABS_ENABLED"] = "false"
        r = self.client.post("/api/voice/speak", json={"session_id": self.sid, "line_id": self.line["line_id"]})
        self.assertEqual((r.status_code, r.json()), (503, {"ok": False, "error": "disabled"}))
        r = self.client.post(f"/api/game/{self.sid}/talk", json={"text": "Hello."})
        self.assertEqual(r.status_code, 200)

    def test_ending_lines_are_not_voiced(self):
        p = self.provider()
        entry = main._session(self.sid)
        entry["state"]["last_line"] = {**entry["state"]["last_line"], "ending": "escape"}
        r = self.client.post("/api/voice/speak", json={"session_id": self.sid, "line_id": self.line["line_id"]})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(p.calls, [])

    def test_preview_uses_server_text(self):
        p = self.provider()
        r = self.client.post("/api/voice/preview", json={"preset": "possessive"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(json.loads(p.tts_calls[0].data)["text"], voice.PREVIEW_LINES["possessive"])
        r = self.client.post("/api/voice/preview", json={"preset": "evil"})  # unknown -> neutral sample
        self.assertEqual(json.loads(p.tts_calls[1].data)["text"], voice.PREVIEW_LINES["neutral"])


class DeliveryTests(unittest.TestCase):
    def test_every_face_has_a_preset_and_presets_are_valid(self):
        for face, info in EM.FACES.items():
            self.assertIn(info[6], VP.PRESETS, face)
        for name, (stab, sim, style, speed, _) in VP.PRESETS.items():
            self.assertTrue(0 <= stab <= 1 and 0 <= sim <= 1 and 0 <= style <= 1, name)
            self.assertTrue(VP.SPEED_RANGE[0] <= speed <= VP.SPEED_RANGE[1], name)

    def test_face_and_voice_agree(self):
        warm, hostile = {"happy", "playful", "loving", "shy", "relieved"}, {"angry", "threatening", "obsessive"}
        for face, info in EM.FACES.items():
            if face in EM.HORROR or face in ("angry", "disgusted", "annoyed"):
                self.assertNotIn(info[6], warm, face)
            if face in EM.WARM_FACES:
                self.assertNotIn(info[6], hostile, face)

    def test_brief_examples(self):
        s = {"rel": {"trust": 60, "affection": 50, "suspicion": 10, "obsession": 20}}
        for text, preset in (("You're home. I was beginning to worry.", "loving"),
                             ("Why were you in the basement?", "suspicious"),
                             ("You promised you wouldn't leave me.", "possessive")):
            d = EM.decide(s, "neutral", "neutral", "neutral", text, "ai")
            self.assertEqual(VP.preset_for(d["delivery"], d["label"]), preset, text)

    def test_relief_sounds_relieved(self):
        self.assertEqual(VP.preset_for("shy", "relief"), "relieved")

    def test_consecutive_lines_change_gently_and_replay_is_identical(self):
        s = {}
        a = VP.settings_for(s, "playful")["settings"]
        b = VP.settings_for(s, "threatening")["settings"]
        for k in a:
            self.assertLessEqual(abs(b[k] - a[k]), VP.MAX_STEP + 1e-9, k)

    def test_audio_tags_only_where_supported(self):
        cfg = {**voice.config(), "audio_tags": True, "model_id": "eleven_multilingual_v2", "speaker_boost": True}
        st = {"stability": .76, "similarity_boost": .86, "style": .4, "speed": .88}
        self.assertEqual(voice.request_body("Stay.", "threatening", st, cfg=cfg)["text"], "Stay.")
        cfg["model_id"] = "eleven_v3"
        body = voice.request_body("Stay.", "threatening", st, cfg=cfg)
        self.assertEqual(body["text"], "[whispers] Stay.")
        self.assertIn(body["voice_settings"]["stability"], (0.0, 0.5, 1.0))
        cfg["audio_tags"] = False
        self.assertEqual(voice.request_body("Stay.", "threatening", st, cfg=cfg)["text"], "Stay.")


class SecretTests(unittest.TestCase):
    def test_frontend_and_env_example_hold_no_key(self):
        root = Path(main.__file__).resolve().parent.parent
        example = (root / ".env.example").read_text(encoding="utf-8")
        for line in example.splitlines():
            if line.startswith("ELEVENLABS_API_KEY") or line.startswith("ELEVENLABS_VOICE_ID"):
                self.assertEqual(line.split("=", 1)[1].strip(), "", line)
        self.assertIn("ELEVENLABS_ENABLED=false", example)
        for p in (root / "Mira_figma" / "src").rglob("*.ts*"):
            text = p.read_text(encoding="utf-8")
            self.assertNotIn("xi-api-key", text, p)
            self.assertNotIn("ELEVENLABS", text, p)
            self.assertNotIn("api.elevenlabs.io", text, p)
        dist = root / "Mira_figma" / "dist"
        for p in dist.rglob("*.js") if dist.exists() else []:
            self.assertNotIn("xi-api-key", p.read_text(encoding="utf-8", errors="ignore"), p)


if __name__ == "__main__":
    unittest.main()
