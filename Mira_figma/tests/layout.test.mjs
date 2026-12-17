// Layout rules that the Phase 2.5 browser checks depend on, read straight from the stylesheet.
// (The real measurements at 320 to 1920 px were done in Chrome; this guards the rules from regressions.)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8");
const app = readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
const block = (query) => {
  const i = css.indexOf(`@media (${query})`);
  assert.notEqual(i, -1, query);
  let depth = 0;
  for (let j = css.indexOf("{", i); j < css.length; j++) {
    if (css[j] === "{") depth++;
    if (css[j] === "}" && --depth === 0) return css.slice(i, j);
  }
  return "";
};

test("phones: the top bar becomes two rows and the stage starts below it", () => {
  const phone = block("max-width: 560px");
  assert.match(phone, /--topbar-h: 104px/);
  assert.match(phone, /\.topbar nav \{[^}]*grid-column: 1 \/ -1/);
  assert.match(phone, /\.topbar nav button \{[^}]*flex: 1 1 0[^}]*min-width: 44px/);
  assert.match(css, /\.stage \{ position: absolute; inset: var\(--topbar-h, 68px\) 0 0; \}/);
});

test("desktop top bar is unchanged: 68 px, 70 px buttons", () => {
  assert.match(css, /\.topbar \{ position: relative; z-index: 20; height: 68px;/);
  assert.match(css, /\.topbar nav button \{ position: relative; width: 70px;/);
});

test("the six top-bar controls are all still rendered (none hidden on small screens)", () => {
  const nav = app.slice(app.indexOf('<header className="topbar">'), app.indexOf("</header>"));
  assert.equal((nav.match(/<button /g) || []).length, 6);
  assert.doesNotMatch(css, /\.topbar nav button \{[^}]*display: none/); // (labels may hide; buttons never)
});

test("talking in your own words stays available on tablets and phones", () => {
  assert.doesNotMatch(block("max-width: 800px"), /\.free-text \{ display: none; \}/);
  assert.match(block("max-width: 560px"), /\.free-text \{ display: flex; height: 44px;/);
});

test("touch targets on phones are at least 44 px", () => {
  const phone = block("max-width: 560px");
  assert.match(phone, /\.choices button \{[^}]*min-height: 44px/);
  assert.match(phone, /\.action-row button \{[^}]*min-height: 44px/);
  assert.match(css, /\.ending-exit \{[^}]*min-height: 44px/);
});

test("time of day: morning, afternoon and evening grade the room only; night keeps its look", () => {
  for (const p of ["morning", "afternoon", "evening"]) {
    assert.match(css, new RegExp(`\\.phase-${p} \\.room-bg \\{ filter:`), p);
    assert.match(css, new RegExp(`\\.phase-${p} \\.room-light \\{ opacity: 1;`), p);
  }
  assert.match(css, /\.phase-night \.stage \{ filter: brightness\(\.82\) saturate\(\.9\); \}/);
  assert.doesNotMatch(css, /\.phase-(morning|afternoon|evening) \.mira/);
  assert.match(app, /phase-\$\{v\.clock\.phase\}/);
});

test("the window view is drawn only from the backend's stage.through", () => {
  assert.match(app, /v\.stage\?\.through && \(/);
  assert.match(css, /\.through-window \{/);
});
