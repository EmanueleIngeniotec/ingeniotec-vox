"""Voci e nomi delle persone in una call (solo pipeline call).

1. **Voci** (`diarize`): ogni segmento di Whisper è diviso in pezzi di ~3 s; di ogni pezzo
   si calcola l'impronta della voce (embedding sherpa-onnx, modello libero, offline, CPU)
   e i pezzi si raggruppano per somiglianza (clustering agglomerativo). Ogni segmento di
   Whisper riceve la voce che copre più tempo al suo interno. Le voci sono V1, V2, …
   in ordine di tempo parlato.
   **Chi registra**: il suo riquadro in Teams non viene evidenziato in modo riconoscibile
   (riquadro piccolo con le iniziali), quindi dal video non si può riconoscere. Se la
   registrazione ha una seconda traccia audio con il solo microfono (OBS: traccia 1 = tutto,
   traccia 2 = microfono), i pezzi in cui l'energia viene soprattutto dal microfono sono
   di persone nella stanza di chi registra (`microfono: true`) e si raggruppano a parte.
   Le voci del microfono non hanno campioni video (quando parlano, Teams evidenzia il riquadro
   di chi registra, che non si riconosce); i frammenti brevi vanno alla voce grande del
   microfono più simile. Tra queste voci, chi registra (`chi_registra: true`) è la più
   forte nel microfono (è la più vicina) e, se c'è un'impronta salvata dalle call precedenti
   (`impronte.json` in `%LOCALAPPDATA%\\Ingeniotec Vox`), la più simile a quella. Se i due
   indizi non bastano o non concordano, la scelta è segnata come incerta.
2. **Riquadro evidenziato** (`scan_highlights`, `evidence`): sui fotogrammi chiave del video
   si cerca il bordo con cui Teams evidenzia chi parla; per ogni voce si raccolgono
   i riquadri evidenziati mentre parla solo lei e si compone un foglio per Claude,
   che legge il nome nel riquadro o riconosce il volto nella griglia con i nomi.

Modelli in `models/diarizzazione/` (accanto all'eseguibile o nella cartella corrente),
oppure nella cartella indicata da `VOX_DIARIZE_DIR`.
"""

import os
import sys
from pathlib import Path

from .ingresso import (SAMPLE_RATE, SPARSE_KEYS, key_frames, key_interval, keys_decode, mic_pair, open_media, picture,
                       speech_audio, time_origin, video_stream)
from .partecipanti import chiave, presente

MODEL_DIRNAME = "diarizzazione"
EMBEDDING_MODEL = "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"

UNIT_SECONDS = 3.0      # lunghezza indicativa di un pezzo di parlato
PAUSE = 0.35            # s di silenzio tra due parole: possibile cambio di chi parla
MIN_RUN = 0.6           # s: parole di fila sotto questa durata non si staccano al cambio microfono/altri
MIN_PIECE = 1.5         # s: a una pausa si taglia solo se il pezzo dura almeno così
MIN_TURN = 1.0          # un turno più corto dentro un segmento non si stacca (un «sì» sovrapposto)
MIN_UNIT = 1.0          # pezzi più corti si allargano attorno al centro
THRESHOLD = 0.60        # somiglianza (coseno) minima per unire due gruppi
MIN_VOICE = 8.0         # secondi: sotto, una voce si unisce alla più simile …
MERGE_SMALL = 0.35      # … se la somiglianza è almeno questa, altrimenti resta a sé
MIC_SHARE = 0.5         # quota di un pezzo (tempo o energia) che viene dal microfono: da qui parla chi registra
MIC_DOUBT = (0.2, 0.15) # quota del tempo e dell'energia da cui chi parla resta in dubbio («?»)
DOUBT = "V?"            # voce dei pezzi in dubbio: non è una persona, non prende mai un nome
MIC_MAX = 0.9           # se il microfono domina quasi tutto il parlato può essere una copia di tutto l'audio …
MIC_OVER = 0.7          # in un decimo di secondo: quota dell'energia oltre la quale domina il microfono
MIC_SILENT = 2.0        # … ma se tace per almeno questi secondi mentre parla un altro, è il vero microfono
LIT_MINE, LIT_OTHERS = 0.4, 0.6     # quota di fotogrammi con un riquadro evidenziato mentre parla una traccia:
                        # il riquadro di chi registra non si evidenzia mai, quello degli altri quasi sempre
LOUD_GAP = 4.0          # dB: di tanto chi registra deve superare gli altri nel microfono per essere certo
PRINT_MIN = 0.40        # somiglianza minima con l'impronta salvata di chi registra …
PRINT_SURE = 0.60       # … e per dare per certo che una voce sia la sua (di solito 0,85-0,98; un altro fino a 0,58)
PRINT_ALONE = 0.80      # … e perché la voce basti da sola (due persone diverse arrivano a 0,65, la sua sta sopra 0,85)
PRINT_MARGIN = 0.10     # … e vantaggio sulla seconda voce per contare
PRINT_FILE = "impronte.json"
PRINT_KEEP = 10         # l'impronta salvata è la media delle ultime ~10 call
PRINT_SECONDS = 60.0    # s: sotto, la voce di chi registra è troppo poca per salvarne l'impronta

# bordo di chi parla in Microsoft Teams: indaco, (127, 132, 245) nel tema scuro, più scuro e sottile
# (2 px, ~(60, 64, 115)…(96, 90, 160) dopo la compressione) nel tema chiaro. Si riconosce dalla tinta,
# non da un colore fisso: il blu supera rosso e verde, che restano simili tra loro.
BLUE_OVER = 30          # blu − max(rosso, verde)
RG_TOL = 30             # |rosso − verde|
BLUE_MIN = 80
# bordo di chi parla in Google Meet (sempre scuro): azzurro chiaro #A8C7FA, 4 px, ~(155…180, 183…204, 234…255)
MEET_GR = (18, 50)      # verde − rosso (indaco di Teams: ≤ 12)
MEET_BG = 30            # blu − verde, minimo
MEET_MIN = (120, 200)   # rosso e blu minimi
SIDE_COVER = 0.7        # quota di ogni lato del riquadro coperta dal bordo
BOX_W = (80, 1300)      # px: larghezza e altezza ammesse di un riquadro (1080p); sotto i 70 px di altezza
BOX_H = (70, 900)       # c'è la striscia tra due riquadri vicini evidenziati insieme
BOX_RATIO = (0.5, 2.5)  # larghezza/altezza: i riquadri dei partecipanti, non linee lunghe nei contenuti condivisi
REF_HEIGHT = 1080       # le misure in pixel qui sopra valgono per uno schermo alto così …
KEEP_HEIGHT = (1000, 1500)   # … e in questo intervallo l'immagine non si ridimensiona
ZOOM = 1.6              # secondo tentativo se non si trova quasi nessun riquadro (finestra piccola)
HIGHLIGHT_WARN = 0.05   # sotto questa quota di fotogrammi chiave con un riquadro il log avvisa
LAG = 0.8               # s: Teams evidenzia il riquadro con un po' di ritardo
SAMPLES_PER_VOICE = 8
WHOLE_SAMPLES = 6       # fotogrammi interi per una voce senza riquadri riconosciuti
WHOLE_WIDTH = 1560      # px: larghezza a cui Claude vede l'immagine senza ridurla
MIN_AGREE = 2           # campioni concordi per dare per certo il nome di una voce
APART = 5.0             # s: due campioni più vicini di così sono lo stesso momento, non due conferme
MIX_MARGIN = 0.10       # voce mista: vantaggio minimo della persona più simile sulla seconda
MIX_MIN = 1.5           # s: un pezzo più corto di una voce mista non decide da solo
PURE = 0.75             # quota dei campioni con lo stesso nome per dare il nome a tutta la voce


def models_dir() -> Path:
    if os.environ.get("VOX_DIARIZE_DIR"):
        dirs = [Path(os.environ["VOX_DIARIZE_DIR"])]
    else:
        bases = [Path(sys.executable).parent] if getattr(sys, "frozen", False) else []
        bases += [Path.cwd(), Path(__file__).resolve().parents[2]]
        dirs = [b / "models" / MODEL_DIRNAME for b in bases]
    for d in dirs:
        if (d / EMBEDDING_MODEL).is_file():
            return d
    raise FileNotFoundError(
        f"Modello delle voci non trovato: serve models\\{MODEL_DIRNAME}\\{EMBEDDING_MODEL}")


def available() -> bool:
    try:
        import sherpa_onnx  # noqa: F401
        models_dir()
        return True
    except (ImportError, FileNotFoundError):
        return False


# ---------------------------------------------------------------- voci

def glued(word: list) -> bool:
    """Whisper divide «c'è» in « c» e «'è»: la seconda parte non comincia con uno spazio e non si stacca."""
    return bool(word[2]) and not word[2][0].isspace()


def _word_units(i: int, words: list) -> list[tuple[int, float, float]]:
    """Pezzi di ~`UNIT_SECONDS` tagliati tra una parola e l'altra, di preferenza alle pause."""
    out, a = [], 0
    for k in range(len(words)):
        length = words[k][1] - words[a][0]
        pause = words[k + 1][0] - words[k][1] if k + 1 < len(words) else 9.0
        if k + 1 < len(words) and glued(words[k + 1]):
            continue
        if k + 1 == len(words) or length >= UNIT_SECONDS or (pause >= PAUSE and length >= MIN_PIECE):
            out.append((i, words[a][0], max(words[k][1], words[a][0] + 0.05)))
            a = k + 1
    # coda troppo corta: si unisce al pezzo prima, se non c'è una pausa in mezzo
    if len(out) > 1 and out[-1][2] - out[-1][1] < MIN_UNIT and out[-1][1] - out[-2][2] < PAUSE:
        out[-2:] = [(i, out[-2][1], out[-1][2])]
    return out


def _units(segments: list[dict]) -> list[tuple[int, float, float]]:
    units = []
    for i, s in enumerate(segments):
        if s.get("parole"):
            units += _word_units(i, s["parole"])
            continue
        length = s["end"] - s["start"]
        n = max(1, round(length / UNIT_SECONDS))
        for k in range(n):
            units.append((i, s["start"] + k * length / n, s["start"] + (k + 1) * length / n))
    return units


def _embeddings(samples, units, threads: int, progress=None):
    import numpy as np
    import sherpa_onnx as so

    cfg = so.SpeakerEmbeddingExtractorConfig(model=str(models_dir() / EMBEDDING_MODEL),
                                             num_threads=threads)
    ex = so.SpeakerEmbeddingExtractor(cfg)
    out = []
    end = len(samples) / SAMPLE_RATE
    for n, (_, u0, u1) in enumerate(units):
        # Whisper a volte mette segmenti oltre la fine dell'audio (saluti «inventati» sul silenzio
        # finale): il pezzo si riporta dentro l'audio, altrimenti l'impronta esce vuota
        u0, u1 = min(max(u0, 0.0), end), min(max(u1, 0.0), end)
        if u1 - u0 < MIN_UNIT:
            c = min(max((u0 + u1) / 2, MIN_UNIT / 2), max(end - MIN_UNIT / 2, MIN_UNIT / 2))
            u0, u1 = max(0.0, c - MIN_UNIT / 2), c + MIN_UNIT / 2
        x = samples[int(u0 * SAMPLE_RATE):int(u1 * SAMPLE_RATE)]
        st = ex.create_stream()
        st.accept_waveform(SAMPLE_RATE, x)
        st.input_finished()
        out.append(ex.compute(st))
        if progress and n % 200 == 0:
            progress(n / len(units))
    e = np.array(out, dtype=np.float32)
    return e / np.maximum(np.linalg.norm(e, axis=1, keepdims=True), 1e-9)


def _frame_energy(x, hop: int):
    import numpy as np

    n = len(x) // hop
    return (x[:n * hop].astype(np.float64).reshape(n, hop) ** 2).sum(axis=1)


def _unit_energy(x, units, hop: int = 160):
    """Energia e numero di campioni di `x` dentro ogni pezzo."""
    import numpy as np

    cum = np.concatenate([[0.0], np.cumsum(_frame_energy(x, hop))])
    n = len(cum) - 1
    e, length = [], []
    for _, u0, u1 in units:
        a = min(max(0, int(u0 * SAMPLE_RATE / hop)), n)
        b = min(max(a, int(u1 * SAMPLE_RATE / hop)), n)
        e.append(cum[b] - cum[a])
        length.append((b - a) * hop)
    return np.array(e), np.array(length)


def mic_shares(mix, mic, units, hop: int = 160):
    """Per ogni pezzo, quota dell'energia della traccia completa (`mix`) che viene dalla
    traccia del solo microfono (`mic`): ~1 se parla chi è nella stanza, ~0 se parlano gli altri."""
    import numpy as np

    e_mix, _ = _unit_energy(mix, units, hop)
    e_mic, _ = _unit_energy(mic, units, hop)
    return np.where(e_mix > 1e-9, np.minimum(e_mic / np.maximum(e_mix, 1e-9), 2.0), 0.0)


def mic_frames(mix, mic, hop: int = 1600):
    """Per ogni decimo di secondo: (domina il microfono, c'è voce, parla solo un altro)."""
    import numpy as np

    n = min(len(mix), len(mic)) // hop

    def power(x):
        return (x[:n * hop].reshape(n, hop).astype(np.float32) ** 2).mean(axis=1)

    def db(e):
        return 10 * np.log10(e + 1e-12)
    e_mix, e_mic = power(mix), power(mic)
    d_mix, d_mic, d_desk = db(e_mix), db(e_mic), db(np.maximum(e_mix - e_mic, 0))
    # quando il microfono è «attivo»: fondo e voce si misurano solo dove gli altri tacciono, altrimenti
    # l'eco delle casse passerebbe per voce
    quiet = d_mic[d_desk < max(-60.0, float(np.percentile(d_desk, 95)) - 35)]
    if len(quiet) >= 50:
        on = max(float(np.percentile(quiet, 15)) + 6, float(np.percentile(quiet, 98)) - 25, -60.0)
    else:
        on = max(float(np.percentile(d_mic, 98)) - 25, -60.0)
    mine = (d_mic > on) & (e_mic >= MIC_OVER * e_mix)
    loud = d_mix > max(float(np.percentile(d_mix, 95)) - 30, -60.0)
    return mine, mine | loud, loud & (e_mic < 0.1 * e_mix)


def split_on_mic(units: list, segments: list[dict], mine, voice) -> list:
    """Taglia i pezzi tra una parola e l'altra dove si passa dal microfono agli altri: ai cambi di turno
    le parole di uno non restano nel pezzo dell'altro."""
    out = []
    for i, u0, u1 in units:
        words = [w for w in segments[i].get("parole") or [] if u0 - 1e-6 <= w[0] < u1 - 1e-6]
        runs: list[list] = []       # [dal microfono?, prima parola, ultima, secondi]
        for w in words:
            a, b = int(w[0] * 10), max(int(w[0] * 10) + 1, int(round(w[1] * 10)))
            v = int(voice[a:b].sum())
            who = bool(mine[a:b].sum() * 2 >= v) if v else (runs[-1][0] if runs else None)
            if runs and (runs[-1][0] == who or runs[-1][0] is None or glued(w)):
                runs[-1] = [who if runs[-1][0] is None else runs[-1][0], runs[-1][1], w, runs[-1][3] + w[1] - w[0]]
            else:
                runs.append([who, w, w, w[1] - w[0]])
        while len(runs) > 1 and min(r[3] for r in runs) < MIN_RUN:
            k = min(range(len(runs)), key=lambda x: runs[x][3])
            j = max((x for x in (k - 1, k + 1) if 0 <= x < len(runs)), key=lambda x: runs[x][3])
            a, b = min(j, k), max(j, k)
            runs[a:b + 1] = [[runs[j][0], runs[a][1], runs[b][2], runs[a][3] + runs[b][3]]]
            m = 0
            while m + 1 < len(runs):
                if runs[m][0] == runs[m + 1][0]:
                    runs[m:m + 2] = [[runs[m][0], runs[m][1], runs[m + 1][2], runs[m][3] + runs[m + 1][3]]]
                else:
                    m += 1
        if len(runs) < 2:
            out.append((i, u0, u1))
            continue
        edges = [u0, *(r[1][0] for r in runs[1:]), u1]
        out += [(i, a, max(min(b, r[2][1]), a + 0.05) if b != u1 else b) for a, b, r in zip(edges, edges[1:], runs)]
    return out


def mic_verdict(mix, mic, units, hop: int = 1600, frames=None):
    """Per ogni pezzo: 1 parla chi è al microfono, 0 parlano gli altri, 0.5 non si sa.

    La sola energia del pezzo sbaglia quando le voci si toccano: il microfono è spesso 15 dB sotto l'audio
    della riunione, e mezzo secondo di un altro copre tre secondi di chi registra. Si contano quindi i
    decimi di secondo in cui il microfono è attivo e domina; l'energia resta come seconda prova."""
    import numpy as np

    mine, voice, _ = frames or mic_frames(mix, mic, hop)
    n = len(mine)
    energy = mic_shares(mix, mic, units)
    out = np.zeros(len(units))
    for k, (_, u0, u1) in enumerate(units):
        a = min(int(u0 * SAMPLE_RATE / hop), max(n - 1, 0))
        b = max(a + 1, min(int(np.ceil(u1 * SAMPLE_RATE / hop)), n))
        r = mine[a:b].sum() / max(int(voice[a:b].sum()), 1)
        if r >= MIC_SHARE or energy[k] >= MIC_SHARE:
            out[k] = 1
        # l'energia da sola non basta per il dubbio: con le casse vicine l'eco è sempre lì
        elif r >= MIC_DOUBT[0] or (energy[k] >= MIC_DOUBT[1] and r >= MIC_DOUBT[0] / 2):
            out[k] = 0.5
    return out


def mic_levels(mic, units, hop: int = 160):
    """Livello (dBFS) di ogni pezzo nella traccia del microfono."""
    import numpy as np

    e, length = _unit_energy(mic, units, hop)
    return 10 * np.log10(e / np.maximum(length, 1) + 1e-12)


def _centroid(emb, weights):
    import numpy as np

    c = (emb * weights[:, None]).sum(axis=0)
    return c / max(float(np.linalg.norm(c)), 1e-9)


def pick_recorder(stats: dict, saved=None) -> tuple:
    """Chi registra tra le voci del microfono. `stats`: {etichetta: {"db", "centro"}},
    `saved`: impronta salvata di chi registra (o None). Restituisce (etichetta, incerta, motivo)."""
    labs = list(stats)
    db = {lab: stats[lab]["db"] for lab in labs}
    sims = {lab: float(stats[lab]["centro"] @ saved) for lab in labs} if saved is not None else {}
    if len(labs) == 1:
        lab = labs[0]
        if sims and sims[lab] < PRINT_SURE:
            return lab, True, (f"una sola voce nel microfono, poco simile all'impronta salvata "
                               f"di chi registra ({sims[lab]:.2f})")
        return lab, False, "una sola voce nel microfono" + (f" (impronta {sims[lab]:.2f})" if sims else "")
    loud = sorted(labs, key=db.get, reverse=True)
    gap = db[loud[0]] - db[loud[1]]
    loud_ok = gap >= LOUD_GAP
    why_loud = f"la più forte nel microfono (+{gap:.1f} dB)"
    if not sims:
        return loud[0], not loud_ok, why_loud + ("" if loud_ok else ", poco più delle altre")
    near = sorted(labs, key=sims.get, reverse=True)
    margin = sims[near[0]] - sims[near[1]]
    print_ok = sims[near[0]] >= PRINT_SURE and margin >= PRINT_MARGIN
    why_print = f"la più simile all'impronta salvata ({sims[near[0]]:.2f}, +{margin:.2f})"
    if max(sims.values()) < PRINT_SURE:
        return loud[0], True, f"{why_loud}, ma nessuna voce del microfono somiglia all'impronta salvata"
    if near[0] == loud[0]:
        return loud[0], not (loud_ok or print_ok), f"{why_loud} e {why_print}"
    if print_ok and not loud_ok:
        return near[0], False, why_print + f"; volume poco diverso (+{gap:.1f} dB)"
    if loud_ok and not print_ok:
        return loud[0], False, why_loud + "; impronta salvata poco indicativa"
    return loud[0], True, f"{why_loud}, ma l'impronta salvata indica un'altra voce"


def voice_print(diar: dict, emb, vid: str):
    """Impronta media (normalizzata) dei pezzi di una voce."""
    import numpy as np

    idx = [k for k, p in enumerate(diar["pezzi"]) if p[2] == vid]
    if not idx or not len(emb):
        return None
    w = np.array([diar["pezzi"][k][1] - diar["pezzi"][k][0] for k in idx])
    return _centroid(emb[idx], w)


def _prints_file() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Ingeniotec Vox" / PRINT_FILE


def _prints() -> dict:
    import json

    try:
        data = json.loads(_prints_file().read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _print_key(data: dict, name: str) -> str | None:
    """La voce salvata di `name`, comunque sia scritto («Rossi Carlo», «Carlo Rossi»)."""
    want = chiave(name)
    return next((k for k in data if want and chiave(k) == want), None)


def load_print(name: str):
    """Impronta salvata della voce di `name` (chi registra), o None."""
    import numpy as np

    data = _prints()
    p = data.get(_print_key(data, name))
    try:
        if p["chiamate"] <= 1 and "secondi" not in p:
            return None     # una sola call prima della 0.1.3: forse pochi secondi di voce
        if p.get("modello") == EMBEDDING_MODEL:
            return np.array(p["impronta"], np.float32)
    except (KeyError, TypeError, ValueError):
        pass
    return None


def forget_print(name: str) -> bool:
    """Cancella l'impronta salvata di `name` (registrazioni di un altro elaborate per sbaglio come proprie)."""
    import json

    data = _prints()
    key = _print_key(data, name)
    if key is None:
        return False
    del data[key]
    _prints_file().write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    return True


def recorder_doubt(diar: dict, emb, recorder: str, shown: list[str], saved=None, mine: bool = False) -> str:
    """Perché non è certo che la voce del microfono sia di `recorder` («» se è provato).

    Il nome in «Chi registra» resta scritto nella finestra da una call all'altra, ma la registrazione può
    averla fatta un collega: le sue parole uscirebbero con il nome sbagliato. Lo provano la voce, se Vox la
    conosce già e la somiglianza è netta, oppure il nome visto tra i partecipanti, o la risposta alla domanda
    «Chi ha registrato?» (`mine`). Con una sola traccia servono sia la voce sia il nome."""
    mic = diar.get("microfono", {})
    vid = mic.get("chi_registra")
    if not recorder.strip() or not vid:
        return ""
    vec = voice_print(diar, emb, vid)
    seen = presente(recorder, shown)
    unseen = f"non è provato che abbia registrato {recorder}: il suo nome non si legge nella riunione"
    if saved is not None and vec is not None:
        alike = float(vec @ saved)
        if alike < PRINT_SURE:
            return f"la voce di chi ha registrato non somiglia a quella di {recorder} nelle call precedenti"
        if mic.get("da_impronta"):
            return "" if alike >= PRINT_ALONE and seen else unseen if not seen else \
                f"non è provato che questa sia la voce di {recorder}"
        return "" if alike >= PRINT_ALONE or seen else unseen
    if mic.get("da_impronta"):
        return f"non è provato che abbia registrato {recorder}"
    return "" if seen or mine else unseen


def print_match(diar: dict, emb, saved) -> float:
    """Somiglianza della voce di chi registra con quella salvata (0 se una delle due manca)."""
    vid = diar.get("microfono", {}).get("chi_registra")
    vec = voice_print(diar, emb, vid) if vid and saved is not None else None
    return float(vec @ saved) if vec is not None else 0.0


def same_name_elsewhere(diar: dict, emb, voci: dict, recorder: str) -> str:
    """Un'altra voce, diversa da quella del microfono, ha preso il nome di `recorder` dal riquadro evidenziato."""
    vid = diar.get("microfono", {}).get("chi_registra")
    mine = voice_print(diar, emb, vid) if vid else None
    if mine is None or not recorder.strip():
        return ""
    for v, info in voci.items():
        if v == vid or info.get("modo") != "voce" or info["secondi"] < MIN_VOICE or info.get("stanza") \
                or not presente(recorder, [info["nome"]]):
            continue
        other = voice_print(diar, emb, v)
        if other is not None and float(other @ mine) < PRINT_SURE:
            return f"non è provato che abbia registrato {recorder}: nel video il suo riquadro si accende su un'altra voce"
    return ""


def save_print(name: str, vec, seconds: float = 0.0, call: str = "") -> int:
    """Aggiorna l'impronta di `name` con quella di questa call (media mobile).
    Restituisce il numero di call su cui è calcolata. Un'impronta di una sola call salvata prima
    della 0.1.3 (senza «secondi») può venire da pochi secondi di voce: si riparte da questa.
    `call`: la registrazione da cui viene; rifare lo stesso lavoro non la conta due volte."""
    import json

    import numpy as np

    f = _prints_file()
    data = _prints()
    key = _print_key(data, name) or name.strip().casefold()
    old = data.get(key, {})
    n = old.get("chiamate", 0) if old.get("modello") == EMBEDDING_MODEL else 0
    if n == 1 and "secondi" not in old:
        n = 0
    used = old.get("registrazioni", []) if n else []
    if call and call in used:
        return n
    vec = np.asarray(vec, np.float64)
    if n:
        k = min(n, PRINT_KEEP - 1)
        vec = np.asarray(old["impronta"], np.float64) * k + vec
        vec /= max(float(np.linalg.norm(vec)), 1e-9)
    secs = (old.get("secondi", 0.0) if n else 0.0) + float(seconds)
    data[key] = {"nome": name.strip(), "modello": EMBEDDING_MODEL, "chiamate": n + 1,
                 "secondi": round(secs, 1), "registrazioni": [*used, *([call] if call else [])][-50:], "impronta": [round(float(x), 6) for x in vec]}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    return n + 1


def _cluster(emb, weights, threshold: float):
    """Agglomerativo: unisce sempre i due gruppi con i centroidi più simili."""
    import numpy as np

    n = len(emb)
    cen, w = emb.copy(), weights.astype(np.float64).copy()
    members = [[k] for k in range(n)]
    alive = np.ones(n, bool)
    sim = cen @ cen.T
    np.fill_diagonal(sim, -9)
    while alive.sum() > 1:
        i, j = np.unravel_index(np.argmax(sim), sim.shape)
        if sim[i, j] < threshold:
            break
        c = cen[i] * w[i] + cen[j] * w[j]
        cen[i] = c / np.linalg.norm(c)
        w[i] += w[j]
        members[i] += members[j]
        alive[j] = False
        sim[j, :] = sim[:, j] = -9
        row = cen @ cen[i]
        row[~alive] = -9
        row[i] = -9
        sim[i, :] = sim[:, i] = row
    groups = [(members[k], cen[k], w[k]) for k in np.where(alive)[0]]
    # voci con pochissimo parlato: si uniscono alla voce grande più simile, se abbastanza simile
    big = [g for g in groups if g[2] >= MIN_VOICE]
    if big:
        for g in [g for g in groups if g[2] < MIN_VOICE]:
            s = [float(g[1] @ b[1]) for b in big]
            k = int(np.argmax(s))
            if s[k] >= MERGE_SMALL:
                big[k][0].extend(g[0])
                groups.remove(g)
    labels = np.zeros(n, int)
    for gi, (m, _, _) in enumerate(groups):
        labels[m] = gi
    return labels


def split_turns(segments: list[dict], pezzi: list) -> tuple[list[dict], list]:
    """Divide i segmenti di Whisper dove cambia la voce: un segmento può contenere più turni (domanda
    e risposta), e darlo tutto a chi parla di più mette le parole in bocca alla persona sbagliata.
    Restituisce i nuovi segmenti e i pezzi con l'indice aggiornato."""
    by_seg: dict[int, list] = {}
    for p in pezzi:
        by_seg.setdefault(p[3], []).append(p)
    out, new_p = [], []
    for i, s in enumerate(segments):
        mine = by_seg.get(i, [])
        runs: list[list] = []
        for p in mine:
            if runs and runs[-1][-1][2] == p[2]:
                runs[-1].append(p)
            else:
                runs.append([p])

        def length(r):
            return sum(p[1] - p[0] for p in r)
        # i turni troppo corti restano con il vicino più lungo
        while len(runs) > 1 and min(map(length, runs)) < MIN_TURN:
            k = min(range(len(runs)), key=lambda x: length(runs[x]))
            near = [x for x in (k - 1, k + 1) if 0 <= x < len(runs)]
            j = max(near, key=lambda x: length(runs[x]))
            a, b = min(j, k), max(j, k)
            runs[a:b + 1] = [runs[a] + runs[b]]
            # dopo l'unione due vicini possono avere la stessa voce prevalente: diventano uno solo
            m = 0
            while m + 1 < len(runs):
                if _main_voice(runs[m]) == _main_voice(runs[m + 1]):
                    runs[m:m + 2] = [runs[m] + runs[m + 1]]
                else:
                    m += 1
        words = s.get("parole") or []
        if len(runs) < 2 or not words or s.get("incerto") == "ripetizioni":
            new_p += [[p[0], p[1], p[2], len(out)] for p in mine]
            out.append(s)
            continue
        cuts = [r[0][0] for r in runs[1:]]
        groups: list[list] = [[] for _ in runs]
        for w in words:
            groups[sum(w[0] >= c - 1e-6 for c in cuts)].append(w)
        for r, g in zip(runs, groups):
            if g:
                out.append({**s, "start": g[0][0], "end": g[-1][1], "parole": g,
                            "text": "".join(w[2] for w in g).strip()})
            new_p += [[p[0], p[1], p[2], max(len(out) - 1, 0)] for p in r]
    return out, new_p


def _main_voice(run: list) -> str:
    talk: dict = {}
    for p in run:
        talk[p[2]] = talk.get(p[2], 0.0) + p[1] - p[0]
    return max(talk, key=talk.get)


def _by_segment(pezzi: list, n_seg: int, key: int = 2) -> list[dict]:
    """Per ogni segmento di Whisper, l'etichetta (voce o nome) che copre più tempo."""
    votes: list[dict] = [{} for _ in range(n_seg)]
    for p in pezzi:
        lab = p[key]
        votes[p[3]][lab] = votes[p[3]].get(lab, 0.0) + (p[1] - p[0])
    out = []
    for v in votes:
        best = max(v, key=v.get) if v else ""
        out.append({"etichetta": best, "quota": round(v[best] / sum(v.values()), 2) if v else 0.0})
    return out


def _alone(emb, weights, threshold: float, saved) -> bool:
    """Tutto il microfono è una voce sola, ed è quella di chi registra: ha parlato quasi solo lui."""
    if saved is None or not len(emb):
        return False
    lab = _cluster(emb, weights, threshold)
    talk = {g: float(weights[lab == g].sum()) for g in set(lab.tolist())}
    top = max(talk, key=talk.get)
    return talk[top] >= 0.85 * sum(talk.values()) and \
        float(_centroid(emb[lab == top], weights[lab == top]) @ saved) >= PRINT_SURE


def choose_mic(verdicts: dict, units: list, emb, weights, saved=None, lights=None) -> tuple:
    """Quale traccia è il solo microfono: (numero, scelta incerta, motivo).

    Con la registrazione della guida c'è una sola candidata, la 2, e si usa quella. Con tracce separate, o
    più di due, scambiare il microfono con l'audio degli altri darebbe a chi registra le parole di tutti: si
    decide con l'impronta salvata della sua voce o, in Teams, con i riquadri (il suo non si evidenzia mentre
    parla, quello degli altri sì). I riquadri valgono come prova solo se per un'altra traccia si vedono: in
    un video in cui non se ne riconosce nessuno, «nessun riquadro» non dice niente."""
    first = next(iter(verdicts))
    said = {k: (v == 1) for k, v in verdicts.items()}

    def lit(mask) -> float | None:
        """Quota di fotogrammi con un riquadro evidenziato mentre parla chi sta in `mask`."""
        mine = [(units[i][1], units[i][2]) for i in range(len(units)) if mask[i]]
        seen = [bool(f["riquadri"]) for f in (lights() if lights and mine else [])
                if any(a + LAG / 2 <= f["t"] <= b + LAG / 2 for a, b in mine)]
        return sum(seen) / len(seen) if len(seen) >= 5 else None
    if len(verdicts) == 1:
        # come da guida: si usa sempre. Solo se i riquadri dicono l'opposto (accesi quando parla lei, spenti
        # quando parlano gli altri) la traccia può essere l'audio della riunione: allora il nome è incerto
        if saved is not None and said[first].any() and \
                float(_centroid(emb[said[first]], weights[said[first]]) @ saved) >= PRINT_SURE:
            return first, False, ""
        mine = lit(said[first])
        others = lit(verdicts[first] == 0) if mine is not None and mine >= LIT_OTHERS else None
        if others is not None and others <= LIT_MINE:
            return first, True, (f"la traccia {first} sembra l'audio degli altri e non il microfono: controlla le "
                                 "tracce in OBS")
        return first, False, ""
    if saved is not None:
        sims = {k: float(_centroid(emb[m], weights[m]) @ saved) if m.any() else -1.0 for k, m in said.items()}
        best = max(sims, key=sims.get)
        if sims[best] >= PRINT_SURE and sims[best] - max(s for k, s in sims.items() if k != best) >= PRINT_MARGIN:
            return best, False, f"microfono sulla traccia {best} (impronta {sims[best]:.2f})"
    rate = {k: r for k, r in ((k, lit(m)) for k, m in said.items()) if r is not None}
    left = [k for k in verdicts if rate.get(k, 0.0) < LIT_OTHERS]       # le altre sono dei partecipanti
    if left and len(left) < len(verdicts):
        best = min(left, key=lambda k: rate.get(k, 1.0))
        if rate.get(best, 1.0) <= LIT_MINE:
            return best, False, f"microfono sulla traccia {best} (dai riquadri)"
        return best, True, f"microfono forse sulla traccia {best}"
    return first, True, "non è certo quale traccia sia il microfono"


def diarize(audio: Path, segments: list[dict], threshold: float = THRESHOLD,
            threads: int | None = None, progress=None, saved_print=None, lights=None):
    """Assegna una voce a ogni segmento di Whisper. `audio`: video o audio della call.
    `saved_print`: impronta salvata di chi registra, aiuta a sceglierlo tra le voci del microfono.
    `lights`: funzione che dà i riquadri evidenziati del video, usata solo se serve a capire quale
    traccia è il microfono.

    Restituisce (risultato, impronte): il risultato va nel checkpoint `voci.json`, tranne
    `trascrizione` (i segmenti divisi ai cambi di voce, che sostituiscono quelli di Whisper);
    le impronte dei pezzi (matrice numpy) servono ad abbinare i nomi.
    """
    import numpy as np

    samples, mic, audio_info = speech_audio(audio)
    units = _units(segments)
    mic_info = {"tracce": audio_info["tracce"], "usata": False}
    if not units:
        return ({"modello": EMBEDDING_MODEL, "soglia": threshold, "microfono": mic_info, "voci": [],
                 "segmenti": [], "pezzi": [], "trascrizione": segments}, np.zeros((0, 1), np.float32))

    # persone nella stanza di chi registra: pezzi in cui parla soprattutto il microfono (traccia 2)
    views = {}
    for k in audio_info.get("microfoni") or []:
        mix0, mic0 = mic_pair(audio, k)
        views[k] = (mix0, mic0, mic_frames(mix0, mic0))
    if len(views) == 1:         # con più candidate il taglio si fa sulla prima: cambia poco, i pezzi restano gli stessi
        view = next(iter(views.values()))
        units = split_on_mic(units, segments, *view[2][:2])
    emb = _embeddings(samples, units, threads or min(16, os.cpu_count() or 4), progress)
    weights = np.array([u1 - u0 for _, u0, u1 in units])
    is_mic = np.zeros(len(units), bool)
    unsure = np.zeros(len(units), bool)
    forced = copy = False
    if views:
        verdicts = {k: mic_verdict(m, x, units, frames=f) for k, (m, x, f) in views.items()}
        track, forced, why = choose_mic(verdicts, units, emb, weights, saved_print, lights)
        mic_info["traccia"] = track
        mix0, mic0, frames = views[track]
        level = mic_levels(mic0, units)
        is_mic, unsure = verdicts[track] == 1, verdicts[track] == 0.5
        q = float(weights[is_mic].sum() / weights.sum())
        mic_info["quota"] = round(q, 3)
        copy = q > MIC_MAX and float(frames[2].sum()) / 10 < MIC_SILENT
        if copy and not _alone(emb[is_mic], weights[is_mic], threshold, saved_print):
            mic_info["motivo"] = (f"la traccia {track} non è il solo microfono (contiene quasi tutto il "
                                  "parlato): ignorata")
            is_mic[:] = unsure[:] = False
        else:
            mic_info["usata"] = True
            if copy:        # forse è una copia di tutto: ciò che non è la voce di chi registra resta «?»
                other = is_mic & (emb @ saved_print < PRINT_MIN)
                is_mic, unsure = is_mic & ~other, unsure | other
            if why:
                mic_info["motivo_traccia"] = why

    if unsure.all():
        unsure[:] = False
    labels = np.full(len(units), -1)            # −1: in dubbio tra chi registra e gli altri
    rest = np.where(~is_mic & ~unsure)[0]
    if len(rest):
        labels[rest] = _cluster(emb[rest], weights[rest], threshold)
    mic_labs: set = set()
    rec_lab = None
    mic_idx = np.where(is_mic)[0]
    if len(mic_idx):
        base = int(labels[rest].max()) + 1 if len(rest) else 0
        sub = _cluster(emb[mic_idx], weights[mic_idx], threshold)
        # frammenti (un «sì», una risata): impronta e livello poco affidabili, nella stanza ci sono
        # poche persone → vanno alla voce grande del microfono più simile
        talk_sub = {g: float(weights[mic_idx][sub == g].sum()) for g in set(sub.tolist())}
        big_sub = [g for g, s in talk_sub.items() if s >= MIN_VOICE]
        if big_sub:
            cen = {g: _centroid(emb[mic_idx][sub == g], weights[mic_idx][sub == g]) for g in big_sub}
            for g in [g for g in talk_sub if g not in big_sub]:
                c = _centroid(emb[mic_idx][sub == g], weights[mic_idx][sub == g])
                sub[sub == g] = max(big_sub, key=lambda b: float(cen[b] @ c))
        else:
            sub[:] = 0          # poco parlato nel microfono: non si distinguono le persone
        labels[mic_idx] = base + sub
        mic_labs = set(labels[mic_idx].tolist())
        stats = {}
        for lab in mic_labs:
            m = mic_idx[labels[mic_idx] == lab]
            stats[lab] = {"db": float(np.median(level[m])), "centro": _centroid(emb[m], weights[m])}
        # in una copia di tutto l'audio il volume non dice chi è vicino al microfono
        judged = {k: {**s, "db": 0.0} for k, s in stats.items()} if copy else stats
        rec_lab, incerta, motivo = pick_recorder(judged, saved_print)
        if copy:
            motivo = motivo.replace("la più forte nel microfono (+0.0 dB) e ", "")
        mic_info.update(incerta=incerta or forced, scelta=motivo + (f"; {why}" if forced else ""),
                        impronta_salvata=saved_print is not None)

    # voci in ordine di tempo parlato
    talk: dict = {}
    for lab, wt in zip(labels, weights):
        talk[lab] = talk.get(lab, 0.0) + float(wt)
    order = sorted((x for x in talk if x >= 0), key=talk.get, reverse=True)
    name = {-1: DOUBT, **{lab: f"V{k + 1}" for k, lab in enumerate(order)}}
    if -1 in talk:
        mic_info["in_dubbio"] = round(talk[-1], 1)
    pezzi = [[round(u0, 2), round(u1, 2), name[lab], i] for (i, u0, u1), lab in zip(units, labels)]
    segments, pezzi = split_turns(segments, pezzi)
    voices = [{p[2] for p in pezzi if p[3] == i} for i in range(len(segments))] if any(
        s.get("incerto") == "ripetizioni" for s in segments) else None
    seg_out = [{"voce": s["etichetta"], "quota": s["quota"],
                # frase con ripetizioni, non divisibile, detta da più persone: il nome non è certo
                **({"misto": True} if voices and segments[i].get("incerto") == "ripetizioni"
                   and len(voices[i]) > 1 else {})}
               for i, s in enumerate(_by_segment(pezzi, len(segments)))]

    voci = []
    for lab in order:
        idx = [i for i, s in enumerate(seg_out) if s["voce"] == name[lab]]
        voci.append({"id": name[lab], "secondi": round(talk[lab], 1), "segmenti": len(idx),
                     "da": segments[idx[0]]["start"] if idx else None,
                     "a": segments[idx[-1]]["end"] if idx else None,
                     **({"microfono": True, "livello_db": round(stats[lab]["db"], 1)}
                        if lab in mic_labs else {}),
                     **({"chi_registra": True} if lab == rec_lab else {})})
    if rec_lab is not None:
        mic_info["chi_registra"] = name[rec_lab]
    elif not mic_info["usata"] and saved_print is not None:
        # una sola traccia: chi registra si può riconoscere solo dall'impronta delle call precedenti
        sims = sorted(((float(_centroid(emb[labels == lab], weights[labels == lab]) @ saved_print), lab)
                       for lab in order if talk[lab] >= MIN_VOICE), reverse=True)
        if sims and sims[0][0] >= PRINT_ALONE and (len(sims) < 2 or sims[0][0] - sims[1][0] >= PRINT_MARGIN):
            for v in voci:
                if v["id"] == name[sims[0][1]]:
                    v["chi_registra"] = True
            mic_info.update(chi_registra=name[sims[0][1]], da_impronta=round(sims[0][0], 2), incerta=False)
    return ({"modello": EMBEDDING_MODEL, "soglia": threshold, "microfono": mic_info, "voci": voci,
             "segmenti": seg_out, "pezzi": pezzi, "trascrizione": segments}, emb)


def _fill_between(names: list, pezzi: list, idx: list) -> None:
    """Un pezzo dubbio tra due pezzi vicini della stessa voce con lo stesso nome prende quel nome."""
    for a, k in enumerate(idx):
        if names[k] or not 0 < a < len(idx) - 1:
            continue
        p, n = idx[a - 1], idx[a + 1]
        if names[p] and names[p] == names[n] and pezzi[k][0] - pezzi[p][1] < 2 and pezzi[n][0] - pezzi[k][1] < 2:
            names[k] = names[p]


def rarely_lit(diar: dict, scan: list[dict]) -> set[str]:
    """Voci mentre le quali quasi mai c'è un riquadro evidenziato, in un video in cui gli altri lo hanno.

    In Teams il riquadro di chi registra non si evidenzia: con una sola traccia audio la sua voce prenderebbe
    il nome di chi era rimasto acceso. Se il riquadro si accende di rado, il nome non è certo."""
    rate = {}
    for v in diar["voci"]:
        if v.get("microfono") or v.get("chi_registra"):
            continue
        seen = [bool(f["riquadri"]) for f in scan if voice_at(diar, f["t"]) == v["id"]]
        if len(seen) >= 4:
            rate[v["id"]] = sum(seen) / len(seen)
    if not rate or max(rate.values()) < LIT_OTHERS:
        return set()
    return {v for v, r in rate.items() if r < 0.5}


def resolve_names(diar: dict, emb, evid: dict, answer: dict, n_seg: int, recorder: str = "",
                  scan: list[dict] | None = None) -> dict:
    """Nome di ogni voce e di ogni segmento, dai campioni etichettati da Claude.

    - voce di chi registra (dal microfono): `recorder`, se indicato, altrimenti il nome
      proposto da Claude se la certezza non è bassa; le altre voci del microfono (persone
      nella stessa stanza) seguono le regole delle altre voci;
    - voce con un nome in almeno `PURE` dei campioni: tutta la voce prende quel nome;
    - voce con un solo campione, smentito dal nome che Claude ricava dalla conversazione: nessun nome;
    - voce mista (due persone con voci simili unite): ogni suo pezzo va alla persona,
      tra quelle viste nei suoi campioni, con l'impronta media più simile (impronte medie
      calcolate sui campioni di tutte le voci);
    - voce senza campioni utili: il nome proposto da Claude, se la certezza non è bassa.

    Un nome che poggia su un solo campione, o solo sulla conversazione senza certezza alta, è
    **incerto** (`incerta`, e `incerti` per segmento): il report lo tratta come tale. Un pezzo di voce
    mista senza una persona chiaramente più simile resta senza nome: meglio «?» del nome sbagliato.
    """
    import numpy as np

    by_id = {v["voce"]: v for v in answer.get("voci", [])}
    pezzi = diar["pezzi"]

    def piece_at(t: float) -> int | None:
        for k, p in enumerate(pezzi):
            if p[0] <= t - LAG / 2 <= p[1]:
                return k
        return None

    # campioni etichettati: (voce, nome, indice del pezzo)
    labelled = []
    for v, ev in evid.items():
        names = {c["n"]: c["nome"].strip() for c in by_id.get(v, {}).get("campioni", [])}
        for n, s in enumerate(ev["campioni"], 1):
            nome = names.get(n, "")
            k = piece_at(s["t"])
            s["nome"] = nome
            if nome and k is not None:
                labelled.append((v, nome, k))

    centroids = {}
    if len(emb):
        for nome in {x[1] for x in labelled}:
            c = emb[[k for _, n, k in labelled if n == nome]].mean(axis=0)
            centroids[nome] = c / max(float(np.linalg.norm(c)), 1e-9)

    voci = {}
    piece_name = [""] * len(pezzi)
    for v in diar["voci"]:
        vid = v["id"]
        names = [n for vv, n, _ in labelled if vv == vid]
        when = sorted((pezzi[k][0], n) for vv, n, k in labelled if vv == vid)
        cl = by_id.get(vid, {})
        info = {"secondi": v["secondi"], "campioni": len(evid.get(vid, {}).get("campioni", [])),
                "etichettati": len(names), "motivo": cl.get("motivo", "")}
        idx = [k for k, p in enumerate(pezzi) if p[2] == vid]
        if v.get("microfono"):
            info["stanza"] = True
        if v.get("chi_registra"):
            guess = cl.get("nome") if cl.get("certezza") in ("alta", "media") else ""
            mic = diar.get("microfono", {})
            who = recorder.strip()
            if mic.get("dubbio") and guess and cl["certezza"] == "alta":
                who = guess         # non è provato che abbia registrato `recorder`, e la voce sembra di un altro
            info.update(nome=who or guess or "", modo="microfono",
                        incerta=bool(mic.get("incerta") or mic.get("dubbio"))
                        or (not who and cl.get("certezza") != "alta"))
            for k in idx:
                piece_name[k] = info["nome"]
        elif names:
            top = max(set(names), key=names.count)
            share = names.count(top) / len(names)
            info["accordo"] = round(share, 2)
            other = cl.get("nome", "").strip() if cl.get("certezza") in ("alta", "media") else ""
            if len(names) == 1 and other and other != top:
                # un campione solo, smentito dalla conversazione: nessuno dei due nomi è affidabile
                info.update(nome="", modo="non identificata")
                voci[vid] = info
                continue
            if share >= PURE or len(names) == 1 or not centroids:
                info.update(nome=top, modo="voce")
                times = [t for t, n in when if n == top]
                if 1 + sum(b - a > APART for a, b in zip(times, times[1:])) < MIN_AGREE:
                    info["incerta"] = True
                for k in idx:
                    piece_name[k] = top
                # il pezzo in cui si è visto evidenziato un altro non prende il nome della voce
                for vv, n, k in labelled:
                    if vv == vid and n != top:
                        piece_name[k] = ""
            else:
                seen = sorted(set(names))
                info.update(nome=" / ".join(seen), modo="mista")
                mat = np.stack([centroids[n] for n in seen])
                for k in idx:
                    sims = mat @ emb[k]
                    order = np.argsort(sims)[::-1]
                    clear = sims[order[0]] - sims[order[1]] >= MIX_MARGIN
                    if clear and pezzi[k][1] - pezzi[k][0] >= MIX_MIN:
                        piece_name[k] = seen[int(order[0])]
                _fill_between(piece_name, pezzi, idx)
        elif cl.get("nome") and cl.get("certezza") in ("alta", "media"):
            info.update(nome=cl["nome"], modo="conversazione", incerta=cl["certezza"] != "alta")
            for k in idx:
                piece_name[k] = cl["nome"]
        else:
            info.update(nome="", modo="non identificata")
        voci[vid] = info

    for vid in rarely_lit(diar, scan or []):
        if voci[vid]["nome"]:
            voci[vid].update(incerta=True, riquadro_raro=True)

    named = [p + [piece_name[k]] for k, p in enumerate(pezzi)]
    seg = [s["etichetta"] for s in _by_segment(named, n_seg, key=4)]
    total = sum(p[1] - p[0] for p in pezzi) or 1.0
    covered = sum(p[1] - p[0] for k, p in enumerate(pezzi) if piece_name[k])
    talk: dict = {}
    for k, p in enumerate(pezzi):
        if piece_name[k]:
            talk[piece_name[k]] = talk.get(piece_name[k], 0.0) + p[1] - p[0]
    doubt = {v["id"] for v in diar["voci"] if voci[v["id"]].get("incerta")}
    unsure = [(d["voce"] in doubt or bool(d.get("misto"))) and bool(n) for d, n in zip(diar["segmenti"], seg)]
    return {"voci": voci, "segmenti": seg, "incerti": unsure, "copertura": round(covered / total, 3),
            "persone": {n: round(s) for n, s in sorted(talk.items(), key=lambda x: -x[1])}}


# ---------------------------------------------------------------- riquadro evidenziato

def _groups(idx) -> list[tuple[int, int]]:
    out = []
    for x in idx:
        if out and x - out[-1][1] <= 3:
            out[-1] = (out[-1][0], int(x))
        else:
            out.append((int(x), int(x)))
    return out


def highlight_masks(rgb) -> list:
    """Pixel del colore del bordo di chi parla, una maschera per tinta: Teams (tema scuro e
    chiaro) e Google Meet."""
    import numpy as np

    px = rgb.astype(np.int16)
    r, g, b = px[..., 0], px[..., 1], px[..., 2]
    teams = (b - np.maximum(r, g) >= BLUE_OVER) & (np.abs(r - g) <= RG_TOL) & (b >= BLUE_MIN)
    meet = ((g - r >= MEET_GR[0]) & (g - r <= MEET_GR[1]) & (b - g >= MEET_BG)
            & (r >= MEET_MIN[0]) & (b >= MEET_MIN[1]))
    return [teams, meet]


def highlight_boxes(rgb, inset: int = 6) -> list[list[int]]:
    """Rettangoli [x0, y0, x1, y1] con il bordo del colore di chi parla.

    Si cercano sull'unione delle tinte (un bordo piccolo e compresso cade in parte nell'una e
    in parte nell'altra) e su ogni tinta da sola (dentro il bordo azzurro di Meet può esserci
    l'altra tinta, per esempio una felpa blu scuro, che sull'unione riempirebbe l'interno).
    `inset`: spessore del bordo da non contare come interno."""
    import numpy as np

    tints = highlight_masks(rgb)
    found = []
    for mask in [np.logical_or.reduce(tints), *tints]:
        for box in _boxes(mask, inset):
            if not any(all(abs(u - v) <= 8 for u, v in zip(box, o)) for o in found):
                found.append(box)
    # due riquadri vicini evidenziati formano anche rettangoli che li contengono: si tolgono
    return [b for b in found if not any(o != b and o[0] >= b[0] and o[1] >= b[1]
                                        and o[2] <= b[2] and o[3] <= b[3] for o in found)]


def _boxes(mask, inset: int = 6) -> list[list[int]]:
    import numpy as np

    cols = _groups(np.where(mask.sum(0) >= 40)[0])
    rows = _groups(np.where(mask.sum(1) >= 40)[0])
    found = []
    for i, (l0, l1) in enumerate(cols):
        for r0, r1 in cols[i + 1:]:
            x0, x1 = l0, r1
            if not BOX_W[0] <= x1 - x0 <= BOX_W[1]:
                continue
            for a, (t0, t1) in enumerate(rows):
                for b0, b1 in rows[a + 1:]:
                    y0, y1 = t0, b1
                    if not BOX_H[0] <= y1 - y0 <= BOX_H[1]:
                        continue
                    if not BOX_RATIO[0] <= (x1 - x0) / (y1 - y0) <= BOX_RATIO[1]:
                        continue
                    top = mask[t0:t1 + 1, x0:x1].any(0).mean()
                    bot = mask[b0:b1 + 1, x0:x1].any(0).mean()
                    lef = mask[y0:y1, l0:l1 + 1].any(1).mean()
                    rig = mask[y0:y1, r0:r1 + 1].any(1).mean()
                    inner = mask[y0 + inset:y1 - inset, x0 + inset:x1 - inset].mean()
                    if min(top, bot, lef, rig) > SIDE_COVER and inner < 0.05:
                        found.append([x0, y0, x1, y1])
    return [b for b in found if not any(o != b and o[0] >= b[0] and o[1] >= b[1]
                                        and o[2] <= b[2] and o[3] <= b[3] for o in found)]


def work_scale(height: int, zoom: float = 1.0) -> float:
    """Ingrandimento con cui cercare i riquadri: un video a 720p ha bordi di 1–2 px che, così
    com'è, non si riconoscono (4 fotogrammi su 40 invece di 37); riportato a 1080p sì."""
    if KEEP_HEIGHT[0] <= height <= KEEP_HEIGHT[1]:
        return zoom
    ref = REF_HEIGHT if height < KEEP_HEIGHT[0] else 1440
    return zoom * ref / height


def find_boxes(image, zoom: float = 1.0) -> list[list[int]]:
    """`highlight_boxes` su un'immagine PIL di qualsiasi risoluzione, in pixel dell'originale."""
    import numpy as np
    from PIL import Image

    image = image.convert("RGB")
    k = work_scale(image.height, zoom)
    if abs(k - 1) < 0.01:
        return highlight_boxes(np.asarray(image))
    big = image.resize((round(image.width * k), round(image.height * k)), Image.BICUBIC)
    return [[round(v / k) for v in b] for b in highlight_boxes(np.asarray(big), round(6 * zoom))]


def scan_highlights(video: Path, progress=None) -> list[dict]:
    """Riquadri evidenziati sui fotogrammi chiave (veloce: ~1 min per 80 min di 1080p). Se non se ne
    trova quasi nessuno si riprova con l'immagine ingrandita: finestra della riunione piccola."""
    with open_media(video) as c:
        if video_stream(c) is None:
            return []
        duration = (c.duration or 0) / 1e6

    def scan(zoom: float) -> list[dict]:
        out = []
        for t, fr in key_frames(video):
            out.append({"t": round(t, 2), "riquadri": find_boxes(picture(fr), zoom),
                        **({"zoom": zoom} if zoom != 1 else {})})
            if progress and duration:
                progress(min(t / duration, 1.0))
        return out

    def share(res: list[dict]) -> float:
        return sum(bool(f["riquadri"]) for f in res) / max(len(res), 1)

    out = scan(1.0)
    if out and share(out) < HIGHLIGHT_WARN:
        big = scan(ZOOM)
        if share(big) > share(out):
            out = big
    return out


def voice_at(diar: dict, t: float, lag: float = LAG) -> str | None:
    """Voce che parla da sola in tutto l'intervallo [t - lag, t]."""
    found = set()
    covered = 0.0
    for u0, u1, v, *_ in diar["pezzi"]:
        if u1 < t - lag or u0 > t:
            continue
        found.add(v)
        covered += min(u1, t) - max(u0, t - lag)
    return found.pop() if len(found) == 1 and covered >= lag * 0.9 else None


def _spread(items: list, n: int) -> list:
    if len(items) <= n:
        return items
    step = len(items) / n
    return [items[int(k * step + step / 2)] for k in range(n)]


def _grab(video: Path, times: list[float]) -> dict:
    """Fotogrammi (PIL) ai tempi indicati, cercando dal fotogramma chiave precedente."""
    import av

    res = {}
    if not times:
        return res
    if key_interval(str(video)) > SPARSE_KEYS or not keys_decode(str(video)):      # cercare ripartirebbe ogni volta da lontano: un solo giro
        return _grab_in_order(video, sorted(times))
    with open_media(video) as c:
        st = video_stream(c)
        origin = time_origin(c)
        for t in sorted(times):
            try:
                c.seek(int((t + origin) / st.time_base), stream=st, backward=True)
                for fr in c.decode(st):
                    if fr.time is not None and fr.time - origin >= t:
                        res[t] = picture(fr)
                        break
            except av.error.FFmpegError:    # tratto rovinato: quel campione manca
                continue
    return res


def _grab_in_order(video: Path, times: list[float]) -> dict:
    import av

    res, todo = {}, list(times)
    with open_media(video) as c:
        st = video_stream(c)
        st.thread_type = "AUTO"
        origin = time_origin(c)
        packets = c.demux(st)
        while todo:
            try:
                decoded = next(packets).decode()
            except StopIteration:
                break
            except av.error.FFmpegError:
                continue
            for fr in decoded:
                while todo and fr.time is not None and fr.time - origin >= todo[0]:
                    res[todo.pop(0)] = picture(fr)
    return res


def evidence(video: Path, diar: dict, scan: list[dict], out_dir: Path,
             per_voice: int = SAMPLES_PER_VOICE) -> dict:
    """Per ogni voce, fotogrammi in cui parla solo lei e riquadro evidenziato, in un foglio.

    Se di una voce si trovano meno di `MIN_AGREE` riquadri (video compresso, bordo di un colore diverso)
    si aggiungono fotogrammi **interi**, senza riquadro (`file`): chi è evidenziato lo guarda Claude."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if not scan:                # registrazione senza video
        return {}
    zoom = scan[0].get("zoom", 1.0)
    by_voice: dict[str, list[dict]] = {v["id"]: [] for v in diar["voci"]
                                       if v["secondi"] >= MIN_VOICE and not v.get("microfono")
                                       and not v.get("chi_registra")}
    for s in scan:
        if len(s["riquadri"]) != 1:
            continue
        v = voice_at(diar, s["t"])
        if v in by_voice:
            by_voice[v].append({"t": s["t"], "riquadro": s["riquadri"][0]})

    # voci con pochi fotogrammi chiave utili: si cercano fotogrammi dentro i loro pezzi più lunghi
    extra_t: dict[float, str] = {}
    for v, found in by_voice.items():
        if len(found) >= per_voice // 2:
            continue
        pieces = sorted((p for p in diar["pezzi"] if p[2] == v and p[1] - p[0] >= 1.5),
                        key=lambda p: p[1] - p[0], reverse=True)
        for p in pieces[:per_voice]:
            t = round(min(p[0] + LAG + 0.7, p[1]), 2)
            if voice_at(diar, t):
                extra_t[t] = v
    whole: dict[str, list[float]] = {}
    if extra_t:
        for t, img in _grab(video, list(extra_t)).items():
            boxes = find_boxes(img, zoom)
            if len(boxes) == 1:
                by_voice[extra_t[t]].append({"t": t, "riquadro": boxes[0]})
            elif not boxes:
                whole.setdefault(extra_t[t], []).append(t)

    chosen = {v: _spread(sorted(f, key=lambda s: s["t"]), per_voice) for v, f in by_voice.items()}
    for v, f in chosen.items():
        if len(f) < MIN_AGREE:
            f += [{"t": t, "riquadro": None} for t in _spread(sorted(whole.get(v, [])), WHOLE_SAMPLES)]
    need = sorted({s["t"] for f in chosen.values() for s in f})
    images = _keyframes(video, need)
    missing = [t for t in need if t not in images]
    images.update(_grab(video, missing))

    side = _meeting_side(scan, images)
    result = {}
    for v, samples in chosen.items():
        samples = [s for s in samples if s["t"] in images]
        for k, s in enumerate(samples, 1):
            if s["riquadro"] is None:
                s["file"] = f"voce_{v}_{k}.jpg"
                _whole_frame(images[s["t"]], side, out_dir / s["file"])
        sheet = out_dir / f"voce_{v}.jpg"
        if samples:
            _voice_sheet(v, samples, images, sheet)
        result[v] = {"campioni": samples, "foglio": sheet.name if samples else None}
    return result


def _meeting_side(scan: list[dict], images: dict) -> tuple[int, int]:
    """(numero di schermi affiancati, schermo della riunione): quello con più riquadri evidenziati,
    altrimenti il primo a sinistra, come dice la guida."""
    import numpy as np

    from .frames import screens, split

    first = next(iter(images.values()), None)
    if first is None:
        return 1, 0
    n = split([np.asarray(im.convert("L")) for im in list(images.values())[:12]], screens(first.width, first.height))
    count = [0] * n
    for f in scan:
        for b in f["riquadri"]:
            count[min(int((b[0] + b[2]) / 2 // (first.width / n)), n - 1)] += 1
    return n, count.index(max(count))


def _whole_frame(img, side: tuple[int, int], dst: Path) -> None:
    """Lo schermo della riunione per intero, abbastanza grande da vedere il bordo di un riquadro piccolo."""
    from PIL import Image

    n, k = side
    w = img.width / n
    im = img.convert("RGB").crop((round(k * w), 0, round((k + 1) * w), img.height))
    f = WHOLE_WIDTH / im.width
    im.resize((WHOLE_WIDTH, round(im.height * f)), Image.LANCZOS).save(dst, quality=90)


def _keyframes(video: Path, times: list[float]) -> dict:
    want = set(times)
    res = {}
    if not want:
        return res
    for t, fr in key_frames(video):
        if round(t, 2) in want:
            res[round(t, 2)] = picture(fr)
            if len(res) == len(want):
                break
    return res


def _voice_sheet(voice: str, samples: list[dict], images: dict, dst: Path) -> None:
    """Per ogni campione: fotogramma intero ridotto (riquadro in rosso) e riquadro ingrandito."""
    from PIL import Image, ImageDraw, ImageFont

    import numpy as np

    from .frames import hms, screens, split

    try:
        font = ImageFont.truetype("arialbd.ttf", 20)
    except OSError:
        font = ImageFont.load_default()
    W, H = 640, 360            # fotogramma ridotto
    cols = 2
    rows = (len(samples) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 2 * W, rows * H), "white")
    draw = ImageDraw.Draw(sheet)
    first = images[samples[0]["t"]] if samples else None
    n = split([np.asarray(images[s["t"]].convert("L")) for s in samples],
              screens(first.width, first.height)) if first else 1
    for k, s in enumerate(samples):
        im = images[s["t"]].convert("RGB")
        x, y = (k % cols) * 2 * W, (k // cols) * H
        if s["riquadro"] is None:       # fotogramma intero, senza riquadro riconosciuto
            f = min(2 * W / im.width, H / im.height)
            sheet.paste(im.resize((round(im.width * f), round(im.height * f))), (x, y))
            draw.rectangle([x, y, x + 185, y + 28], fill="yellow")
            draw.text((x + 5, y + 3), f"{voice} #{k + 1} · {hms(s['t'])}", fill="black", font=font)
            continue
        x0, y0, x1, y1 = s["riquadro"]
        if n > 1:               # più monitor affiancati: solo lo schermo con il riquadro
            w = im.width / n
            left = round(int((x0 + x1) / 2 // w) * w)
            im = im.crop((left, 0, round(left + w), im.height))
            x0, x1 = x0 - left, x1 - left
        sx, sy = W / im.width, H / im.height
        small = im.resize((W, H))
        ImageDraw.Draw(small).rectangle([x0 * sx - 3, y0 * sy - 3, x1 * sx + 3, y1 * sy + 3],
                                        outline="red", width=4)
        sheet.paste(small, (x, y))
        tile = im.crop((max(0, x0 - 4), max(0, y0 - 4), min(im.width, x1 + 4), min(im.height, y1 + 4)))
        scale = min(W / tile.width, H / tile.height)
        tile = tile.resize((max(1, round(tile.width * scale)), max(1, round(tile.height * scale))))
        sheet.paste(tile, (x + W, y))
        draw.rectangle([x, y, x + 185, y + 28], fill="yellow")
        draw.text((x + 5, y + 3), f"{voice} #{k + 1} · {hms(s['t'])}", fill="black", font=font)
        draw.rectangle([x, y, x + 2 * W - 1, y + H - 1], outline="white", width=2)
    sheet.save(dst, quality=85)
