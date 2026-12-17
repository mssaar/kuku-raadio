import { test } from "node:test";
import assert from "node:assert/strict";
import { savePosition } from "../site/lib/progress.js";
import { AUTOPLAY_DEFAULTS, AUTOPLAY_FIELDS, loadAutoplay, saveAutoplay, visibleFields, nextEpisodeId } from "../site/lib/autoplay.js";

function mem(init = {}) {
  const m = new Map(Object.entries(init));
  return { getItem: k => m.get(k) ?? null, setItem: (k, v) => m.set(k, String(v)), removeItem: k => m.delete(k) };
}

const ep = (id, date) => ({ id, published_at: `${date}T09:00:00Z` });
// Saade 1: osad 11 (vanim) … 14 (uusim); saade 2: 21, 22; saade 3: 31
const SHOWS = [
  { id: 1, episodes: [ep(14, "2026-12-14"), ep(13, "2026-12-07"), ep(12, "2026-11-30"), ep(11, "2026-11-23")] },
  { id: 2, episodes: [ep(22, "2026-12-16"), ep(21, "2026-12-09")] },
  { id: 3, episodes: [ep(31, "2026-12-10")] },
];

function next(currentId, settings, heard = [], playedAt = {}) {
  const storage = mem();
  for (const id of heard) savePosition(storage, id, 2800, 2800);
  for (const [id, at] of Object.entries(playedAt)) savePosition(storage, id, 600, 2800, at);
  return nextEpisodeId({ shows: SHOWS, currentId, settings: { ...AUTOPLAY_DEFAULTS, ...settings }, storage });
}

test("vaikimisi jääb pleier osa lõpus seisma", () => {
  assert.equal(loadAutoplay(mem()).next, "stop");
  assert.equal(next(12, {}), null);
});

test("mängib sama saate uuemat või vanemat osa", () => {
  assert.equal(next(12, { next: "newer" }), 13);
  assert.equal(next(12, { next: "older" }), 11);
});

test("osade järjekord tuleb kuupäevast, mitte nimekirja järjestusest", () => {
  const shows = [{ id: 1, episodes: [ep(5, "2026-01-01"), ep(900, "2026-03-01"), ep(7, "2026-02-01")] }];
  const args = { shows, currentId: 5, settings: { ...AUTOPLAY_DEFAULTS, next: "newer" }, storage: mem() };
  assert.equal(nextEpisodeId(args), 7);
});

test("kuulatud osa: hüppab üle kuni järgmise kuulamata osani", () => {
  assert.equal(next(11, { next: "newer", heard: "skip" }, [12, 13]), 14);
});

test("kuulatud osa: mängib uuesti, peatub või läheb teise saate juurde", () => {
  assert.equal(next(11, { next: "newer", heard: "play" }, [12]), 12);
  assert.equal(next(11, { next: "newer", heard: "stop" }, [12]), null);
  assert.equal(next(11, { next: "newer", heard: "other" }, [12]), 22);
});

test("kuulatud osa reegel ei puutu kuulamata osa", () => {
  for (const heard of ["play", "skip", "other", "stop"]) assert.equal(next(11, { next: "newer", heard }), 12);
});

test("kui selles suunas osi pole: peatub, võtab teise saate või sama saate ülejäänud kuulamata osad", () => {
  assert.equal(next(14, { next: "newer", end: "stop" }), null);
  assert.equal(next(14, { next: "newer", end: "other" }), 22);
  assert.equal(next(14, { next: "newer", end: "rest" }, [11]), 12);
  assert.equal(next(11, { next: "older", end: "rest" }, [14]), 13);
  assert.equal(next(14, { next: "newer", end: "rest" }, [11, 12, 13]), null);
});

test("lõpureegel kehtib ka siis, kui kõik järgmised osad on kuulatud ja üle hüpatud", () => {
  assert.equal(next(12, { next: "newer", heard: "skip", end: "stop" }, [13, 14]), null);
  assert.equal(next(12, { next: "newer", heard: "skip", end: "other" }, [13, 14]), 22);
});

test("teise saate osa: uusim, vanim või viimati pooleli jäänud kuulamata osa", () => {
  assert.equal(next(12, { next: "other", other: "newest" }), 22);
  assert.equal(next(12, { next: "other", other: "newest" }, [22]), 31);
  assert.equal(next(12, { next: "other", other: "oldest" }), 21);
  assert.equal(next(12, { next: "other", other: "resume" }, [], { 21: 100, 31: 200, 13: 999 }), 31);
  assert.equal(next(12, { next: "other", other: "resume" }), 22, "kui midagi pole pooleli, siis uusim kuulamata");
  assert.equal(next(12, { next: "other" }, [21, 22, 31]), null);
});

test("kui praegust osa enam nimekirjas pole, ei mängi midagi", () => {
  assert.equal(next(999, { next: "newer", end: "other" }), null);
});

test("seaded salvestuvad ja tundmatud väärtused asenduvad vaikimisi väärtusega", () => {
  const s = mem();
  saveAutoplay(s, { ...AUTOPLAY_DEFAULTS, next: "older", heard: "other" });
  assert.deepEqual(loadAutoplay(s), { ...AUTOPLAY_DEFAULTS, next: "older", heard: "other" });
  assert.deepEqual(loadAutoplay(mem({ "kuku.autoplay": "{katki" })), AUTOPLAY_DEFAULTS);
  assert.deepEqual(loadAutoplay(mem({ "kuku.autoplay": '{"next":"xyz","heard":"stop"}' })), { ...AUTOPLAY_DEFAULTS, heard: "stop" });
});

test("seadetes on näha ainult need valikud, mis midagi muudavad", () => {
  const ids = s => visibleFields({ ...AUTOPLAY_DEFAULTS, ...s }).map(f => f.id);
  assert.deepEqual(ids({ next: "stop" }), ["next"]);
  assert.deepEqual(ids({ next: "newer", heard: "skip", end: "stop" }), ["next", "heard", "end"]);
  assert.deepEqual(ids({ next: "newer", heard: "other" }), ["next", "heard", "end", "other"]);
  assert.deepEqual(ids({ next: "older", end: "other" }), ["next", "heard", "end", "other"]);
  assert.deepEqual(ids({ next: "other", heard: "other" }), ["next", "other"]);
});

test("iga vaikimisi väärtus on valikute seas olemas", () => {
  for (const f of AUTOPLAY_FIELDS) assert.ok(f.options.some(o => o.value === AUTOPLAY_DEFAULTS[f.id]), f.id);
});
