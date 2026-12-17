// Draws the images the backend chose: the room background and the single central Mira.
// No asset paths or story rules live here; every url comes from the view (app/sprites.py).
import { useEffect, useRef, useState } from "react";
import type { StageImage } from "./api";

const FADE_MS = 360;

type Layer = { key: number; img: StageImage; src: string; leaving: boolean };

/** Loads an image, falling back to img.fallback if it fails. Resolves with the src that loaded, or null. */
function preload(img: StageImage): Promise<string | null> {
  const tryLoad = (src: string) => new Promise<boolean>((ok) => {
    const probe = new Image();
    probe.decoding = "async";
    probe.onerror = () => ok(false);
    // Decode off the main thread before the cross-fade starts, so the swap never stutters.
    probe.onload = () => { (probe.decode ? probe.decode() : Promise.resolve()).then(() => ok(true), () => ok(true)); };
    probe.src = src;
  });
  return tryLoad(img.url).then((ok) => {
    if (ok) return img.url;
    if (!img.fallback) return null;
    return tryLoad(img.fallback).then((fb) => (fb ? img.fallback! : null));
  });
}

/** Cross-fades between images as `img` changes; the old one stays until the new one has loaded. */
function useCrossfade(img: StageImage | null) {
  const [layers, setLayers] = useState<Layer[]>([]);
  const counter = useRef(0);
  const wanted = img ? `${img.id}|${img.url}` : "";

  useEffect(() => {
    let cancelled = false;
    if (!img) {
      setLayers((ls) => ls.map((l) => ({ ...l, leaving: true })));
      const t = setTimeout(() => !cancelled && setLayers([]), FADE_MS);
      return () => { cancelled = true; clearTimeout(t); };
    }
    preload(img).then((src) => {
      if (cancelled || !src) return;
      const key = ++counter.current;
      setLayers((ls) => [...ls.filter((l) => !l.leaving).map((l) => ({ ...l, leaving: true })), { key, img, src, leaving: false }]);
      setTimeout(() => !cancelled && setLayers((ls) => ls.filter((l) => !l.leaving)), FADE_MS + 40);
    });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wanted]);
  return layers;
}

/** The room's background, filling the stage (cover, never stretched). */
export function RoomBackdrop({ image }: { image: StageImage | null }) {
  const layers = useCrossfade(image);
  return (
    <div className="room-backdrop" aria-hidden="true">
      {layers.map((l) => (
        <img key={l.key} className={`room-bg ${l.leaving ? "leaving" : "entering"}`} src={l.src} alt="" decoding="async"
          data-asset={l.img.id} />
      ))}
      <div className="room-light" />
      <div className="room-shade" />
    </div>
  );
}

/** Size of a figure box: every pose is drawn at the same body height (scale from the manifest). */
export function figureStyle(img: StageImage): React.CSSProperties {
  return { "--fig-scale": img.scale, aspectRatio: `${img.width} / ${img.height}` } as React.CSSProperties;
}

/** The one central image of Mira. Nothing else in the gameplay stage draws her. */
export function CentralMira({ image, label }: { image: StageImage | null; label?: string }) {
  const layers = useCrossfade(image);
  return (
    <div className="central-mira" aria-label={label}>
      {layers.map((l) => (
        <div key={l.key} className={`mira-figure layout-${l.img.layout} ${l.leaving ? "leaving" : "entering"}`}
          style={figureStyle(l.img)}>
          <div className="mira-aura" />
          <img className="mira-sprite" src={l.src} alt="" decoding="async" data-asset={l.img.id} />
        </div>
      ))}
    </div>
  );
}
