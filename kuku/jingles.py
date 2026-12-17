"""Raadio Kuku reklaamikõllide akustiline tuvastaja."""

import math
import os
import shutil
import subprocess
from pathlib import Path
import numpy as np
import scipy.ndimage
import scipy.signal

SAMPLE_RATE = 8000
ASSETS_DIR = Path(__file__).parent / "assets"

# Saate lõpukõlli otsitakse toorsalvestisest alates 54. minutist (seni varaseim lõpp oli 55:02).
OUTRO_SEARCH_START_SEC = 3240
# Mitu sekundit enne etaloni algust kõll päriselt algab (mõõdetud kõigi salvestiste ühisosast).
OUTRO_LEAD_SEC = {214: 0.5, 231: 1.3}
OUTRO_MARGIN_SEC = 0.05
# Reklaamipausi pikkuse piirid: alguskõllist pausi lõpetava tunnuskõllini.
AD_BREAK_MIN_SEC = 40
AD_BREAK_MAX_SEC = 270


def get_ffmpeg() -> str:
    """Tagastab süsteemi ffmpeg käsu või imageio_ffmpeg binaari."""
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def load_audio(path: str | Path, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Laeb helifaili mono float32 massiivina etteantud diskreetimissagedusel."""
    ffmpeg = get_ffmpeg()
    cmd = [
        ffmpeg, "-y",
        "-i", str(path),
        "-ac", "1",
        "-ar", str(sr),
        "-f", "s16le",
        "-"
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
    return np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32)


def _find_peaks(norm_corr: np.ndarray, sr: int, threshold: float = 0.65, min_dist_sec: float = 10.0) -> list[tuple[float, float]]:
    above = np.where(norm_corr >= threshold)[0]
    peaks = []
    if len(above) > 0:
        cur = [above[0]]
        min_samples = int(sr * min_dist_sec)
        for idx in above[1:]:
            if idx - cur[-1] < min_samples:
                cur.append(idx)
            else:
                best = max(cur, key=lambda i: norm_corr[i])
                peaks.append(best)
                cur = [idx]
        if cur:
            best = max(cur, key=lambda i: norm_corr[i])
            peaks.append(best)
    return [(idx / sr, float(norm_corr[idx])) for idx in peaks]


def _robust_find_peaks(
    audio: np.ndarray,
    audio_sq: np.ndarray,
    tpl: np.ndarray,
    sr: int,
    threshold: float = 0.65,
    min_dist_sec: float = 5.0,
) -> list[tuple[float, float]]:
    """Tuvastab etaloni asukohad helis, taludes pikkade kõllide (>4.5s) keskel esinevat väikest voohüpet (±30ms)."""
    n = len(tpl)
    if len(audio) < n or n == 0:
        return []
    if n <= int(4.5 * sr):
        tz = tpl - np.mean(tpl)
        te = np.sum(tz ** 2)
        c = scipy.signal.fftconvolve(audio, tz[::-1], mode="valid")
        e = scipy.signal.fftconvolve(audio_sq, np.ones(n), mode="valid")
        nc = c / np.sqrt(e * te + 1e-6)
        return _find_peaks(nc, sr, threshold=threshold, min_dist_sec=min_dist_sec)

    chunk_len = int(2.5 * sr)
    starts = list(range(0, n - chunk_len + 1, chunk_len))
    if starts[-1] + chunk_len < n:
        starts.append(n - chunk_len)

    out_len = len(audio) - n + 1
    step = max(1, int(round(sr / 100)))  # ~10ms eraldusvõime
    n_bins = out_len // step
    if n_bins == 0:
        return []
    eff_sr = sr / step
    slack_bins = max(1, int(round(0.03 * eff_sr)))  # ±30ms ajahüppe taluvus

    chunk_corrs = []
    for s in starts:
        sub = tpl[s : s + chunk_len]
        sz = sub - np.mean(sub)
        se = np.sum(sz ** 2)
        c = scipy.signal.fftconvolve(audio[s : s + out_len + chunk_len - 1], sz[::-1], mode="valid")
        e = scipy.signal.fftconvolve(audio_sq[s : s + out_len + chunk_len - 1], np.ones(chunk_len), mode="valid")
        nc = c[: n_bins * step] / np.sqrt(e[: n_bins * step] * se + 1e-6)
        nc_ds = nc.reshape(n_bins, step).max(axis=1)
        if s > 0:
            nc_ds = scipy.ndimage.maximum_filter1d(nc_ds, size=2 * slack_bins + 1)
        chunk_corrs.append(nc_ds)

    stacked = np.stack(chunk_corrs, axis=0)
    if len(chunk_corrs) >= 3:
        stacked_sorted = np.sort(stacked, axis=0)
        combined = np.mean(stacked_sorted[1:], axis=0)
    else:
        combined = np.mean(stacked, axis=0)
    return _find_peaks(combined, eff_sr, threshold=threshold, min_dist_sec=min_dist_sec)


def _extend_with_sponsor(
    audio: np.ndarray,
    audio_sq: np.ndarray,
    intro_end_sec: float,
    sponsor_tpls: list[tuple[np.ndarray, float]],
    sr: int,
) -> float:
    """Kui tunnus-introle järgneb vahetult saate sponsori kõll, pikendab lõikepunkti sponsori lõpuni."""
    best_end = intro_end_sec
    for sp_tpl, sp_dur in sponsor_tpls:
        w0 = max(0, int((intro_end_sec - 1.5) * sr))
        w1 = min(len(audio), int((intro_end_sec + 3.0 + sp_dur) * sr))
        if w1 - w0 < len(sp_tpl):
            continue
        sp_peaks = _robust_find_peaks(audio[w0:w1], audio_sq[w0:w1], sp_tpl, sr, threshold=0.65, min_dist_sec=2.0)
        if sp_peaks:
            best_sp = max(sp_peaks, key=lambda x: x[1])
            cand_end = w0 / sr + best_sp[0] + sp_dur
            if cand_end > best_end:
                best_end = cand_end
    return best_end


def _ceil_cut_sec(val: float) -> int:
    """Ümardab lõikepunkti üles täissekundini (50ms varuga täisarvude jaoks), et intro viimane silp ei jääks sisse."""
    return int(math.ceil(val - 0.05))


def _find_outro_cut(
    audio: np.ndarray,
    audio_sq: np.ndarray,
    intro_tpl: np.ndarray,
    show_id: int | None,
    search_from_sec: float,
    ad_start_secs: list[float],
) -> float | None:
    """Leiab hetke vahetult enne saate lõpukõlli, või None, kui kõlli pole.

    Sama tunnuskõll lõpetab ka reklaamipause, seega jäetakse kõrvale kõll, mis järgneb
    esimesena reklaami alguskõllile. Muidu lõigataks ära pausile järgnev saatejutt.
    """
    offset_sec = max(0.0, search_from_sec - AD_BREAK_MAX_SEC)
    i0 = int(offset_sec * SAMPLE_RATE)
    i1 = min(len(audio), int(3600 * SAMPLE_RATE))
    peaks = _robust_find_peaks(audio[i0:i1], audio_sq[i0:i1], intro_tpl, SAMPLE_RATE, threshold=0.65, min_dist_sec=5.0)
    times = [i0 / SAMPLE_RATE + p for p, _ in peaks]
    break_ends = {
        next((t for t in times if start + AD_BREAK_MIN_SEC <= t <= start + AD_BREAK_MAX_SEC), None)
        for start in ad_start_secs
    }
    outros = [t for t in times if t >= search_from_sec and t not in break_ends]
    if not outros:
        return None
    return round(float(outros[-1]) - OUTRO_LEAD_SEC.get(show_id, 0.0) - OUTRO_MARGIN_SEC, 2)


def detect_outro_cut(audio_path: str | Path, show_id: int, assets_dir: Path = None, tail_sec: float = 300) -> float | None:
    """Juba lõigatud osa: kust lõpukõll (ja kõik selle järel) ära lõigata. None, kui lõpus kõlli pole."""
    templates = sorted((assets_dir or ASSETS_DIR).glob(f"saade_{show_id}_lopukoll_*.wav"))
    if not templates:
        return None
    audio = load_audio(audio_path, sr=SAMPLE_RATE)
    search_from = max(0.0, len(audio) / SAMPLE_RATE - tail_sec)
    return _find_outro_cut(audio, audio ** 2, load_audio(templates[0], sr=SAMPLE_RATE), show_id, search_from, [])


def detect_ad_intervals(audio_path: str | Path, assets_dir: Path = None, cut_start: bool = True, show_id: int | None = None) -> list[tuple[float, float]]:
    """Tuvastab helifailist reklaami alguskõllid ja lõpukõllid ning tagastab eemaldatavad intervallid.
    
    Kui show_id on antud ja saatele on olemas oma saatepõhised lõpukõllid (saade_{show_id}_lopukoll_*.wav),
    kasutatakse AINULT selle saate omi. Muul juhul otsitakse üldisest lõpukõllide kogust (puhas_lopukoll_*.wav).
    Kui saatele on olemas ka sponsorikõllid (saade_{show_id}_sponsor_*.wav) ja need kõlavad vahetult pärast
    tunnus-introt, lõigatakse ka sponsori bumber välja.
    """
    assets = assets_dir or ASSETS_DIR
    start_tpl_path = assets / "puhas_alguskoll.wav"
    if not start_tpl_path.exists():
        print(f"Hoiatus: Etalonkõll {start_tpl_path} puudub!")
        fallback = [(0, 413), (1200, 1320), (2000, 2120), (2740, 2860), (3543, 3600)]
        if not cut_start:
            fallback = [(s, e) for s, e in fallback if s > 0]
        return fallback

    audio = load_audio(audio_path, sr=SAMPLE_RATE)
    audio_len_sec = len(audio) / SAMPLE_RATE

    start_tpl = load_audio(start_tpl_path, sr=SAMPLE_RATE)
    start_tpl = start_tpl - np.mean(start_tpl)
    start_energy = np.sum(start_tpl ** 2)

    # 1. Tuvastame alguskõllid üle terve saate
    corr_start = scipy.signal.fftconvolve(audio, start_tpl[::-1], mode="valid")
    audio_sq = audio ** 2
    ones_start = np.ones(len(start_tpl))
    energy_start = scipy.signal.fftconvolve(audio_sq, ones_start, mode="valid")
    norm_corr_start = corr_start / np.sqrt(energy_start * start_energy + 1e-6)

    all_start_peaks = _find_peaks(norm_corr_start, SAMPLE_RATE, threshold=0.70, min_dist_sec=10.0)

    # 2. Laeme lõpukõllide ja valikuliste sponsorikõllide etalonid.
    # Kui saatele on sätestatud konkreetsed saatepõhised lõpukõllid (nt saade_{show_id}_lopukoll_*.wav),
    # siis arvestatakse AINULT neid. Muul juhul otsitakse üldisest hunnikust (puhas_lopukoll_*.wav).
    end_tpls: list[tuple[np.ndarray, float]] = []
    sponsor_tpls: list[tuple[np.ndarray, float]] = []
    show_specific_templates = []
    if show_id is not None:
        show_specific_templates = sorted(assets.glob(f"saade_{show_id}_lopukoll_*.wav"))
        if not show_specific_templates:
            show_dir = assets / "shows" / str(show_id)
            if show_dir.exists():
                show_specific_templates = sorted(show_dir.glob("*.wav"))
        for sp_path in sorted(assets.glob(f"saade_{show_id}_sponsor_*.wav")):
            sp = load_audio(sp_path, sr=SAMPLE_RATE)
            sponsor_tpls.append((sp, len(sp) / SAMPLE_RATE))

    target_templates = show_specific_templates if show_specific_templates else sorted(assets.glob("puhas_lopukoll_*.wav"))

    for p in target_templates:
        t = load_audio(p, sr=SAMPLE_RATE)
        end_tpls.append((t, len(t) / SAMPLE_RATE))

    # 3. Saate alguse ja lõpu paika lõikamine tunnus-intro või vaikeaegade järgi:
    # Kui saatele on spetsiifiline tunnus-intro, otsitakse saate algust aknast [180s, 600s]
    # ja lõpukõlli alates 54. minutist. Muul juhul kasutatakse vaikeaegu (0-413s ja 3543s-lõpp).
    intervals: list[tuple[float, float]] = []
    start_cut_sec = 413
    if cut_start:
        if show_specific_templates and end_tpls and audio_len_sec >= 180:
            intro_tpl, intro_dur = end_tpls[0]
            search_start_idx = int(180 * SAMPLE_RATE)
            search_end_idx = min(len(audio), int(600 * SAMPLE_RATE))
            if search_end_idx - search_start_idx >= len(intro_tpl):
                win_audio = audio[search_start_idx:search_end_idx]
                win_sq = audio_sq[search_start_idx:search_end_idx]
                intro_peaks = _robust_find_peaks(win_audio, win_sq, intro_tpl, SAMPLE_RATE, threshold=0.65, min_dist_sec=5.0)
                if intro_peaks:
                    best_intro = max(intro_peaks, key=lambda x: x[1])
                    intro_end_sec = 180.0 + best_intro[0] + intro_dur
                    intro_end_sec = _extend_with_sponsor(audio, audio_sq, intro_end_sec, sponsor_tpls, SAMPLE_RATE)
                    start_cut_sec = _ceil_cut_sec(intro_end_sec)
        intervals.append((0, start_cut_sec))

    end_cut_sec = 3543
    break_search_limit_sec = audio_len_sec
    if show_specific_templates and end_tpls and audio_len_sec >= OUTRO_SEARCH_START_SEC:
        outro_cut = _find_outro_cut(
            audio, audio_sq, end_tpls[0][0], show_id, OUTRO_SEARCH_START_SEC, [p[0] for p in all_start_peaks]
        )
        if outro_cut is not None:
            end_cut_sec = break_search_limit_sec = outro_cut

    min_mid_start = start_cut_sec if cut_start else 0
    mid_show_starts = [p for p in all_start_peaks if min_mid_start <= p[0] <= end_cut_sec]

    for start_sec, sim in mid_show_starts:
        # Otsime pausi lõpetavat kõlli 40 s kuni 4,5 min pärast pausi algust, aga mitte saate lõpukõllist kaugemalt
        search_start = int((start_sec + AD_BREAK_MIN_SEC) * SAMPLE_RATE)
        search_end = min(len(audio), int(min(start_sec + AD_BREAK_MAX_SEC, break_search_limit_sec) * SAMPLE_RATE))
        window_audio = audio[search_start:search_end]
        window_sq = audio_sq[search_start:search_end]

        best_end_sec = None
        best_end_score = 0.0
        best_tpl_len = 4.0

        for tpl_end, tpl_dur in end_tpls:
            end_peaks = _robust_find_peaks(window_audio, window_sq, tpl_end, SAMPLE_RATE, threshold=0.60, min_dist_sec=5.0)
            for p_offset, score in end_peaks:
                if score > best_end_score:
                    best_end_score = score
                    best_end_sec = (start_sec + AD_BREAK_MIN_SEC) + p_offset
                    best_tpl_len = tpl_dur

        if best_end_sec is not None and best_end_score >= 0.60:
            raw_end = best_end_sec + best_tpl_len
            raw_end = _extend_with_sponsor(audio, audio_sq, raw_end, sponsor_tpls, SAMPLE_RATE)
            end_time = _ceil_cut_sec(raw_end)
        else:
            # Fallback: tavapärane 90s reklaamipaus
            end_time = int(round(start_sec + 90))

        intervals.append((int(round(start_sec)), end_time))

    # Lõpu kärpimine (ainult siis, kui salvestus ulatub üle tuvastatud saate lõpu)
    if audio_len_sec > end_cut_sec:
        intervals.append((end_cut_sec, int(round(audio_len_sec))))
    return sorted(intervals)
