// Mida pleier teeb, kui osa saab läbi (seaded ainult selles brauseris).
import { isFinished, lastInProgress } from "./progress.js";

const KEY = "kuku.autoplay";

export const AUTOPLAY_DEFAULTS = { next: "stop", heard: "skip", end: "stop", other: "newest" };

const sameShow = s => s.next === "newer" || s.next === "older";

export const AUTOPLAY_FIELDS = [
  {
    id: "next",
    label: "Kui osa saab läbi",
    visible: () => true,
    options: [
      { value: "stop", label: "Jää seisma" },
      { value: "newer", label: "Mängi sama saate uuemat osa" },
      { value: "older", label: "Mängi sama saate vanemat osa" },
      { value: "other", label: "Mängi teise saate kuulamata osa" },
    ],
  },
  {
    id: "heard",
    label: "Kui järgmine osa on juba kuulatud",
    visible: sameShow,
    options: [
      { value: "skip", label: "Hüppa üle järgmise kuulamata osani" },
      { value: "other", label: "Mängi teise saate kuulamata osa" },
      { value: "play", label: "Mängi see uuesti" },
      { value: "stop", label: "Jää seisma" },
    ],
  },
  {
    id: "end",
    label: "Kui selles suunas rohkem osi pole",
    visible: sameShow,
    options: [
      { value: "stop", label: "Jää seisma" },
      { value: "rest", label: "Mängi sama saate ülejäänud kuulamata osi" },
      { value: "other", label: "Mängi teise saate kuulamata osa" },
    ],
  },
  {
    id: "other",
    label: "Milline teise saate osa valida",
    visible: s => s.next === "other" || (sameShow(s) && (s.heard === "other" || s.end === "other")),
    options: [
      { value: "newest", label: "Uusim kuulamata osa" },
      { value: "oldest", label: "Vanim kuulamata osa" },
      { value: "resume", label: "Viimati pooleli jäänud osa" },
    ],
  },
];

export function visibleFields(settings) {
  return AUTOPLAY_FIELDS.filter(f => f.visible(settings));
}

export function loadAutoplay(storage) {
  let saved = null;
  try { saved = JSON.parse(storage.getItem(KEY)); } catch { /* katkine sisu: vaikimisi seaded */ }
  const settings = { ...AUTOPLAY_DEFAULTS };
  for (const { id, options } of AUTOPLAY_FIELDS) {
    if (options.some(o => o.value === saved?.[id])) settings[id] = saved[id];
  }
  return settings;
}

export function saveAutoplay(storage, settings) {
  storage.setItem(KEY, JSON.stringify(settings));
}

const byDate = (a, b) => a.published_at.localeCompare(b.published_at) || a.id - b.id;

/** Järgmise osa id või null, kui pleier peab seisma jääma. */
export function nextEpisodeId({ shows, currentId, settings, storage }) {
  const show = shows.find(s => s.episodes.some(e => e.id === currentId));
  if (!show || settings.next === "stop") return null;
  const unheard = e => !isFinished(storage, e.id);

  const fromOtherShow = () => {
    const episodes = shows.filter(s => s !== show).flatMap(s => s.episodes).filter(unheard).sort(byDate);
    const resumed = settings.other === "resume" ? lastInProgress(storage, episodes.map(e => e.id)) : null;
    return resumed ?? (settings.other === "oldest" ? episodes[0] : episodes.at(-1))?.id ?? null;
  };
  if (settings.next === "other") return fromOtherShow();

  // Sama saate osad kuulamise suunas
  const episodes = [...show.episodes].sort(byDate);
  if (settings.next === "older") episodes.reverse();
  const at = episodes.findIndex(e => e.id === currentId);
  const following = episodes.slice(at + 1);

  const target = settings.heard === "skip" ? following.find(unheard) : following[0];
  if (target) {
    if (unheard(target) || settings.heard === "play") return target.id;
    return settings.heard === "other" ? fromOtherShow() : null;
  }
  if (settings.end === "rest") return episodes.slice(0, at).find(unheard)?.id ?? null;
  return settings.end === "other" ? fromOtherShow() : null;
}
