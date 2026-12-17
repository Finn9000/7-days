// Renders the ending cinematic for all six endings, using the exact views the backend sends
// (tests/endings.fixture.json, kept current by tools/export_endings.py). Run: npm run test:endings
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

const { default: EndingCinematic, PRESETS } = await import("./.build/EndingCinematic.js");
const endings = JSON.parse(readFileSync(new URL("./endings.fixture.json", import.meta.url), "utf8"));
const css = readFileSync(new URL("../src/index.css", import.meta.url), "utf8");

const TITLES = {
  failure_trust: "Shattered Trust", failure_judgment: "Seventh Midnight", failure_obsession: "Never Leave",
  devotion: "Forever, Together", escape: "The Open Gate", escape_blessing: "The Last Goodbye",
};
const ART = {
  failure_trust: "ending_failure_trust.png", failure_judgment: "ending_failure_judgment.png",
  failure_obsession: "ending_failure_obsession.png", devotion: "devotion_ending.png",
  escape: "ending_escape.png", escape_blessing: "mercy_ending.png",
};
const render = (key, props = {}) =>
  renderToStaticMarkup(createElement(EndingCinematic, { ending: endings[key], onExit: () => {}, ...props }));
const final = (key, props) => render(key, { startAt: "final", reducedMotion: false, ...props });
const KEYS = Object.keys(TITLES);

test("fixture holds all six endings", () => assert.deepEqual(Object.keys(endings).sort(), [...KEYS].sort()));

for (const key of KEYS) {
  test(`${key}: exact title, final art and Return to Main Menu`, () => {
    const html = final(key);
    assert.match(html, new RegExp(`<h1 class="ending-title">${TITLES[key]}</h1>`));
    assert.match(html, new RegExp(`class="ending-cg" src="/assets/7-days/endings/${ART[key].replace(".", "\\.")}"`));
    assert.match(html, /<button class="ending-exit">Return to Main Menu<\/button>/);
    assert.match(html, new RegExp(`data-ending="${key}"`));
    assert.ok(!/Game Over/i.test(html));
  });

  test(`${key}: reduced motion shows the complete ending`, () => {
    // With motion reduced and a lead-in, the lead-in still shows; after it the final frame comes at once.
    const html = final(key, { reducedMotion: true });
    assert.match(html, /class="[^"]*reduced/);
    assert.match(html, new RegExp(TITLES[key]));
    assert.match(html, /Return to Main Menu/);
    assert.match(html, /ending-text/);
    if (!endings[key].lead_in.length) {
      // Escape has no lead-in: reduced motion starts on the final frame.
      const first = render(key, { reducedMotion: true });
      assert.match(first, /data-phase="final"/);
    }
  });
}

test("killing endings play the blood-stain cinematic", () => {
  for (const key of ["failure_trust", "failure_judgment"]) {
    assert.match(render(key, { reducedMotion: false }), /data-phase="lead"/);
    const t = render(key, { startAt: "transition", reducedMotion: false });
    assert.match(t, /fx-blood/);
    assert.match(t, /fx-flash/);
    assert.match(t, /fx-stain/);
    assert.ok(!/<button/.test(t), "no controls while the cinematic plays");
    assert.match(final(key), /fx-blood settled/); // a stain remains at the edges of the final frame
  }
});

test("Never Leave never shows the kill effect", () => {
  for (const phase of ["lead", "transition", "final"]) {
    const html = render("failure_obsession", { startAt: phase, reducedMotion: false });
    assert.ok(!/fx-blood/.test(html), phase);
  }
  assert.match(render("failure_obsession", { startAt: "transition" }), /fx-chains/);
  assert.match(final("failure_obsession"), /You survived, but you are hers/);
});

test("Devotion, Escape and Mercy have their own presentations", () => {
  const fx = { devotion: "fx-embrace", escape: "fx-dawn", escape_blessing: "fx-farewell" };
  for (const [key, cls] of Object.entries(fx)) {
    const html = render(key, { startAt: "transition" });
    assert.match(html, new RegExp(cls));
    for (const other of Object.values(fx).filter((c) => c !== cls)) assert.ok(!html.includes(other));
    assert.ok(!/fx-blood|fx-chains/.test(html));
  }
  assert.notEqual(PRESETS.dawn.kicker, PRESETS.farewell.kicker);
});

test("the effects never cover or block the menu button", () => {
  const rule = (sel) => (css.match(new RegExp(`\\${sel} \\{([^}]*)\\}`)) || [])[1] || "";
  assert.match(rule(".ending-fx"), /pointer-events: none/);
  const z = (sel) => Number((rule(sel).match(/z-index: (\d+)/) || [])[1]);
  assert.ok(z(".ending-copy") > z(".ending-fx"), "copy sits above the effect layer");
  // the button's own animation only fades it in; it has no delay past a few seconds
  assert.match(rule(".ending-exit"), /animation: copy-in [\d.]+s [0-2](\.\d+)?s/);
});
