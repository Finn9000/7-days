/**
 * Audio, ready for sound files that do not exist yet.
 *
 * Every sound the game can make is a named cue (CUES). A cue plays only if its file is listed in
 * /assets/7-days/audio/manifest.json; until then every call is a silent no-op, so the game is
 * unchanged. To add sound, drop files under Mira_figma/public/assets/7-days/audio/ and list them:
 *   { "version": 1, "files": { "ambience/hallway.ogg": { "license": "...", "source": "..." } } }
 *
 * Rules this module keeps:
 * - Loops (ambience, music) never restart on a rerender: asking for the cue already playing does nothing.
 * - Changing loops crossfades; one ambience and one music track at a time.
 * - One-shots don't stack: a cue already playing, or played within its cooldown, is skipped.
 * - Nothing plays before the first user gesture (browsers block autoplay); loops asked for earlier
 *   start then. Settings (volumes, mute, gentle mode) persist in localStorage.
 * - Gentle mode (default on with prefers-reduced-motion) skips the harsh ending sounds and lowers loops.
 * - Files load only when first needed, never at startup.
 */

export type Channel = "ambience" | "music" | "sfx" | "ui" | "voice";
export type Cue = { file: string; channel: Channel; loop?: boolean; volume?: number; cooldownMs?: number; harsh?: boolean };

const ROOMS = ["bedroom", "living_room", "kitchen", "hallway", "storage_room", "basement", "foyer", "garden"] as const;

export const CUES: Record<string, Cue> = {
  ...Object.fromEntries(ROOMS.map((r) => [`ambience.${r}`, { file: `ambience/${r}.ogg`, channel: "ambience", loop: true }])),
  "ambience.night": { file: "ambience/night.ogg", channel: "ambience", loop: true },
  "music.title": { file: "music/title.ogg", channel: "music", loop: true },
  "music.days": { file: "music/days.ogg", channel: "music", loop: true, volume: 0.6 },
  "music.ending_dark": { file: "music/ending_dark.ogg", channel: "music", loop: true },
  "music.ending_light": { file: "music/ending_light.ogg", channel: "music", loop: true },
  "ui.click": { file: "ui/click.ogg", channel: "ui", cooldownMs: 60, volume: 0.5 },
  "ui.panel_open": { file: "ui/panel_open.ogg", channel: "ui", cooldownMs: 150 },
  "ui.panel_close": { file: "ui/panel_close.ogg", channel: "ui", cooldownMs: 150 },
  "ui.notice": { file: "ui/notice.ogg", channel: "ui", cooldownMs: 800 },
  "room.door": { file: "room/door.ogg", channel: "sfx", cooldownMs: 600 },
  "room.search": { file: "room/search.ogg", channel: "sfx", cooldownMs: 600 },
  "room.locked": { file: "room/locked.ogg", channel: "sfx", cooldownMs: 600 },
  "room.clock_chime": { file: "room/clock_chime.ogg", channel: "sfx", cooldownMs: 4000 },
  "voice.mira": { file: "voice/mira_murmur.ogg", channel: "voice", cooldownMs: 400, volume: 0.6 },
  "voice.narration": { file: "voice/page_turn.ogg", channel: "voice", cooldownMs: 400, volume: 0.4 },
  "ending.blood": { file: "ending/blood_sting.ogg", channel: "sfx", harsh: true },
  "ending.chains": { file: "ending/chains.ogg", channel: "sfx", harsh: true },
  "ending.embrace": { file: "ending/heartbeat_soft.ogg", channel: "sfx" },
  "ending.dawn": { file: "ending/dawn_birds.ogg", channel: "sfx" },
  "ending.farewell": { file: "ending/gate_bell.ogg", channel: "sfx" },
};

export type AudioSettings = { muted: boolean; gentle: boolean; master: number } & Record<Channel, number>;
const SETTINGS_KEY = "sevenDays.audio";
const BASE = "/assets/7-days/audio/";
const FADE_MS = 900;

function defaults(): AudioSettings {
  const gentle = typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  return { muted: false, gentle, master: 0.8, ambience: 0.6, music: 0.5, sfx: 0.8, ui: 0.5, voice: 0.7 };
}

function loadSettings(): AudioSettings {
  try { return { ...defaults(), ...JSON.parse(localStorage.getItem(SETTINGS_KEY) ?? "{}") }; }
  catch { return defaults(); }
}

type Loop = { id: string; el: HTMLAudioElement; fade?: number };

class AudioDirector {
  settings: AudioSettings = typeof localStorage !== "undefined" ? loadSettings() : defaults();
  private available = new Set<string>();
  private ready: Promise<void> | null = null;
  private unlocked = false;
  private loops: Partial<Record<"ambience" | "music", Loop>> = {};
  private wanted: Partial<Record<"ambience" | "music", string | null>> = {};
  private lastPlayed = new Map<string, number>();
  private playing = new Map<string, HTMLAudioElement>();
  private listeners = new Set<() => void>();

  /** Reads the audio manifest once (a few bytes). Missing manifest: no sound, no errors. */
  init() {
    if (this.ready || typeof window === "undefined") return this.ready ?? Promise.resolve();
    this.ready = fetch(`${BASE}manifest.json`).then((r) => (r.ok ? r.json() : { files: {} }))
      .then((m: { files?: Record<string, unknown> }) => { this.available = new Set(Object.keys(m.files ?? {})); this.emit(); })
      .catch(() => undefined);
    const unlock = () => {
      this.unlocked = true;
      for (const ch of ["ambience", "music"] as const) if (this.wanted[ch]) this.loop(ch, this.wanted[ch]!);
    };
    window.addEventListener("pointerdown", unlock, { once: true, capture: true });
    window.addEventListener("keydown", unlock, { once: true, capture: true });
    return this.ready;
  }

  /** True once at least one sound file is installed (the sound controls appear then). */
  get hasSound() { return this.available.size > 0; }
  has(id: string) { const c = CUES[id]; return !!c && this.available.has(c.file); }

  private gain(c: Cue) {
    const s = this.settings;
    if (s.muted) return 0;
    const gentle = s.gentle && (c.channel === "ambience" || c.channel === "music") ? 0.7 : 1;
    return Math.max(0, Math.min(1, s.master * s[c.channel] * (c.volume ?? 1) * gentle));
  }

  /** Start (or keep) the loop for a channel. Same id as now: nothing happens. null: fade out. */
  loop(channel: "ambience" | "music", id: string | null) {
    this.wanted[channel] = id;
    const cur = this.loops[channel];
    if (cur?.id === id) return;
    if (!this.unlocked) return; // starts on the first gesture
    if (cur) this.fadeOut(cur);
    delete this.loops[channel];
    if (!id || !this.has(id)) return;
    const c = CUES[id];
    const el = new Audio(BASE + c.file);
    el.loop = true; el.volume = 0; el.preload = "auto";
    const next: Loop = { id, el };
    this.loops[channel] = next;
    el.play().then(() => {
      // Superseded while it was starting (a quick room or screen change): never fade it in.
      if (this.loops[channel] === next) this.fadeTo(next, this.gain(c)); else this.fadeOut(next);
    }).catch(() => { if (this.loops[channel] === next) delete this.loops[channel]; });
  }

  /** A one-shot. Skipped if unavailable, muted, locked, harsh in gentle mode, already playing or in cooldown. */
  play(id: string) {
    const c = CUES[id];
    if (!c || !this.has(id) || !this.unlocked || this.settings.muted) return false;
    if (c.harsh && this.settings.gentle) return false;
    const now = performance.now();
    if (this.playing.has(id) || now - (this.lastPlayed.get(id) ?? -1e9) < (c.cooldownMs ?? 0)) return false;
    const el = new Audio(BASE + c.file);
    el.volume = this.gain(c);
    this.lastPlayed.set(id, now);
    this.playing.set(id, el);
    const done = () => this.playing.delete(id);
    el.addEventListener("ended", done, { once: true });
    el.play().catch(done);
    return true;
  }

  update(patch: Partial<AudioSettings>) {
    this.settings = { ...this.settings, ...patch };
    try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(this.settings)); } catch { /* private mode */ }
    for (const l of Object.values(this.loops)) if (l) this.fadeTo(l, this.gain(CUES[l.id]));
    this.emit();
  }

  subscribe(fn: () => void) { this.listeners.add(fn); return () => { this.listeners.delete(fn); }; }
  private emit() { this.listeners.forEach((fn) => fn()); }

  private fadeTo(l: Loop, target: number, then?: () => void) {
    if (l.fade) cancelAnimationFrame(l.fade);
    const from = l.el.volume, start = performance.now();
    const step = (t: number) => {
      // rAF time can be a little earlier than performance.now(): clamp, or volume goes negative and throws.
      const k = Math.max(0, Math.min(1, (t - start) / FADE_MS));
      l.el.volume = from + (target - from) * k;
      if (k < 1) l.fade = requestAnimationFrame(step); else then?.();
    };
    l.fade = requestAnimationFrame(step);
  }
  private fadeOut(l: Loop) { this.fadeTo(l, 0, () => { l.el.pause(); l.el.src = ""; }); }
}

export const audio = new AudioDirector();

/** Which ambience cue fits where the player is (Python's room ids; night has its own bed). */
export function ambienceFor(room: string | null | undefined, phase?: string | null) {
  if (!room) return null;
  if (phase === "night" && room !== "basement") return "ambience.night";
  return `ambience.${room}`;
}

export const ENDING_CUE: Record<string, string> = {
  blood: "ending.blood", chains: "ending.chains", embrace: "ending.embrace", dawn: "ending.dawn", farewell: "ending.farewell",
};
