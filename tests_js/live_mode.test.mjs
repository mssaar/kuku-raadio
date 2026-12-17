import { test } from "node:test";
import assert from "node:assert/strict";
import { applyManualSwitch, autoSwitchAllowed, safetyReturnDue, showsMusic } from "../site/lib/live_mode.js";

const TIMEOUT = 120 * 1000;

function live(over = {}) {
  return { playing: true, fading: false, activeSource: "kuku", autoReplace: true, musicHold: false, adStartedAt: 0, ...over };
}

test("ise muusikale lülitades ei too turvatagastus Kukut tagasi ka tunde hiljem", () => {
  const s = live();
  applyManualSwitch(s, "swiss");
  s.activeSource = "swiss";
  s.adStartedAt = 1000; // ka siis, kui reklaamiaeg jäi varasemast üles
  assert.equal(safetyReturnDue(s, 1000 + 5 * 60 * 60 * 1000, TIMEOUT), false);
});

test("ise valitud muusika ajal ei vaheta reklaamikõllid allikat", () => {
  const s = live({ activeSource: "swiss" });
  applyManualSwitch(s, "swiss");
  assert.equal(autoSwitchAllowed(s, "kuku"), false);
  assert.equal(autoSwitchAllowed(s, "swiss"), false);
});

test("ise Kukule tagasi lülitades hakkab reklaamide asendamine uuesti tööle", () => {
  const s = live({ activeSource: "swiss", musicHold: true });
  applyManualSwitch(s, "kuku");
  assert.equal(s.musicHold, false);
  assert.equal(autoSwitchAllowed(s, "swiss"), true);
});

test("automaatne reklaamipausi muusika lõpeb endiselt 2 minuti pärast", () => {
  const s = live({ activeSource: "swiss", adStartedAt: 1000 });
  assert.equal(safetyReturnDue(s, 1000 + TIMEOUT - 1, TIMEOUT), false);
  assert.equal(safetyReturnDue(s, 1000 + TIMEOUT, TIMEOUT), true);
  assert.equal(autoSwitchAllowed(s, "kuku"), true);
});

test("turvatagastus ei käivitu Kuku peal, ülemineku ajal ega peatatult", () => {
  const due = over => safetyReturnDue(live({ activeSource: "swiss", adStartedAt: 1, ...over }), 1 + TIMEOUT, TIMEOUT);
  assert.equal(due({ activeSource: "kuku" }), false);
  assert.equal(due({ fading: true }), false);
  assert.equal(due({ playing: false }), false);
});

test("kui reklaamide asendamine on väljas, ei lülitu automaatselt muusikale", () => {
  assert.equal(autoSwitchAllowed(live({ autoReplace: false }), "swiss"), false);
  assert.equal(autoSwitchAllowed(live({ playing: false }), "swiss"), false);
});

test("peatatud vaade näitab muusikat ainult siis, kui kasutaja valis selle ise", () => {
  assert.equal(showsMusic(live({ activeSource: "swiss" })), true);
  assert.equal(showsMusic(live({ activeSource: "swiss", playing: false })), false);
  assert.equal(showsMusic(live({ activeSource: "swiss", playing: false, musicHold: true })), true);
  assert.equal(showsMusic(live()), false);
});
