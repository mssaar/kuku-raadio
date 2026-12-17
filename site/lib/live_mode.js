// Otse-eetri allika (Kuku või muusika) vahetamise reeglid.
// musicHold = kasutaja lülitas muusika ise peale: siis jääb see mängima, kuni ta nupust Kukule tagasi lülitab.

export function applyManualSwitch(live, next) {
  live.musicHold = next === "swiss";
}

/** Kas reklaamikõlli või turvaaja peale tohib allikat automaatselt vahetada? */
export function autoSwitchAllowed(live, target) {
  if (!live.playing || live.musicHold) return false;
  return target === "swiss" ? live.autoReplace : true;
}

/** Reklaamipausi muusika on mänginud liiga kaua ja lõpukõlli pole kuuldud. */
export function safetyReturnDue(live, now, timeoutMs) {
  return autoSwitchAllowed(live, "kuku") && !live.fading
    && live.activeSource === "swiss" && live.adStartedAt > 0 && now - live.adStartedAt >= timeoutMs;
}

/** Kas otse-eetri vaade näitab muusikat (peatatult ainult siis, kui kasutaja valis selle ise)? */
export function showsMusic(live) {
  return live.activeSource === "swiss" && (live.playing || live.musicHold);
}
