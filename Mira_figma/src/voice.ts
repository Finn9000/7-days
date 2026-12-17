// Mira's spoken voice: plays the audio the server generates for her current line (Phase 3).
// The browser never holds a key, never sends text: it names the line (line_id) and the server speaks it.
// Text stays on screen the whole time; voice is an extra layer that can fail without affecting play.

export type VoiceState = "unavailable" | "off" | "idle" | "loading" | "speaking" | "finished" | "failed" | "blocked";
export type VoiceSettings = { enabled: boolean; muted: boolean; volume: number };
type Status = { available: boolean; reason: string };

type AudioLike = {
  src: string; volume: number; onended: (() => void) | null; onerror: (() => void) | null;
  play(): Promise<void>; pause(): void;
};
export type VoiceDeps = {
  fetch: typeof fetch;
  createAudio: () => AudioLike;
  objectUrl: (b: Blob) => string;
  revokeUrl: (u: string) => void;
  storage?: Pick<Storage, "getItem" | "setItem"> | null;
};

const STORE = "sevenDays.voice";
const KEEP = 6; // recent lines kept in memory for replay without asking the server again
const DEFAULTS: VoiceSettings = { enabled: true, muted: false, volume: 0.9 };

export class MiraVoice {
  state: VoiceState = "unavailable";
  reason = "unknown";
  available = false;
  settings: VoiceSettings;
  lineId: string | null = null;
  private deps: VoiceDeps;
  private audio: AudioLike | null = null;
  private abort: AbortController | null = null;
  private token = 0;
  private cache = new Map<string, string>();
  private listeners = new Set<() => void>();
  private session: string | null = null;
  private statusLoaded: Promise<void> | null = null;

  constructor(deps: VoiceDeps) {
    this.deps = deps;
    let saved: Partial<VoiceSettings> = {};
    try { saved = JSON.parse(deps.storage?.getItem(STORE) ?? "{}"); } catch { /* ignore */ }
    this.settings = { ...DEFAULTS, ...saved, volume: clamp(Number(saved.volume ?? DEFAULTS.volume)) };
  }

  subscribe(fn: () => void) { this.listeners.add(fn); return () => { this.listeners.delete(fn); }; }
  private emit() { this.listeners.forEach((f) => f()); }
  private set(state: VoiceState, reason?: string) { this.state = state; if (reason) this.reason = reason; this.emit(); }

  /** Ask the server once whether voice is configured. Until then (and if not), nothing is requested. */
  init(): Promise<void> {
    if (!this.statusLoaded) {
      this.statusLoaded = this.deps.fetch("/api/voice/status").then((r) => r.json() as Promise<Status>).then((s) => {
        this.available = !!s.available; this.reason = s.reason;
        this.set(!this.available ? "unavailable" : this.settings.enabled ? "idle" : "off");
      }, () => { this.available = false; this.set("unavailable", "offline"); });
    }
    return this.statusLoaded;
  }

  get active() { return this.available && this.settings.enabled; }

  update(change: Partial<VoiceSettings>) {
    this.settings = { ...this.settings, ...change, volume: clamp(change.volume ?? this.settings.volume) };
    try { this.deps.storage?.setItem(STORE, JSON.stringify(this.settings)); } catch { /* ignore */ }
    if (this.audio) this.audio.volume = this.settings.muted ? 0 : this.settings.volume;
    if (!this.settings.enabled) { this.stop(); this.set(this.available ? "off" : "unavailable"); }
    else if (this.state === "off") this.set("idle");
    this.emit();
  }

  /** A new line from Mira. Called once per line_id: rerenders with the same line never replay it. */
  async say(session: string, lineId: string | null | undefined) {
    if (!lineId || lineId === this.lineId) return;
    this.stop();
    this.session = session; this.lineId = lineId;
    await this.init();
    if (!this.active) return;
    await this.play(lineId);
  }

  /** Play the current line again: from memory if we have it, else the server's cache (no new generation). */
  replay() { if (this.lineId && this.active) { this.stop(); void this.play(this.lineId); } }

  /** Skip: stop speaking this line. The text stays; the next line speaks normally. */
  skip() { this.stop(); if (this.active) this.set("finished"); }

  /** Stop everything (new game, leaving the game, an ending). */
  stop() {
    this.token++;
    this.abort?.abort(); this.abort = null;
    if (this.audio) { this.audio.onended = null; this.audio.onerror = null; this.audio.pause(); this.audio = null; }
    if (this.state === "loading" || this.state === "speaking" || this.state === "blocked") this.set(this.active ? "idle" : this.state);
  }

  /** Leave the game: also forget the line so the same id would be spoken again in a new session. */
  reset() { this.stop(); this.lineId = null; this.session = null; if (this.active) this.set("idle"); }

  private async play(lineId: string) {
    const token = ++this.token;
    let url = this.cache.get(lineId);
    if (!url) {
      this.set("loading");
      const ctrl = new AbortController(); this.abort = ctrl;
      try {
        const res = await this.deps.fetch("/api/voice/speak", {
          method: "POST", headers: { "Content-Type": "application/json" }, signal: ctrl.signal,
          body: JSON.stringify({ session_id: this.session, line_id: lineId }),
        });
        if (token !== this.token) return; // a newer line arrived: discard this one
        if (!res.ok) {
          let reason = `http_${res.status}`;
          try { reason = (await res.json()).error ?? reason; } catch { /* ignore */ }
          if (token === this.token) this.set("failed", reason);
          return;
        }
        const blob = await res.blob();
        if (token !== this.token) return;
        if (!blob.size) { this.set("failed", "empty_audio"); return; }
        url = this.deps.objectUrl(blob);
        this.remember(lineId, url);
      } catch (e) {
        if (token === this.token) this.set("failed", (e as Error)?.name === "AbortError" ? "aborted" : "network");
        return;
      } finally {
        if (this.abort === ctrl) this.abort = null;
      }
    }
    if (token !== this.token) return;
    const a = this.deps.createAudio();
    a.volume = this.settings.muted ? 0 : this.settings.volume;
    a.src = url;
    a.onended = () => { if (token === this.token) { this.audio = null; this.set("finished"); } };
    a.onerror = () => { if (token === this.token) { this.audio = null; this.set("failed", "playback"); } };
    this.audio = a;
    try {
      await a.play();
      if (token === this.token && this.audio === a) this.set("speaking");
    } catch (e) {
      if (token !== this.token) return;
      this.audio = null;
      // Autoplay rules: the browser wants a click first. The line can be played with Replay.
      this.set((e as Error)?.name === "NotAllowedError" ? "blocked" : "failed", "playback");
    }
  }

  private remember(lineId: string, url: string) {
    this.cache.set(lineId, url);
    while (this.cache.size > KEEP) {
      const [old, u] = this.cache.entries().next().value as [string, string];
      this.cache.delete(old); this.deps.revokeUrl(u);
    }
  }

  /** The settings test: a fixed sample line chosen by the server. */
  async preview(preset = "loving") {
    await this.init();
    if (!this.available) return;
    this.stop(); this.lineId = null;
    const token = ++this.token;
    this.set("loading");
    try {
      const res = await this.deps.fetch("/api/voice/preview", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ preset }),
      });
      if (!res.ok || token !== this.token) { if (token === this.token) this.set("failed", `http_${res.status}`); return; }
      const url = this.deps.objectUrl(await res.blob());
      const a = this.deps.createAudio();
      a.volume = this.settings.muted ? 0 : this.settings.volume; a.src = url;
      a.onended = () => { this.deps.revokeUrl(url); if (token === this.token) this.set("finished"); };
      this.audio = a;
      await a.play();
      if (token === this.token) this.set("speaking");
    } catch { if (token === this.token) this.set("failed", "network"); }
  }
}

function clamp(v: number) { return Number.isFinite(v) ? Math.max(0, Math.min(1, v)) : DEFAULTS.volume; }

const browser = typeof window !== "undefined";
export const voice = new MiraVoice({
  fetch: browser ? window.fetch.bind(window) : (() => Promise.reject(new Error("no fetch"))) as typeof fetch,
  createAudio: () => new Audio() as unknown as AudioLike,
  objectUrl: (b) => URL.createObjectURL(b),
  revokeUrl: (u) => URL.revokeObjectURL(u),
  storage: browser ? window.localStorage : null,
});

export const VOICE_LABEL: Record<VoiceState, string> = {
  unavailable: "", off: "", idle: "", loading: "Voice loading…", speaking: "Speaking",
  finished: "", failed: "Voice unavailable", blocked: "Tap ▶ to hear her",
};
