import { FormEvent, useEffect, useRef, useState } from "react";
import { CentralMira, RoomBackdrop } from "./StageArt";
import EndingCinematic from "./EndingCinematic";
import { audio, ambienceFor } from "./audio";
import { voice, VOICE_LABEL } from "./voice";
import { api, existingPlayerId, playerId, type ActionResult, type GameView, type Memory, type Mood, type Stats } from "./api";

type Panel = "none" | "status" | "explore" | "inventory" | "countdown" | "mind";

// Title screen only: it keeps its own Mira artwork. Gameplay draws what the backend sends (StageArt).
const spriteSources: Record<Mood, string> = {
  happy: "/assets/mira-happy.png",
  affectionate: "/assets/mira-affectionate.png",
  suspicious: "/assets/mira-suspicious.png",
  sad: "/assets/mira-sad.png",
  obsessive: "/assets/mira-obsessive.png",
};

const STAT_LABELS: Record<keyof Stats, string> = {
  trust: "Trust", affection: "Affection", suspicion: "Suspicion", obsession: "Obsession",
};

function Icon({ name }: { name: "heart" | "eye" | "key" | "moon" | "bag" | "map" | "save" }) {
  const paths: Record<string, React.ReactNode> = {
    heart: <path d="M12 20S4 15.2 4 9.5A4.5 4.5 0 0 1 12 6a4.5 4.5 0 0 1 8 3.5C20 15.2 12 20 12 20Z" />,
    eye: <><path d="M2.5 12s3.5-5 9.5-5 9.5 5 9.5 5-3.5 5-9.5 5-9.5-5-9.5-5Z" /><circle cx="12" cy="12" r="2.5" /></>,
    key: <><circle cx="8" cy="9" r="4" /><path d="m11 12 8 8m-3-3 2-2m-5-1 2-2" /></>,
    moon: <path d="M20 15.5A8 8 0 0 1 8.5 4 8.2 8.2 0 1 0 20 15.5Z" />,
    bag: <><path d="M5 8h14l1 13H4L5 8Z" /><path d="M9 8V6a3 3 0 0 1 6 0v2" /></>,
    map: <><path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3V6Z" /><path d="M9 3v15m6-12v15" /></>,
    save: <><path d="M4 3h14l2 2v16H4V3Z" /><path d="M8 3v6h8V3M8 21v-7h8v7" /></>,
  };
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7">{paths[name]}</svg>;
}

function Mira({ mood }: { mood: Mood }) {
  return (
    <div className="mira-wrap" aria-label={`Mira looks ${mood}`}>
      <div className="mira-aura" />
      <img className="mira-sprite" src={spriteSources[mood] ?? spriteSources.happy} alt="" />
    </div>
  );
}

function StatBar({ label, value, tone }: { label: string; value: number; tone: string }) {
  return (
    <div className="stat-row">
      <div className="stat-label"><span>{label}</span><b>{value}%</b></div>
      <div className="stat-track"><i style={{ width: `${value}%`, background: tone }} /></div>
    </div>
  );
}

function deltaText(deltas?: Partial<Stats>) {
  if (!deltas) return "";
  return (Object.keys(deltas) as (keyof Stats)[])
    .filter((k) => deltas[k])
    .map((k) => `${STAT_LABELS[k]} ${deltas[k]! > 0 ? "+" : ""}${deltas[k]}`)
    .join(" · ");
}

export default function App() {
  const [screen, setScreen] = useState<"menu" | "game">("menu");
  const [panel, setPanel] = useState<Panel>("none");
  const [sid, setSid] = useState<string | null>(() => localStorage.getItem("sevenDays.session"));
  const [view, setView] = useState<GameView | null>(null);
  const [name, setName] = useState(() => localStorage.getItem("sevenDays.name") ?? "");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");
  const [ai, setAi] = useState("connecting…");
  const [hasSave, setHasSave] = useState(false);
  const [memories, setMemories] = useState<Memory[]>([]);
  const endingLive = useRef(false);

  // Audio (silent until sound files are installed; see src/audio.ts). Loops change only when the
  // cue changes, so rerenders never restart them.
  const [soundReady, setSoundReady] = useState(false);
  const [soundSettings, setSoundSettings] = useState(audio.settings);
  useEffect(() => {
    audio.init();
    const off = audio.subscribe(() => { setSoundReady(audio.hasSound); setSoundSettings(audio.settings); });
    const click = (e: MouseEvent) => { if ((e.target as Element | null)?.closest?.("button:not(:disabled)")) audio.play("ui.click"); };
    document.addEventListener("click", click, true); // capture: before React disables a busy button
    return () => { off(); document.removeEventListener("click", click, true); };
  }, []);
  const inGame = screen === "game" && !!view && !view.ending;
  const ambience = inGame ? ambienceFor(view?.stage?.through?.place ? view.room.id : view?.room.id, view?.clock.phase) : null;
  useEffect(() => { audio.loop("ambience", ambience); }, [ambience]);
  useEffect(() => { if (!view?.ending) audio.loop("music", screen === "menu" ? "music.title" : "music.days"); }, [screen, view?.ending]);
  const spoke = view?.last_line ? `${view.last_line.action ?? ""}:${view.mira_spoke}` : null;
  useEffect(() => {
    if (spoke && inGame && !(view?.mira_spoke && voice.active)) audio.play(view?.mira_spoke ? "voice.mira" : "voice.narration");
  }, [spoke]); // eslint-disable-line react-hooks/exhaustive-deps

  // Mira's spoken voice (src/voice.ts): off unless the server has it configured. One request per new line;
  // rerenders never replay, a newer line cancels the older one, and leaving the game or an ending stops it.
  const [voiceState, setVoiceState] = useState(voice.state);
  const [voiceSettings, setVoiceSettings] = useState(voice.settings);
  const [voiceAvailable, setVoiceAvailable] = useState(false);
  useEffect(() => {
    void voice.init();
    return voice.subscribe(() => { setVoiceState(voice.state); setVoiceSettings(voice.settings); setVoiceAvailable(voice.available); });
  }, []);
  const speakable = inGame && view?.mira_spoke && view.last_line?.speaker === "Mira" && !view.last_line?.ending
    ? view.last_line?.line_id : null;
  useEffect(() => { if (speakable && sid) void voice.say(sid, speakable); }, [speakable]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!inGame) voice.reset(); }, [inGame]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(""), 4500);
    return () => clearTimeout(t);
  }, [toast]);

  useEffect(() => {
    api.health()
      .then((h) => setAi(h.ai.provider === "openai" ? `AI: ${h.ai.model}` : "AI: offline mock"))
      .catch(() => setAi("backend offline"));
    // Only ask about a save if this browser has played before; a 200 status check replaces the old 404 probe.
    const known = existingPlayerId();
    if (known) api.saveStatus(known).then((st) => {
      setHasSave(st.exists && !st.ended);
      // Reloaded before the ending's final screen was shown: go straight to that screen (no replay).
      if (st.ended && !st.ending_presented) api.resume(known).then((r) => {
        setSid(r.session_id); localStorage.setItem("sevenDays.session", r.session_id);
        setView(r.view); setScreen("game");
      }).catch(() => undefined);
    }).catch(() => setHasSave(false));
  }, []);

  function accept(result: ActionResult) {
    // An ending that appears as the result of an action plays its cinematic; one loaded from a save doesn't.
    endingLive.current = !!result.view.ending && !view?.ending && !!view;
    setSid(result.session_id);
    localStorage.setItem("sevenDays.session", result.session_id);
    setView(result.view);
    const change = deltaText(result.deltas);
    const msg = !result.ok && result.message ? result.message : change;
    setToast(msg);
  }

  async function run(fn: () => Promise<ActionResult>) {
    if (busy) return;
    setBusy(true);
    try { accept(await fn()); }
    catch (e) { setToast(e instanceof Error ? e.message : "Something went wrong."); }
    finally { setBusy(false); }
  }

  async function begin() {
    voice.reset();
    localStorage.setItem("sevenDays.name", name);
    await run(() => api.newGame(playerId(), name.trim() || "Guest"));
    setPanel("none");
    setScreen("game");
  }

  async function continueGame() {
    await run(() => api.resume(playerId()));
    setPanel("none");
    setScreen("game");
  }

  async function openMind() {
    setPanel("mind");
    if (sid) api.memories(sid).then((m) => setMemories(m.long_term)).catch(() => setMemories([]));
  }

  async function forget(id: string) {
    if (!sid) return;
    const m = await api.forget(sid, id);
    setMemories(m.long_term);
  }

  function submitText(event: FormEvent) {
    event.preventDefault();
    if (!text.trim() || !sid) return;
    const said = text;
    setText("");
    run(() => api.talk(sid, said));
  }

  if (screen === "menu" || !view || !sid) {
    return (
      <main className="game-shell menu-screen">
        <div className="menu-vignette" />
        <div className="menu-copy">
          <p className="eyebrow">A psychological horror visual novel</p>
          <h1><span>7</span> Days</h1>
          <div className="thorn-rule"><i /><b>◆</b><i /></div>
          <p className="tagline">Seven nights to earn her heart.<br />One chance to leave with yours.</p>
          <input className="name-input" value={name} maxLength={24} onChange={(e) => setName(e.target.value)} placeholder="Your name…" aria-label="Your name" />
          <nav className="menu-actions">
            <button onClick={begin} className="primary-menu" disabled={busy}>{busy ? "Waking…" : "Begin"}</button>
            <button onClick={continueGame} disabled={!hasSave || busy}>Continue</button>
          </nav>
          {soundReady && (
            <div className="sound-settings" aria-label="Sound">
              <button onClick={() => audio.update({ muted: !soundSettings.muted })} aria-pressed={soundSettings.muted}>
                {soundSettings.muted ? "Sound off" : "Sound on"}</button>
              <label>Volume <input type="range" min={0} max={1} step={0.05} value={soundSettings.master}
                onChange={(e) => audio.update({ master: Number(e.target.value) })} /></label>
              <label><input type="checkbox" checked={soundSettings.gentle} onChange={(e) => audio.update({ gentle: e.target.checked })} /> Gentle sound</label>
            </div>
          )}
          {voiceAvailable ? (
            <div className="sound-settings voice-settings" aria-label="Mira's voice">
              <label><input type="checkbox" checked={voiceSettings.enabled} onChange={(e) => voice.update({ enabled: e.target.checked })} /> Mira's voice</label>
              <button onClick={() => voice.update({ muted: !voiceSettings.muted })} aria-pressed={voiceSettings.muted} disabled={!voiceSettings.enabled}>
                {voiceSettings.muted ? "Voice muted" : "Voice on"}</button>
              <label>Voice volume <input type="range" min={0} max={1} step={0.05} value={voiceSettings.volume} disabled={!voiceSettings.enabled}
                onChange={(e) => voice.update({ volume: Number(e.target.value) })} /></label>
              <button onClick={() => void voice.preview("loving")} disabled={!voiceSettings.enabled || voiceState === "loading"}>
                {voiceState === "loading" ? "Loading…" : "Test voice"}</button>
              {voiceState === "failed" && <small>Voice unavailable right now. The game plays in text.</small>}
            </div>
          ) : <p className="voice-note">Mira's voice: text only</p>}
          {toast && <p className="menu-error">{toast}</p>}
          <p className="content-note">Contains themes of psychological horror and obsession</p>
        </div>
        <div className="menu-mira"><Mira mood="obsessive" /></div>
        <div className="version">v1.0 &nbsp; / &nbsp; autosave enabled &nbsp; / &nbsp; {ai}</div>
      </main>
    );
  }

  if (view.ending) {
    // Back to the title: the save keeps its ending (nothing is written), and Continue stays disabled
    // because the save is finished. Only Begin starts another playthrough.
    // Reached just now: play the cinematic. Loaded from a save (a reload mid-cinematic): final screen only.
    const ending = view.ending;
    return <EndingCinematic key={ending.key} ending={ending} startAt={endingLive.current ? undefined : "final"}
      onPresented={() => { if (sid && !ending.presented) api.endingPresented(sid).catch(() => undefined); }}
      onExit={() => { endingLive.current = false; setScreen("menu"); setHasSave(false); setView(null); }} />;
  }

  const v = view;
  const line = v.last_line;
  // The backend chose the one central Mira (or none): activity pose, fresh expression, or resting face.
  const stageMira = v.stage?.mira ?? null;
  const night = v.clock.phase === "night";
  // "Go to Mira" only when one step gets you there (the garden door is in the hallway).
  const miraRoom = v.rooms.find((r) => r.mira_here && !r.current && r.reachable !== false);
  const features = v.features ?? [];
  const viaName = (id?: string | null) => v.rooms.find((x) => x.id === id)?.name ?? "";
  const dayLabel = v.ultimatum_active ? v.clock.day : 0;

  return (
    <main className={`game-shell game-screen room-${v.room.id.replace("_", "-")} phase-${v.clock.phase}`}>
      <header className="topbar">
        <div className="day-mark"><span>{v.ultimatum_active ? "DAY" : "ARRIVAL"}</span><b>{dayLabel}</b><i>/ 7</i></div>
        <div className="location"><span>{v.room.name}</span><small><Icon name="moon" /> {v.clock.phase} · {v.clock.time}</small></div>
        <nav>
          <button onClick={() => setPanel(panel === "status" ? "none" : "status")} className={panel === "status" ? "active" : ""}><Icon name="heart" /><span>Bond</span></button>
          <button onClick={() => setPanel(panel === "explore" ? "none" : "explore")} className={panel === "explore" ? "active" : ""}><Icon name="map" /><span>Explore</span></button>
          <button onClick={() => setPanel(panel === "inventory" ? "none" : "inventory")} className={panel === "inventory" ? "active" : ""}><Icon name="bag" /><span>Items</span>{v.inventory.length > 0 && <em>{v.inventory.length}</em>}</button>
          <button onClick={() => setPanel(panel === "countdown" ? "none" : "countdown")} className={panel === "countdown" ? "active" : ""}><Icon name="key" /><span>Days</span></button>
          <button onClick={() => (panel === "mind" ? setPanel("none") : openMind())} className={panel === "mind" ? "active" : ""}><Icon name="eye" /><span>Her mind</span></button>
          <button onClick={() => setToast("Progress is saved automatically after every action.")}><Icon name="save" /><span>Save</span></button>
        </nav>
      </header>

      <section className="stage">
        <RoomBackdrop image={v.stage?.background ?? null} />
        <div className="room-label"><span>現在地</span>{v.room.name}</div>
        <CentralMira image={panel === "none" ? stageMira : null} label={stageMira ? `Mira, ${v.mira.label}` : undefined} />
        {panel === "none" && v.stage?.through && (
          <div className="through-window" role="note"><span>Through the {v.room.name.toLowerCase()} window</span>{v.stage.through.caption}</div>
        )}
        {panel === "none" && !stageMira && (
          <div className="mira-away">
            <p>Mira is {v.mira.label}.</p>
            <small>{v.mira.location}</small>
          </div>
        )}

        {panel === "status" && (
          <section className="panel status-panel">
            <p className="panel-kicker">Relationship profile</p>
            <h2>Mira’s Heart</h2>
            <p className="mood-read">Current behavior: <b>{v.relationship.mood}</b> · level <b>{v.relationship.level}</b></p>
            <StatBar label="Trust" value={v.stats.trust} tone="#e58fc0" />
            <StatBar label="Affection" value={v.stats.affection} tone="#d44e7d" />
            <StatBar label="Suspicion" value={v.stats.suspicion} tone="#8e5aaa" />
            <StatBar label="Obsession" value={v.stats.obsession} tone="#a81642" />
            <div className="threshold"><span>Devotion threshold</span><b>Trust {v.relationship.threshold}% + Affection {v.relationship.threshold}%</b></div>
            <div className="threshold"><span>Death</span><b>Trust 0%</b></div>
            <button className="panel-close" onClick={() => setPanel("none")}>Return</button>
          </section>
        )}

        {panel === "explore" && (
          <section className="panel explore-panel">
            <div className="explore-heading">
              <div><p className="panel-kicker">Mansion map</p><h2>Where will you go?</h2></div>
              <span>Mira is {v.mira.label} · {v.mira.location}</span>
            </div>
            <div className="room-grid">
              {v.rooms.map((r) => (
                <button key={r.id} disabled={busy} className={`${r.current ? "selected" : ""}${r.reachable === false ? " far" : ""}`}
                  onClick={() => (r.current ? undefined : run(() => api.move(sid, r.id)))}>
                  <span>{r.current ? "YOU ARE HERE" : r.locked ? "LOCKED" : r.reachable === false ? `VIA ${viaName(r.via ?? (v.room.id === "garden" ? "hallway" : null)).toUpperCase() || "HALLWAY"}` : r.searched ? "SEARCHED" : "AVAILABLE"}{r.mira_here ? " · MIRA" : ""}{r.forbidden ? " · FORBIDDEN" : ""}</span>
                  <b>{r.name}</b>
                  <small>{r.description}</small>
                </button>
              ))}
            </div>
            {features.length > 0 && (
              <div className="feature-row" aria-label={`Look around the ${v.room.name}`}>
                <p className="panel-kicker">Look closer</p>
                {features.map((f) => (
                  <button key={f.id} disabled={busy} className={f.seen ? "seen" : ""} onClick={() => { setPanel("none"); run(() => api.examine(sid, f.id)); }}>
                    {f.name}{f.seen ? " ✓" : ""}
                  </button>
                ))}
              </div>
            )}
            <div className="explore-footer">
              <p>{v.room.description}</p>
              <div className="footer-actions">
                <button disabled={busy} onClick={() => run(() => api.search(sid))}>Search {v.room.name}</button>
                {v.room.id === "foyer" && <button className="danger" disabled={busy} onClick={() => run(() => api.escape(sid))}>Attempt escape ({Math.round(v.escape.risk * 100)}% risk)</button>}
              </div>
            </div>
          </section>
        )}

        {panel === "inventory" && (
          <section className="panel inventory-panel">
            <p className="panel-kicker">Personal effects</p>
            <h2>Inventory & Clues</h2>
            <div className="inventory-grid">
              {v.inventory.map((item) => (
                <article key={item.id}>
                  <div className="item-icon">{item.kind === "key" ? "⚿" : item.kind === "tool" ? "†" : "✦"}</div>
                  <div><b>{item.name}</b><p>{item.desc}</p></div>
                </article>
              ))}
              {Array.from({ length: Math.max(0, 6 - v.inventory.length) }).map((_, i) => <article className="empty" key={i}>?</article>)}
            </div>
            <button className="panel-close" onClick={() => setPanel("none")}>Close inventory</button>
          </section>
        )}

        {panel === "countdown" && (
          <section className="panel countdown-panel">
            <p className="panel-kicker">The ultimatum</p>
            <div className="roman">VII</div>
            <h2>{v.ultimatum_active ? `${v.clock.days_left} day${v.clock.days_left === 1 ? "" : "s"} remain` : "The first night"}</h2>
            <p>{v.ultimatum_active ? "“Prove that your heart belongs here, and this mansion will become our home.”" : "Mira has not told you what she wants. Yet."}</p>
            <div className="days">
              {[1, 2, 3, 4, 5, 6, 7].map((d) => <div key={d} className={`day-cell ${d === dayLabel ? "current" : d < dayLabel ? "past" : ""}`}><span>Day</span>{d}</div>)}
            </div>
            <div className="countdown-goals"><b>Devotion Goal</b><span>Trust {v.stats.trust}/80</span><span>Affection {v.stats.affection}/80</span></div>
            <div className="escape-read">
              <b>Escape outlook</b>
              <span>{v.escape.window}</span>
              {v.escape.blockers.map((b) => <span key={b}>{b}</span>)}
              <span>Detection risk at the gate right now: {Math.round(v.escape.risk * 100)}%</span>
            </div>
            <button className="panel-close" onClick={() => setPanel("none")}>Return</button>
          </section>
        )}

        {panel === "mind" && (
          <section className="panel mind-panel">
            <p className="panel-kicker">What Mira knows</p>
            <h2>Her Mind</h2>
            <div className="mind-grid">
              {(["witnessed", "told", "suspects"] as const).map((k) => (
                <div key={k}>
                  <b>{k === "witnessed" ? "Witnessed" : k === "told" ? "Was told" : "Suspects"}</b>
                  {v.knowledge[k].length === 0 && <p className="muted">Nothing yet.</p>}
                  {v.knowledge[k].slice().reverse().map((e) => <p key={e.fact}>{e.fact}<small> · day {e.day}</small></p>)}
                </div>
              ))}
            </div>
            <b className="mem-title">Moments she remembers</b>
            <div className="mem-list moments">
              {(v.memories ?? []).length === 0 && <p className="muted">Nothing has happened between you that she would remember.</p>}
              {(v.memories ?? []).map((m) => (
                <p key={m.id} className={m.source}><span>{m.source === "suspected" ? "suspects" : m.source}</span>{m.text.replace(/^Day \d+ \w+: /, "").replace(/ \([^)]*\)$/, "")}<small> · day {m.day}</small></p>
              ))}
            </div>
            <b className="mem-title">Long-term memories of you</b>
            <div className="mem-list">
              {memories.length === 0 && <p className="muted">She hasn't stored anything important yet. Small talk is forgotten.</p>}
              {memories.map((m) => (
                <p key={m.id}><span>{m.category}</span>{m.content}<button onClick={() => forget(m.id)} aria-label="Forget memory">forget</button></p>
              ))}
            </div>
            <p className="muted">Anything not listed here, Mira does not know.</p>
            <button className="panel-close" onClick={() => setPanel("none")}>Return</button>
          </section>
        )}
      </section>

      {panel === "none" && (
        <section className="dialogue-area">
          <div className="quick-stats">
            <span><i style={{ width: `${v.stats.trust}%` }} />Trust <b>{v.stats.trust}</b></span>
            <span><i style={{ width: `${v.stats.affection}%` }} />Affection <b>{v.stats.affection}</b></span>
            <span><i style={{ width: `${v.stats.suspicion}%`, background: "#8e5aaa" }} />Suspicion <b>{v.stats.suspicion}</b></span>
            <button onClick={() => setPanel("status")}>View all</button>
          </div>
          <div className="nameplate"><small>{v.mira_spoke !== false ? "宿命の少女" : "語り"}</small><b>{v.mira_spoke !== false ? "MIRA" : "NARRATOR"}</b></div>
          <div className="dialogue-box">
            {v.narration && <p className="narration">{v.narration}</p>}
            {v.mira_spoke !== false && line?.initiated && <p className="initiated">Mira speaks first</p>}
            {v.mira_spoke !== false && line && <p>“{line.text}”</p>}
            {voice.active && v.mira_spoke && line?.line_id && line.speaker === "Mira" && (
              <div className={`voice-controls voice-${voiceState}`} aria-label="Mira's voice">
                <span role="status">{VOICE_LABEL[voiceState]}</span>
                <button onClick={() => voice.replay()} aria-label="Replay line" title="Replay line">▶</button>
                {(voiceState === "speaking" || voiceState === "loading") && (
                  <button onClick={() => voice.skip()} aria-label="Skip voice" title="Skip voice">■</button>)}
                <button onClick={() => voice.update({ muted: !voiceSettings.muted })} aria-pressed={voiceSettings.muted}
                  aria-label={voiceSettings.muted ? "Unmute voice" : "Mute voice"} title={voiceSettings.muted ? "Unmute voice" : "Mute voice"}>
                  {voiceSettings.muted ? "🔇" : "🔊"}</button>
              </div>
            )}
            {v.mira.feeling && !busy && <p className="feeling">{v.mira.feeling}</p>}
            {busy && <p className="thinking">Mira is thinking…</p>}
          </div>
          <div className="choices">
            {v.choices.map((c, i) => (
              <button key={c.id} disabled={busy} onClick={() => run(() => api.choice(sid, c.id))}><span>{String(i + 1).padStart(2, "0")}</span>{c.text}</button>
            ))}
            {!v.awaiting_final && (
              <div className="action-row">
                {miraRoom && <button disabled={busy} onClick={() => run(() => api.move(sid, miraRoom.id))}>Go to Mira ({miraRoom.name})</button>}
                <button disabled={busy} onClick={() => run(() => api.search(sid))}>Search room</button>
                {features.length > 0 && <button disabled={busy} onClick={() => setPanel("explore")}>Look around</button>}
                <button disabled={busy} onClick={() => setPanel("explore")}>Explore</button>
                {v.room.id === "foyer" && <button className="danger" disabled={busy} onClick={() => run(() => api.escape(sid))}>Escape</button>}
                <button disabled={busy} onClick={() => run(() => api.wait(sid))}>{night ? "Sleep" : "Pass time"}</button>
              </div>
            )}
          </div>
          <form className="free-text" onSubmit={submitText}>
            <input value={text} maxLength={400} disabled={!v.mira.can_talk || busy} onChange={(e) => setText(e.target.value)}
              placeholder={v.mira.can_talk ? "Say something in your own words…" : `Mira can't hear you. She is ${v.mira.label}.`} />
            <button type="submit" disabled={!v.mira.can_talk || busy}>Speak</button>
          </form>
        </section>
      )}

      {toast && <button className="toast" onClick={() => setToast("")}>{toast}<span>Dismiss</span></button>}
    </main>
  );
}
