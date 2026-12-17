// The ending cinematic: one component, staged per ending by the `presentation` the backend sends for
// the exact ending key (app/sprites.py ENDING_ART). Sequence: lead-in scene(s) -> transition effect ->
// final composition (illustration, title, narrative, Return to Main Menu).
// Pure CSS/SVG; no animation library. Reduced motion skips the transition and shows a static final frame.
import { useEffect, useRef, useState } from "react";
import { figureStyle } from "./StageArt";
import type { Ending, EndingPresentation, LeadIn } from "./api";

export type Phase = "lead" | "transition" | "final";

type Preset = { kicker: string; transitionMs: number };

/** Per-presentation settings. "blood" is the kill cinematic: only the two endings where Mira kills you. */
export const PRESETS: Record<EndingPresentation, Preset> = {
  blood: { kicker: "You did not survive", transitionMs: 4300 },
  chains: { kicker: "You survived, but you are hers", transitionMs: 3600 },
  embrace: { kicker: "You stayed", transitionMs: 2600 },
  dawn: { kicker: "You are free", transitionMs: 3000 },
  farewell: { kicker: "She let you go", transitionMs: 2800 },
};

const FALLBACK: EndingPresentation = "embrace";
export const presentationOf = (e: Ending): EndingPresentation =>
  e.presentation && e.presentation in PRESETS ? e.presentation : FALLBACK;

export function prefersReducedMotion() {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

const seenKey = (storageKey: string) => `sevenDays.endingSeen.${storageKey}`;
function alreadySeen(storageKey?: string) {
  try { return !!storageKey && typeof sessionStorage !== "undefined" && sessionStorage.getItem(seenKey(storageKey)) === "1"; }
  catch { return false; }
}

/** Irregular crimson stains that spread in from the screen edges. Stylised: no wounds, no anatomy. */
function BloodFx({ settled }: { settled: boolean }) {
  // Blob centres sit just off the edges so the stain creeps inward and the middle clears last.
  const blobs = [
    [-40, -30, 520], [1640, -60, 560], [-80, 820, 600], [1700, 900, 620], [800, -160, 420],
    [820, 1080, 460], [-140, 420, 380], [1820, 460, 400],
  ];
  const drips = [180, 420, 610, 980, 1230, 1490];
  // Fine droplets flung out at the moment of impact.
  const spatter = [
    [310, 120, 34], [420, 260, 16], [250, 330, 22], [1290, 150, 40], [1180, 300, 18], [1380, 340, 26],
    [200, 640, 30], [360, 760, 14], [1360, 700, 34], [1240, 610, 15], [700, 90, 20], [940, 110, 12],
    [560, 820, 18], [1060, 830, 24], [140, 200, 12], [1480, 520, 20],
  ];
  return (
    <div className={`ending-fx fx-blood${settled ? " settled" : ""}`} aria-hidden="true">
      <div className="fx-flash" />
      <svg className="fx-stain" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice">
        <defs>
          <filter id="fx-blood-edge" x="-20%" y="-20%" width="140%" height="140%">
            <feTurbulence type="fractalNoise" baseFrequency="0.009 0.014" numOctaves="4" seed="7" />
            <feDisplacementMap in="SourceGraphic" scale="170" />
          </filter>
          <radialGradient id="fx-blood-fill">
            <stop offset="0" stopColor="#2a0007" stopOpacity="0.97" />
            <stop offset="0.7" stopColor="#5c0614" stopOpacity="0.94" />
            <stop offset="0.86" stopColor="#7a0d20" stopOpacity="0.85" />
            <stop offset="1" stopColor="#3a0009" stopOpacity="0" />
          </radialGradient>
        </defs>
        <g filter="url(#fx-blood-edge)">
          {blobs.map(([x, y, r], i) => (
            <circle key={i} className="fx-blob" cx={x} cy={y} r={r} fill="url(#fx-blood-fill)" style={{ animationDelay: `${0.95 + i * 0.09}s` }} />
          ))}
          {spatter.map(([x, y, r], i) => (
            <circle key={`s${i}`} className="fx-spatter" cx={x} cy={y} r={r} fill="#5a0716" style={{ animationDelay: `${0.95 + (i % 5) * 0.03}s` }} />
          ))}
          {drips.map((x, i) => (
            <rect key={`d${i}`} className="fx-drip" x={x} y={-20} width={18 + (i % 3) * 8} height={260 + (i % 4) * 90} rx={12}
              fill="#45000d" style={{ animationDelay: `${1.3 + i * 0.12}s` }} />
          ))}
        </g>
      </svg>
      <div className="fx-veil" />
    </div>
  );
}

/** A chain drawn slowly across the frame while the room darkens. Captivity, not death. */
function ChainFx({ settled }: { settled: boolean }) {
  const links = Array.from({ length: 15 }, (_, i) => i);
  return (
    <div className={`ending-fx fx-chains${settled ? " settled" : ""}`} aria-hidden="true">
      <div className="fx-dark" />
      <svg className="fx-chain" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice">
        <g transform="rotate(-14 800 450)">
          {links.map((i) => (
            <rect key={i} className="fx-link" x={-60 + i * 118} y={i % 2 ? 418 : 400} width={150} height={i % 2 ? 64 : 100} rx={i % 2 ? 32 : 50}
              style={{ animationDelay: `${0.5 + i * 0.12}s` }} />
          ))}
        </g>
      </svg>
    </div>
  );
}

function LightFx({ kind, settled }: { kind: "embrace" | "dawn" | "farewell"; settled: boolean }) {
  return (
    <div className={`ending-fx fx-${kind}${settled ? " settled" : ""}`} aria-hidden="true">
      <div className="fx-glow" />
      {kind === "farewell" && Array.from({ length: 9 }, (_, i) => (
        <i key={i} className="fx-petal" style={{ left: `${8 + i * 10.5}%`, animationDelay: `${(i % 4) * 0.7}s` }} />
      ))}
    </div>
  );
}

function Fx({ presentation, settled }: { presentation: EndingPresentation; settled: boolean }) {
  if (presentation === "blood") return <BloodFx settled={settled} />;
  if (presentation === "chains") return <ChainFx settled={settled} />;
  return <LightFx kind={presentation} settled={settled} />;
}

function LeadScene({ scene }: { scene: LeadIn }) {
  return (
    <>
      {scene.background && <img className="cine-bg" src={scene.background.url} alt="" data-asset={scene.background.id} />}
      <div className="cine-shade" />
      <div className={`lead-figure layout-${scene.layout}`} style={figureStyle(scene)}>
        <img src={scene.url} alt="" data-asset={scene.id} />
      </div>
    </>
  );
}

type Props = {
  ending: Ending;
  onExit: () => void;
  /** Identifies this playthrough's ending so a reload or rerender never plays the cinematic twice. */
  storageKey?: string;
  /** Test hooks. In the game these come from the media query and the saved "seen" flag. */
  reducedMotion?: boolean;
  startAt?: Phase;
};

export default function EndingCinematic({ ending, onExit, storageKey, reducedMotion, startAt }: Props) {
  const presentation = presentationOf(ending);
  const preset = PRESETS[presentation];
  const lead = ending.lead_in ?? [];
  const reduced = reducedMotion ?? prefersReducedMotion();
  // Decided once, on mount: rerenders never restart the sequence.
  const [phase, setPhase] = useState<Phase>(() =>
    startAt ?? (alreadySeen(storageKey) ? "final" : lead.length ? "lead" : reduced ? "final" : "transition"));
  const [step, setStep] = useState(0);
  const settledOnMount = useRef(phase === "final");

  useEffect(() => {
    if (phase !== "transition") return;
    const t = setTimeout(() => setPhase("final"), preset.transitionMs);
    return () => clearTimeout(t);
  }, [phase, preset.transitionMs]);

  useEffect(() => {
    if (phase === "final" && storageKey) {
      try { sessionStorage.setItem(seenKey(storageKey), "1"); } catch { /* private mode: replay is harmless */ }
    }
  }, [phase, storageKey]);

  const advance = () => {
    if (step + 1 < lead.length) setStep(step + 1);
    else setPhase(reduced ? "final" : "transition");
  };

  const scene = lead[Math.min(step, lead.length - 1)];
  const cls = `game-shell cinematic cine-${presentation} phase-${phase}${reduced ? " reduced" : ""}`;
  const common = { className: cls, "data-ending": ending.key, "data-presentation": presentation, "data-phase": phase };

  if (phase === "lead" && scene) {
    return (
      <main {...common}>
        <LeadScene scene={scene} />
        <div className="lead-caption">
          <p>{scene.text}</p>
          <button onClick={advance} autoFocus>Continue</button>
        </div>
      </main>
    );
  }

  if (phase === "transition") {
    // No controls: nothing can be pressed while the moment plays out.
    return (
      <main {...common} aria-busy="true">
        {scene ? <LeadScene scene={scene} /> : <div className="cine-black" />}
        <Fx presentation={presentation} settled={false} />
      </main>
    );
  }

  return (
    <main {...common} className={`${cls} ending-screen${settledOnMount.current ? " revisit" : ""}`}>
      {ending.art && <img className="ending-cg" src={ending.art.url} alt="" data-asset={ending.art.id} />}
      <Fx presentation={presentation} settled />
      <div className="ending-copy">
        <p className="ending-kicker">{preset.kicker}</p>
        <h1 className="ending-title">{ending.title}</h1>
        <div className="ending-mark" aria-hidden="true">VII</div>
        <p className="ending-text">{ending.text}</p>
        <small className="ending-cause">{ending.cause}</small>
        <button className="ending-exit" onClick={onExit}>Return to Main Menu</button>
      </div>
    </main>
  );
}
