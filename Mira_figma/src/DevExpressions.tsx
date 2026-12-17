// Developer-only expression preview (Phase 3). Loaded by main.tsx only in `vite dev` with ?dev=expressions,
// and its data comes from /api/dev/expressions, which the server serves only with SEVEN_DAYS_DEV=1.
// Production builds drop this file entirely (import.meta.env.DEV is false there).
import { useEffect, useState } from "react";
import type { StageImage } from "./api";
import { CentralMira, RoomBackdrop } from "./StageArt";

type Expr = {
  id: string; image: StageImage; shows: string; means: string; intensity: string; use: string; avoid: string;
  fallback: string; delivery: string; labels: string[]; events: string[]; gated: boolean; softens_to: string | null;
  breaks_pose: boolean;
};
type Data = { expressions: Expr[]; backgrounds: StageImage[] };

export default function DevExpressions() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [index, setIndex] = useState(0);
  const [bg, setBg] = useState(0);
  const [mode, setMode] = useState<"stage" | "grid">("stage");

  useEffect(() => {
    fetch("/api/dev/expressions").then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then(setData, (e) => setError(`Preview data unavailable (${e}). Start the server with SEVEN_DAYS_DEV=1.`));
  }, []);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (!data) return;
      const n = data.expressions.length;
      if (e.key === "ArrowRight") setIndex((i) => (i + 1) % n);
      if (e.key === "ArrowLeft") setIndex((i) => (i - 1 + n) % n);
      if (e.key === "b") setBg((b) => (b + 1) % data.backgrounds.length);
      if (e.key === "g") setMode((m) => (m === "grid" ? "stage" : "grid"));
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [data]);

  if (error) return <main className="dev-expr"><p>{error}</p></main>;
  if (!data) return <main className="dev-expr"><p>Loading…</p></main>;
  const e = data.expressions[index];

  if (mode === "grid") {
    return (
      <main className="dev-expr dev-grid">
        <header><b>Expression preview (developer only)</b> <button onClick={() => setMode("stage")}>Stage view</button></header>
        <div className="dev-cards">
          {data.expressions.map((x, i) => (
            <button key={x.id} className="dev-card" data-expr={x.id} onClick={() => { setIndex(i); setMode("stage"); }}>
              <img src={x.image.url} alt={x.id} loading="lazy" />
              <b>{x.id}</b><span>{x.means}</span>
            </button>
          ))}
        </div>
      </main>
    );
  }

  return (
    <main className="game-shell game-screen dev-expr dev-stage">
      <section className="stage">
        <RoomBackdrop image={data.backgrounds[bg] ?? null} />
        <CentralMira image={e.image} label={`Mira, ${e.id}`} />
      </section>
      <aside className="dev-panel" data-current={e.id}>
        <div className="dev-nav">
          <button onClick={() => setIndex((index - 1 + data.expressions.length) % data.expressions.length)}>‹</button>
          <b>{index + 1}/{data.expressions.length} · {e.id}</b>
          <button onClick={() => setIndex((index + 1) % data.expressions.length)}>›</button>
          <button onClick={() => setBg((bg + 1) % data.backgrounds.length)}>Room</button>
          <button onClick={() => setMode("grid")}>Grid</button>
        </div>
        <dl>
          <dt>Shows</dt><dd>{e.shows}</dd>
          <dt>Means</dt><dd>{e.means} ({e.intensity})</dd>
          <dt>Use for</dt><dd>{e.use}</dd>
          <dt>Avoid</dt><dd>{e.avoid}</dd>
          <dt>Labels</dt><dd>{e.labels.join(", ") || "none (chosen by personality or gate only)"}</dd>
          <dt>Events</dt><dd>{e.events.join(", ") || "none"}</dd>
          <dt>Gate</dt><dd>{e.gated ? `horror face: softens to ${e.softens_to} unless earned` : "always allowed"}</dd>
          <dt>Pose</dt><dd>{e.breaks_pose ? "breaks a held activity pose" : "keeps a held activity pose"}</dd>
          <dt>Fallback</dt><dd>{e.fallback}</dd>
          <dt>Voice</dt><dd>{e.delivery}</dd>
        </dl>
      </aside>
    </main>
  );
}
