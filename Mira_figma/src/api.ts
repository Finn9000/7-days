// Typed client for the 7 Days FastAPI backend. All game state comes from the server.

export type Stats = { trust: number; affection: number; suspicion: number; obsession: number };
export type Mood = "happy" | "affectionate" | "suspicious" | "sad" | "obsessive";

export type RoomView = {
  id: string; name: string; description: string; locked: boolean; forbidden: boolean;
  searched: boolean; mira_here: boolean; current: boolean;
};
export type Line = {
  speaker: string; text: string; expression: string; mood: Mood; portrait?: string | null; source: string; initiated?: boolean;
};
export type KnowledgeEntry = { fact: string; day: number; phase: string; tag?: string | null };
export type MiraMoment = { id: number; type: string; day: number; phase: string; source: string; status?: string | null; text: string };
export type Ending = { type: "escape" | "devotion" | "failure"; key: string; title: string; text: string; cause: string };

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
  choices: { id: string; text: string }[];
  escape: { possible: boolean; risk: number; blockers: string[]; window: string; opportunity: boolean };
  knowledge: { witnessed: KnowledgeEntry[]; told: KnowledgeEntry[]; suspects: KnowledgeEntry[] };
  memories?: MiraMoment[];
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
  saveStatus: (player_id: string) => request<{ exists: boolean; ended: boolean }>(`/save/${encodeURIComponent(player_id)}`),
  resume: (player_id: string) => request<ActionResult>("/game/resume", "POST", { player_id }),
  talk: (sid: string, text: string) => request<ActionResult>(`/game/${sid}/talk`, "POST", { text }),
  choice: (sid: string, choice_id: string) => request<ActionResult>(`/game/${sid}/choice`, "POST", { choice_id }),
  move: (sid: string, room: string) => request<ActionResult>(`/game/${sid}/move`, "POST", { room }),
  search: (sid: string) => request<ActionResult>(`/game/${sid}/search`, "POST"),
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
