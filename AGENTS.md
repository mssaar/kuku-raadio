# AGENTS.md — Kuku Raadio Arhiiv

## 1. Projekti ülevaade ja eesmärk
Isiklik Raadio Kuku saadete arhiiv ja otse-eetri salvestaja. Kasutaja saab veebilehel (GitHub Pages) valida saated, mille uued osad salvestatakse automaatselt (kas järelkuulamise API-st või otse-eetri voost) GitHubi *Releases* alla ning on 6 kuud reklaamivabalt kuulatavad telefonis või arvutis.

## 2. Tehnoloogiad
- **Taustaloogika ja salvestamine:** Python 3.12 (`urllib`, `pytz`, `ffmpeg` striimi salvestamiseks ja reklaamide lõikamiseks)
- **Veebiliides (`site/`):** Staatiline HTML/CSS/vanilla JS (ES-moodulid, ilma build-sammuta), majutatud GitHub Pages'is
- **Andmehoidla:** JSON-failid kaustas `site/data/` (`shows.json`, `library.json`, `catalog.json`, `status.json`, `config.json`) ja MP3-helifailid GitHub Releases'is
- **Automaatika:** GitHub Actions (`.github/workflows/sync.yml` ja `.github/workflows/record_live.yml`)

## 3. Kaustastruktuur ja peamised failid
- `kuku/api.py` — Kuku järelkuulamise API klient (`api.postimees.ee` / `kuku.pleier.ee`) ja vastuste valideerimine
- `kuku/logic.py` — Osade allalaadimise ja aegunud osade (6 kuud) kustutamise äriloogika
- `kuku/releases.py` — GitHub Releases ja Issues API klient
- `kuku/sync.py` — Taustatöö järelkuulamise sünkroniseerimiseks (`python -m kuku.sync`)
- `kuku/live.py` — Otse-eetri saatekava tuvastamine (`get_premiere_schedules`, `should_record_now`) ja reklaamide eemaldamine (`remove_ads`)
- `kuku/jingles.py` — Akustiline reklaamikõllide tuvastaja (`detect_ad_intervals`) ja FFT korrelatsioon
- `kuku/assets/` — Kuku ametlikud reklaamikõllide helinäidised (`puhas_alguskoll.wav`, `puhas_lopukoll_*.wav`)
- `kuku/recut.py` — Juba salvestatud osade uuesti lõikamine (üks osa või `--all`); töövoog `.github/workflows/recut_all.yml`
- `kuku/record_live.py` — Otse-eetri striimi (`STREAM_URL`) salvestamise ja GitHub Releases'isse üleslaadimise CLI tööriist
- `kuku/auto_record.py` — Automaatne otse-eetri kontrollija ja salvestaja (`python -m kuku.auto_record`)
- `cloudflare-worker/` — Cloudflare Worker helivoo vahendaja (Audio Proxy) iOS/Safari toeks
- `site/` — Veebirakenduse esikülg (`index.html`, `app.js`, `style.css`, `lib/`)
  - `site/lib/live_mode.js` — otse-eetri allika vahetamise reeglid. Kui kasutaja lülitab muusika ise peale (`musicHold`), ei too ükski automaatika (reklaamikõll, 2 min turvatagastus, paus) Kukut tagasi enne, kui kasutaja ise nuppu vajutab
  - `site/lib/autoplay.js` — mida pleier pärast osa lõppu teeb (seaded `localStorage`'is võtmega `kuku.autoplay`; vaikimisi jääb seisma)
  - Uue `site/lib/` faili lisamisel lisa see ka `site/sw.js` nimekirja ning tõsta versiooni nii `sw.js`-is kui ka `lib/version.js`-is
- `tests/` — Pythoni üksustestid (`pytest`)
- `tests_js/` — JavaScripti üksustestid (`node --test`)

## 4. Testimine ja arenduskäsud
- Pythoni sõltuvused: `pip install -r requirements.txt`
- Pythoni testid: `python -m pytest`
- JavaScripti testid (Node 22+): `npm test`
- Kohalik veebiserver: `python -m http.server -d site 8000`

## 5. Koodi- ja stiilinõuded
- Kasutajaliidese ja dokumentatsiooni keel on **eesti keel** (mittetehniline, selge, kasutajasõbralik).
- Veebileht töötab täielikult staatilisena ilma kompileerimiseta (vanilla ES modules).
- Iga muudatuse järel tuleb käivitada nii Pythoni (`pytest`) kui ka JS (`npm test`) testid.

## 6. Reklaamikõllide ja lõikamise reeglid
- **Saatepõhised lõpukõllid ja tunnus-introd (`kuku/assets/saade_{show_id}_lopukoll_*.wav`):** Kõigil neljal jälgitaval saatel on oma täispikk saatepõhine tunnus-intro (8,4–9,2 s) ning sponsoriga saadetel eraldi sponsori bumber (`kuku/assets/saade_{show_id}_sponsor_*.wav`):
  - Tarkade Klubi (`231`): `saade_231_lopukoll_1.wav` (8,75 s) + `saade_231_sponsor_1.wav` (7,15 s, Postimehe raamatukirjastus)
  - Digitund (`209`): `saade_209_lopukoll_1.wav` (8,40 s) + `saade_209_sponsor_1.wav` (5,20 s, Telia)
  - Buum (`214`): `saade_214_lopukoll_1.wav` (8,95 s) + `saade_214_sponsor_1.wav` (3,50 s, SEB Pank)
  - Jäljed gloobusel (`111513`): `saade_111513_lopukoll_1.wav` (9,15 s; sponsori bumber puudub)
  Kui saatele on lisatud oma saatepõhine lõpukõll või tunnus-intro, kasutatakse salvestamisel ja recut'imisel AINULT selle saate omi. Kui saatele pole spetsiifilist kõlli sätestatud, otsitakse üldisest hunnikust (`puhas_lopukoll_*.wav`).
- **Voohüppekindel tuvastus (`_robust_find_peaks`):** Pikemate kui 4,5 s etalonide puhul jagatakse kõll 2,5 s lõikudeks ±30 ms nihketaluvusega, et üksikud otse-eetri MP3-voo kaadrihüpped (nt ~5 ms keset kõlli) ei rikuks tuvastust.
- **Sponsori bumberi eemaldamine (`_extend_with_sponsor`):** Kui tunnus-introle järgneb vahetult saate sponsori kõll, pikendatakse lõikepunkti (nii saate alguses kui ka reklaamipauside lõpus) sponsori lõpuni; sponsori puudumisel või muutumisel lõigatakse ainult tunnus-intro ilma saatejuttu riivamata.
- **Otsinguaken:** Reklaamipausi lõpetavat kõlli otsitakse vahemikust `[start_sec + 40s, start_sec + 270s]` (lühim seni nähtud paus oli 53 s, pikim kuni 4,5 min).
- **Saate alguse ja lõpu lõikamine tunnus-intro järgi:**
  - Kui saatele on olemas oma tunnus-intro, otsitakse saate algust aknast `[180s, 600s]`. Uudised, eelreklaamid, tunnus-intro ja vahetult järgnev sponsori bumber lõigatakse välja (ümardades üles täissekundini), nii et saade algab puhtalt vahetult jutu algusest.
  - Saate lõpukõlli (sama tunnus-intro) otsitakse alates 54. minutist (`OUTRO_SEARCH_START_SEC`) ja saade lõigatakse läbi **vahetult enne kõlli**: kõll, sponsor ja järgnevad reklaamid ei jää sisse. Kõlli, mis järgneb esimesena reklaami alguskõllile, loetakse reklaamipausi lõpuks, mitte saate lõpuks.
  - Buumil ja Tarkade klubil algab kõll enne etaloni algust (`OUTRO_LEAD_SEC`: 0,5 s ja 1,3 s, mõõdetud 30 salvestiselt). Uue etaloni lisamisel mõõda see uuesti.
  - Kui saatele pole spetsiifilist introt sätestatud või seda ei tuvastata, jäävad kasutusse vaikeajad `(0, 413)` (6:53) ja `3543` (59:03, +80s pikendatud).
- **Vanade osade uuesti lõikamine:** kui lõikereeglid muutuvad, käivita töövoog *Lõika kõik osad uuesti* (`python -m kuku.recut --all`). Toorsalvestisega (`raw-<id>.mp3`) osad lõigatakse täielikult uuesti. Toorsalvestiseta osadel eemaldatakse ainult lõpukõll ja muutmata fail jääb alles nimega `algne-<id>.mp3`.
