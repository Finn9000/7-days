// Mira's voice controller (src/voice.ts) with a fake server and a fake <audio>: every playback rule.
import { test } from "node:test";
import assert from "node:assert/strict";

const { MiraVoice } = await import("./.build/voice.js");
const tick = () => new Promise((r) => setTimeout(r, 5));

function setup({ available = true, speak = () => ({ ok: true, blob: "mp3" }), block = false, store = new Map() } = {}) {
  const calls = [], audios = [], revoked = [];
  const fetch = async (url, opts = {}) => {
    calls.push({ url, body: opts.body ? JSON.parse(opts.body) : null, signal: opts.signal });
    if (url.endsWith("/status")) return { ok: true, json: async () => ({ available, reason: available ? "ok" : "disabled" }) };
    const out = await speak(JSON.parse(opts.body), opts.signal);
    if (opts.signal?.aborted) throw Object.assign(new Error("aborted"), { name: "AbortError" });
    return { ok: out.ok, status: out.status ?? 200, json: async () => ({ error: out.error }), blob: async () => ({ size: out.blob ? 10 : 0, id: out.blob }) };
  };
  const createAudio = () => {
    const a = { src: "", volume: 1, onended: null, onerror: null, paused: true, plays: 0,
      play() { a.plays++; if (block) return Promise.reject(Object.assign(new Error("x"), { name: "NotAllowedError" })); a.paused = false; return Promise.resolve(); },
      pause() { a.paused = true; }, end() { a.onended?.(); } };
    audios.push(a); return a;
  };
  let n = 0;
  const v = new MiraVoice({ fetch, createAudio, objectUrl: (b) => `blob:${b.id}:${++n}`, revokeUrl: (u) => revoked.push(u),
    storage: { getItem: (k) => store.get(k) ?? null, setItem: (k, val) => store.set(k, val) } });
  return { v, calls, audios, revoked, store, speakCalls: () => calls.filter((c) => c.url.endsWith("/speak")) };
}

test("voice unavailable on the server: no speech requests at all (text only)", async () => {
  const { v, speakCalls } = setup({ available: false });
  await v.say("s1", "line1");
  assert.equal(v.state, "unavailable");
  assert.equal(speakCalls().length, 0);
});

test("a new line is requested by id only, then plays; the browser never sends text, voice or key", async () => {
  const { v, speakCalls, audios } = setup();
  await v.say("s1", "line1");
  assert.deepEqual(speakCalls()[0].body, { session_id: "s1", line_id: "line1" });
  assert.equal(audios.length, 1);
  assert.equal(v.state, "speaking");
  audios[0].end();
  assert.equal(v.state, "finished");
});

test("rerenders with the same line never replay it", async () => {
  const { v, speakCalls, audios } = setup();
  await v.say("s1", "line1"); await v.say("s1", "line1"); await v.say("s1", "line1");
  assert.equal(speakCalls().length, 1);
  assert.equal(audios.length, 1);
});

test("a newer line cancels the older request and its audio never plays", async () => {
  let release;
  const slow = new Promise((r) => { release = r; });
  const { v, audios, speakCalls } = setup({ speak: async (body) => (body.line_id === "old" ? (await slow, { ok: true, blob: "old" }) : { ok: true, blob: "new" }) });
  const first = v.say("s1", "old");
  await tick();
  await v.say("s1", "new");
  release(); await first; await tick();
  assert.equal(speakCalls()[0].signal.aborted, true);
  assert.equal(audios.length, 1);
  assert.match(audios[0].src, /^blob:new/);
});

test("only one line plays at a time: a new line stops the one speaking", async () => {
  const { v, audios } = setup();
  await v.say("s1", "a"); await v.say("s1", "b");
  assert.equal(audios[0].paused, true);
  assert.equal(audios[1].paused, false);
});

test("replay reuses the audio already fetched (no new generation)", async () => {
  const { v, speakCalls, audios } = setup();
  await v.say("s1", "a");
  v.replay(); await tick();
  assert.equal(speakCalls().length, 1);
  assert.equal(audios.length, 2);
  assert.equal(audios[1].src, audios[0].src);
});

test("skip stops the voice and leaves the line; stop on leaving the game", async () => {
  const { v, audios } = setup();
  await v.say("s1", "a");
  v.skip();
  assert.equal(audios[0].paused, true);
  assert.equal(v.state, "finished");
  await v.say("s1", "b");
  v.reset();
  assert.equal(audios[1].paused, true);
  assert.equal(v.lineId, null);
});

test("mute and volume apply live and persist", async () => {
  const store = new Map();
  const { v, audios } = setup({ store });
  await v.say("s1", "a");
  v.update({ volume: 0.4 });
  assert.equal(audios[0].volume, 0.4);
  v.update({ muted: true });
  assert.equal(audios[0].volume, 0);
  v.update({ volume: 7 });
  assert.equal(v.settings.volume, 1); // clamped
  assert.deepEqual(JSON.parse(store.get("sevenDays.voice")), { enabled: true, muted: true, volume: 1 });
  const again = setup({ store }).v;
  assert.equal(again.settings.muted, true);
});

test("turning the voice off stops it and makes no further requests", async () => {
  const { v, speakCalls, audios } = setup();
  await v.say("s1", "a");
  v.update({ enabled: false });
  assert.equal(audios[0].paused, true);
  await v.say("s1", "b");
  assert.equal(speakCalls().length, 1);
  assert.equal(v.state, "off");
});

test("server failure: a quiet 'voice unavailable' state, nothing thrown", async () => {
  const { v } = setup({ speak: () => ({ ok: false, status: 503, error: "quota" }) });
  await v.say("s1", "a");
  assert.equal(v.state, "failed");
  assert.equal(v.reason, "quota");
});

test("network failure and blocked autoplay never throw", async () => {
  const { v } = setup({ speak: () => { throw new TypeError("Failed to fetch"); } });
  await v.say("s1", "a");
  assert.equal(v.state, "failed");
  const b = setup({ block: true });
  await b.v.say("s1", "a");
  assert.equal(b.v.state, "blocked"); // shown as "Tap ▶ to hear her"; Replay plays it after a click
});

test("old audio is released after a few lines", async () => {
  const { v, revoked } = setup();
  for (let i = 0; i < 9; i++) await v.say("s1", `l${i}`);
  assert.equal(revoked.length, 3);
});
