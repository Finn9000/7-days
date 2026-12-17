// The audio director (src/audio.ts) with a fake browser: no real sound, but every rule it promises.
import { test } from "node:test";
import assert from "node:assert/strict";

const created = [];
class FakeAudio {
  set volume(v) { if (v < 0 || v > 1) throw new RangeError("IndexSizeError"); this._v = v; }
  get volume() { return this._v; }
  constructor(src) { this.src = src; this._v = 1; this.loop = false; this.paused = true; this.plays = 0; this.handlers = {}; created.push(this); }
  play() { this.plays += 1; this.paused = false; return FakeAudio.block ? Promise.reject(new Error("NotAllowedError")) : Promise.resolve(); }
  pause() { this.paused = true; }
  addEventListener(name, fn) { this.handlers[name] = fn; }
  end() { this.handlers.ended?.(); }
}
const listeners = {};
const store = new Map();
globalThis.window = { addEventListener: (name, fn) => { listeners[name] = fn; } };
globalThis.Audio = FakeAudio;
globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) };
let reduced = false;
globalThis.matchMedia = () => ({ matches: reduced });
globalThis.requestAnimationFrame = (fn) => setTimeout(() => fn(performance.now() + 10_000), 0);
globalThis.cancelAnimationFrame = (id) => clearTimeout(id);
let manifest = { files: { "ambience/hallway.ogg": {}, "ambience/kitchen.ogg": {}, "ui/click.ogg": {}, "ending/blood_sting.ogg": {}, "voice/mira_murmur.ogg": {} } };
globalThis.fetch = async () => ({ ok: true, json: async () => manifest });

const { audio, CUES, ambienceFor, ENDING_CUE } = await import("./.build/audio.js");
const tick = () => new Promise((r) => setTimeout(r, 5));

test("every cue has a file path under a known folder, and every ending presentation has a cue", () => {
  for (const [id, c] of Object.entries(CUES)) assert.match(c.file, /^(ambience|music|ui|room|voice|ending)\/[a-z_]+\.ogg$/, id);
  for (const p of ["blood", "chains", "embrace", "dawn", "farewell"]) assert.ok(CUES[ENDING_CUE[p]], p);
});

test("nothing plays before the first gesture (blocked autoplay), then the wanted loop starts", async () => {
  await audio.init();
  assert.equal(audio.hasSound, true);
  audio.loop("ambience", "ambience.hallway");
  assert.equal(audio.play("ui.click"), false);
  assert.equal(created.length, 0);
  listeners.pointerdown();
  await tick();
  assert.equal(created.length, 1);
  assert.match(created[0].src, /ambience\/hallway\.ogg$/);
  assert.equal(created[0].loop, true);
});

test("asking for the loop already playing (a rerender) never restarts it", async () => {
  const before = created.length;
  for (let i = 0; i < 5; i++) audio.loop("ambience", "ambience.hallway");
  await tick();
  assert.equal(created.length, before);
  assert.equal(created[0].plays, 1);
});

test("changing room crossfades to one new loop and stops the old one", async () => {
  audio.loop("ambience", "ambience.kitchen");
  await tick(); await tick();
  const kitchen = created.at(-1);
  assert.match(kitchen.src, /kitchen/);
  assert.equal(created[0].paused, true);
});

test("a loop superseded while it is still starting never fades in", async () => {
  let release;
  const slow = new Promise((r) => { release = r; });
  const realPlay = FakeAudio.prototype.play;
  FakeAudio.prototype.play = function () { this.plays += 1; this.paused = false; return slow; };
  audio.loop("ambience", "ambience.hallway");   // starts, but play() has not resolved yet
  const starting = created.at(-1);
  FakeAudio.prototype.play = realPlay;
  audio.loop("ambience", "ambience.kitchen");   // the player moved on at once
  release();
  await tick(); await tick();
  assert.equal(starting.volume, 0);
  assert.equal(starting.paused, true);
  audio.loop("ambience", "ambience.kitchen");
});

test("a cue without an installed file is a silent no-op", () => {
  const before = created.length;
  audio.loop("music", "music.title");
  assert.equal(audio.play("room.door"), false);
  assert.equal(created.length, before);
});

test("one-shots do not overlap or repeat inside their cooldown", async () => {
  assert.equal(audio.play("voice.mira"), true);
  assert.equal(audio.play("voice.mira"), false); // still playing
  created.at(-1).end();
  assert.equal(audio.play("voice.mira"), false); // cooldown 400 ms
});

test("mute silences one-shots and fades loops to zero; volume persists", async () => {
  audio.update({ muted: true });
  assert.equal(audio.play("ui.click"), false);
  await tick();
  assert.equal(created.find((a) => /kitchen/.test(a.src)).volume, 0);
  assert.equal(JSON.parse(store.get("sevenDays.audio")).muted, true);
  audio.update({ muted: false, master: 0.5 });
  assert.equal(JSON.parse(store.get("sevenDays.audio")).master, 0.5);
});

test("gentle mode skips the harsh ending sounds", () => {
  audio.update({ gentle: true });
  assert.equal(audio.play("ending.blood"), false);
  audio.update({ gentle: false });
  assert.equal(audio.play("ending.blood"), true);
});

test("fades survive animation frames stamped before the fade began", async () => {
  const raf = globalThis.requestAnimationFrame;
  let calls = 0;
  globalThis.requestAnimationFrame = (fn) => setTimeout(() => fn(calls++ === 0 ? performance.now() - 500 : performance.now() + 10_000), 0);
  audio.loop("ambience", "ambience.hallway");
  await tick(); await tick(); await tick();
  globalThis.requestAnimationFrame = raf;
  const el = created.at(-1);
  assert.match(el.src, /hallway/);
  assert.ok(el.volume > 0 && el.volume <= 1, `volume ${el.volume}`);
});

test("ambience follows the room, with a night bed", () => {
  assert.equal(ambienceFor("hallway", "afternoon"), "ambience.hallway");
  assert.equal(ambienceFor("hallway", "night"), "ambience.night");
  assert.equal(ambienceFor("basement", "night"), "ambience.basement");
  assert.equal(ambienceFor(null, "night"), null);
});
