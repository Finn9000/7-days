// Typed client for the 7 Days FastAPI backend. All game state comes from the server.

export type Stats = { trust: number; affection: number; suspicion: number; obsession: number };
export type Mood = "happy" | "affectionate" | "suspicious" | "sad" | "obsessive";

export type RoomView = {
  id: string; name: string; description: string; locked: boolean; forbidden: boolean;
  searched: boolean; mira_here: boolean; current: boolean;
  // Rooms with a single door (the moon garden opens only off the hallway).
  reachable?: boolean; via?: string | null;
};
export type Feature = { id: string; name: string; seen: boolean };
export type Line = {
  speaker: string; text: string; expression: string; mood: Mood; emotion?: string | null; scene?: string | null;
  portrait?: string | null; source: string; initiated?: boolean;
  /** The game action this line belongs to (fresh when it equals the current one). */
  action?: number;
  /** Names the line for the voice endpoint (the server keeps its text and voice settings). */
  line_id?: string;
  /** Her inner feeling and the delivery preset chosen with the face (one decision for both). */
  feeling?: string | null; delivery?: string;
  voice?: { preset: string };
  ending?: string;
};
export type VoiceStatus = { available: boolean; reason: string; model_id: string | null; output_format: string | null };
/** One image chosen and validated by the backend (ids and paths come from the art manifest). */
export type StageImage = {
  id: string; url: string; layout: "standing" | "seated" | "lying" | "crouching" | "closeup" | "fullframe";
  scale: number; width: number; height: number; fallback?: string;
};
export type StageMira = StageImage & {
  kind: "expression" | "activity" | "scene" | "asleep" | "glimpse"; label?: string | null; expression?: string | null; emotion?: string | null;
};
/** Seen from the player's room without entering (the moon garden from the hallway window). */
export type StageThrough = { room: string; place: string; caption: string };
export type Stage = { background: StageImage | null; mira: StageMira | null; through?: StageThrough };
export type LeadIn = StageImage & { text: string; background?: StageImage | null };
export type KnowledgeEntry = { fact: string; day: number; phase: string; tag?: string | null };
export type MiraMoment = { id: number; type: string; day: number; phase: string; source: string; status?: string | null; text: string };
export type EndingKey = "failure_trust" | "failure_judgment" | "failure_obsession" | "devotion" | "escape" | "escape_blessing";
export type EndingPresentation = "blood" | "chains" | "embrace" | "dawn" | "farewell";
export type Ending = {
  type: "escape" | "devotion" | "failure"; key: EndingKey; title: string; text: string; cause: string;
  outcome: "death" | "captivity" | "freedom" | "together" | null; art: StageImage | null; lead_in: LeadIn[];
  presentation: EndingPresentation | null;
  /** The final screen has been shown once (a reload then goes to the title). */
  presented: boolean;
};

export type GameView = {
  player_name: string;
  clock: { day: number; phase: string; time: string; last_day: number; days_left: number | null };
  ultimatum_active: boolean;
  room: RoomView;
  rooms: RoomView[];
  stats: Stats;
  relationship: { level: string; mood: string; devotion_met: boolean; threshold: number };
  mira: { activity: string; label: string; location: string; present: boolean; awake: boolean; can_talk: boolean; scene?: string | null; feeling?: string | null };
  inventory: { id: string; name: string; kind: string; desc: string }[];
  features?: Feature[];
  choices: { id: string; text: string }[];
  escape: { possible: boolean; risk: number; blockers: string[]; window: string; opportunity: boolean };
  knowledge: { witnessed: KnowledgeEntry[]; told: KnowledgeEntry[]; suspects: KnowledgeEntry[] };
  memories?: MiraMoment[];
  stage: Stage;
  narration: string | null;
  last_line: Line | null;
  log: { day: number; phase: string; text: string }[];
  ending: Ending | null;
  awaiting_final: boolean;
  mira_spoke?: boolean;
};

export type ActionResult = {
  session_id: string; ok: boolean; message?: string | null; deltas?: Partial<Stats>; intent?: string; view: GameView;
};
export type Memory = { id: string; category: string; content: string; importance: number };

async function request<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try { const data = await res.json(); detail = typeof data.detail === "string" ? data.detail : detail; } catch { /* ignore */ }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<{ ok: boolean; ai: { provider: string; model: string | null; last_error: string | null } }>("/health"),
  newGame: (player_id: string, player_name: string) => request<ActionResult>("/game/new", "POST", { player_id, player_name }),
  saveStatus: (player_id: string) => request<{ exists: boolean; ended: boolean; ending_presented: boolean }>(`/save/${encodeURIComponent(player_id)}`),
  voiceStatus: () => request<VoiceStatus>("/voice/status"),
  endingPresented: (sid: string) => request<ActionResult>(`/game/${sid}/ending/presented`, "POST"),
  resume: (player_id: string) => request<ActionResult>("/game/resume", "POST", { player_id }),
  talk: (sid: string, text: string) => request<ActionResult>(`/game/${sid}/talk`, "POST", { text }),
  choice: (sid: string, choice_id: string) => request<ActionResult>(`/game/${sid}/choice`, "POST", { choice_id }),
  move: (sid: string, room: string) => request<ActionResult>(`/game/${sid}/move`, "POST", { room }),
  search: (sid: string) => request<ActionResult>(`/game/${sid}/search`, "POST"),
  examine: (sid: string, feature: string) => request<ActionResult>(`/game/${sid}/examine`, "POST", { feature }),
  wait: (sid: string) => request<ActionResult>(`/game/${sid}/wait`, "POST"),
  escape: (sid: string) => request<ActionResult>(`/game/${sid}/escape`, "POST"),
  memories: (sid: string) => request<{ long_term: Memory[] }>(`/game/${sid}/memories`),
  forget: (sid: string, id: string) => request<{ long_term: Memory[] }>(`/game/${sid}/memories/${id}`, "DELETE"),
};

/** The stored player id, or null for a browser that has never started a game. */
export function existingPlayerId(): string | null {
  return localStorage.getItem("sevenDays.playerId");
}

export function playerId(): string {
  let id = localStorage.getItem("sevenDays.playerId");
  if (!id) {
    id = crypto.randomUUID();
    localStorage.setItem("sevenDays.playerId", id);
  }
  return id;
}
