"""Controllo del file in ingresso e lettura robusta dell'audio e dei fotogrammi.

A Vox può arrivare qualsiasi registrazione: solo audio, bassa risoluzione, volume basso, microfono
su una traccia a parte, file interrotto a metà. Qui si decide come leggerla e si raccolgono gli
**avvisi** (in italiano, per chi legge il report) su ciò che può averne ridotto la precisione.
"""

from functools import lru_cache
from pathlib import Path

SAMPLE_RATE = 16000
SPARSE_KEYS = 15.0      # s: con i fotogrammi chiave più radi di così si decodifica tutto il video …
SPARSE_STEP = 5.0       # … e se ne guarda uno ogni 5 s
FAR_START = 60.0        # s: un file che «comincia» così tardi ha solo l'orologio spostato
GAP = 0.2               # s: buco nei tempi dell'audio da riempire con silenzio
XCORR_LAG = 800         # campioni (50 ms): ritardo massimo tra le tracce nel confronto
LOW_LEVEL = -32.0       # dBFS (95° percentile al secondo): sotto, l'audio è basso e si alza …
TARGET_LEVEL = -20.0    # … fino a questo livello
MAX_GAIN = 45.0         # dB
SILENT = -75.0          # dBFS: traccia muta

NO_VIDEO = "la registrazione contiene solo l'audio: niente schermate e nomi ricavati solo da ciò che si dice"


class RegistrazioneError(RuntimeError):
    """Registrazione che non si può elaborare: il messaggio è per l'utente."""


def open_media(path: Path):
    """`av.open` con un messaggio comprensibile se il file è rovinato."""
    import av

    try:
        return av.open(str(path))
    except (av.error.FFmpegError, OSError) as exc:
        raise RegistrazioneError(
            f"Il file «{Path(path).name}» non si apre: è rovinato, incompleto o non è una registrazione. "
            "Succede se il PC si è spento mentre registrava o se la copia non era finita: ricopialo "
            "dall'originale e riprova. Per le prossime registrazioni in OBS scegli il formato mkv "
            f"o MP4 ibrido, che resta leggibile anche se si interrompe. ({exc})") from exc


def video_stream(container):
    """La traccia video, esclusa la copertina che alcuni file audio portano con sé (None se non c'è)."""
    for st in container.streams.video:
        if "attached_pic" in str(getattr(st, "disposition", "")).lower():
            continue
        return st
    return None


def has_video(path: Path) -> bool:
    with open_media(path) as c:
        return video_stream(c) is not None


def time_origin(container) -> float:
    """Tempo da togliere a tutti i fotogrammi se l'orologio del file non parte da zero."""
    t = (container.start_time or 0) / 1e6
    return t if abs(t) > FAR_START else 0.0


# ---------------------------------------------------------------- audio

def _decode_track(path: Path, track: int, limit: int | None):
    """Traccia audio → mono float32 a 16 kHz, allineata ai tempi del file: i pacchetti rovinati si
    saltano e i buchi diventano silenzio, così la voce resta in sincrono con il video."""
    import av
    import numpy as np

    chunks, total = [], 0

    def add(frames) -> None:
        nonlocal total
        for out in frames:
            arr = out.to_ndarray().reshape(-1)
            chunks.append(arr)
            total += arr.size

    with open_media(path) as c:
        st = c.streams.audio[track]
        origin = time_origin(c)
        resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
        fed = 0.0       # secondi di audio dati finora al convertitore, silenzio compreso
        fmt = None
        packets = c.demux(st)
        while limit is None or total < limit:
            try:
                packet = next(packets)
            except StopIteration:
                break
            except av.error.FFmpegError:    # file troncato: si tiene ciò che c'è
                break
            try:
                decoded = packet.decode()
            except av.error.FFmpegError:
                continue
            for fr in decoded:
                key = (fr.format.name, fr.layout.name, fr.sample_rate)
                if not fr.samples or not fr.sample_rate:
                    continue
                if fmt is not None and key != fmt:      # formato cambiato a metà registrazione
                    add(resampler.resample(None))
                    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
                fmt = key
                if fr.time is not None and fr.time - origin - fed > GAP:
                    add(resampler.resample(None))
                    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
                    hole = max(0, round((fr.time - origin) * SAMPLE_RATE) - total)
                    chunks.append(np.zeros(hole, np.int16))
                    total += hole
                    fed = fr.time - origin
                fed += fr.samples / fr.sample_rate
                fr.pts = None
                try:
                    add(resampler.resample(fr))
                except av.error.FFmpegError:    # intestazione rovinata: formato impossibile
                    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
                    fed = total / SAMPLE_RATE
        try:
            add(resampler.resample(None))
        except av.error.FFmpegError:
            pass
    x = np.concatenate(chunks) if chunks else np.zeros(0, np.int16)
    return (x[:limit] if limit else x).astype(np.float32) / 32768.0


def levels(x):
    """Livello (dBFS) di ogni secondo."""
    import numpy as np

    n = len(x) // SAMPLE_RATE
    if not n:
        rms = np.sqrt((x ** 2).mean()) if len(x) else 0.0
        return np.array([20 * np.log10(rms + 1e-9)])
    f = x[:n * SAMPLE_RATE].reshape(n, SAMPLE_RATE)
    return 20 * np.log10(np.sqrt((f ** 2).mean(axis=1)) + 1e-9)


def missing_share(base, other) -> tuple[float, float]:
    """Quanto dell'audio di `other` manca in `base`: (secondi, quota dei secondi confrontati).

    Si guardano i secondi in cui `other` ha un segnale non trascurabile rispetto a `base`: se `base`
    lo contiene, le due onde si somigliano (correlazione), anche con qualche millisecondo di ritardo."""
    import numpy as np

    n = min(len(base), len(other)) // SAMPLE_RATE
    if not n:
        return 0.0, 0.0
    lb, lo = levels(base[:n * SAMPLE_RATE]), levels(other[:n * SAMPLE_RATE])
    floor = max(-60.0, float(np.percentile(lo, 95)) - 25)
    idx = np.where((lo > floor) & (lo > lb - 6))[0]
    if not len(idx):
        return 0.0, 0.0
    pick = idx if len(idx) <= 600 else idx[np.linspace(0, len(idx) - 1, 600).astype(int)]
    size = 2 * SAMPLE_RATE
    absent = 0
    for i in pick:
        a = base[i * SAMPLE_RATE:(i + 1) * SAMPLE_RATE]
        b = other[i * SAMPLE_RATE:(i + 1) * SAMPLE_RATE]
        cc = np.fft.irfft(np.fft.rfft(a, size) * np.conj(np.fft.rfft(b, size)), size)
        peak = max(np.abs(cc[:XCORR_LAG]).max(), np.abs(cc[-XCORR_LAG:]).max())
        absent += peak / max(float(np.linalg.norm(a) * np.linalg.norm(b)), 1e-9) < 0.3
    share = absent / len(pick)
    return share * len(idx), share


def _lacks(base, other) -> bool:
    secs, share = missing_share(base, other)
    return secs >= 5 and share >= 0.05


@lru_cache(maxsize=1)
def _speech_audio(path: str, _mtime: float, limit: int | None):
    import numpy as np

    with open_media(Path(path)) as c:
        n = len(c.streams.audio)
    if not n:
        raise RegistrazioneError(
            "La registrazione non ha audio: Vox non può ricavarne un report. In OBS controlla che nel "
            "Mixer audio ci siano «Audio del desktop» e «Mic/Aux» e che le tracce siano spuntate.")
    tracks, db, live = [], [], []
    for k in range(n):
        x = _decode_track(Path(path), k, limit)
        lev = levels(x)
        db.append(float(np.percentile(lev, 95)))
        # chi registra può parlare per pochi secondi in un'ora: conta il quinto secondo più forte
        alive = float(np.sort(lev)[-min(5, len(lev))]) > SILENT
        # dalla terza in poi si tengono solo le tracce con qualcosa in più (OBS ne registra fino a 6,
        # spesso uguali: a 3 ore l'una riempirebbero la memoria)
        if k >= 2 and alive and not all(_lacks(t, x) for t in tracks[:2] if len(t)):
            alive = False
        if alive:
            live.append(k)
        else:
            x = x[:0]
        tracks.append(x)
    info = {"tracce": n, "livelli_db": [round(d, 1) for d in db], "sommate": False, "guadagno_db": 0.0}
    if not live:
        raise RegistrazioneError(
            "L'audio della registrazione è muto. In OBS controlla «Audio del desktop» e «Mic/Aux» nel "
            "Mixer audio (le barre devono muoversi mentre si parla).")

    # la traccia che contiene già tutte le altre (con la guida di Vox è la 1); altrimenti la somma
    base = next((b for b in live if not any(_lacks(tracks[b], tracks[k]) for k in live if k != b)), None)
    other = {}
    if base is not None:
        samples = tracks[base]
        info["traccia"] = base + 1
        other = {k: tracks[k] for k in live if k != base}
    else:
        top = max(db[k] for k in live)
        size = max(len(tracks[k]) for k in live)
        samples = np.zeros(size, np.float32)
        for k in live:          # tracce portate allo stesso livello: un microfono basso non si perde
            g = 10 ** (min(top - max(db[k], -60.0), 24.0) / 20)
            part = tracks[k] * np.float32(g)
            samples[:len(part)] += part
            other[k] = part
        info["sommate"] = True
    # traccia candidata a «solo microfono»: la 2, come da guida (o la 1 se il mix completo è la 2)
    mic_k = next((k for k in ([1] + [k for k in live if k != 1]) if k in other), None)
    mic = other.get(mic_k)

    level = float(np.percentile(levels(samples), 95))
    peak = float(np.percentile(np.abs(samples), 99.99)) if len(samples) else 0.0
    gain = min(TARGET_LEVEL - level, MAX_GAIN) if level < LOW_LEVEL else 0.0
    if peak * 10 ** (gain / 20) > 1.5:      # pochi picchi si tagliano, la voce no
        gain = 20 * np.log10(1.5 / peak)
    if gain > 0:
        g = np.float32(10 ** (gain / 20))
        samples = np.clip(samples * g, -1, 1)
        mic = np.clip(mic * g, -1, 1) if mic is not None else None
    elif len(samples) and np.abs(samples).max() > 1:
        s = np.float32(1 / np.abs(samples).max())
        samples, mic = samples * s, (mic * s if mic is not None else None)
    if mic is not None and len(mic) < len(samples):
        mic = np.pad(mic, (0, len(samples) - len(mic)))
    info.update(livello_db=round(level, 1), guadagno_db=round(max(float(gain), 0.0), 1),
                microfono=None if mic is None else mic_k + 1)
    return samples, mic, info


def speech_audio(path: Path, max_seconds: float | None = None):
    """Tutto il parlato della registrazione: (campioni mono a 16 kHz, traccia del microfono o None,
    informazioni). Trascrizione e voci usano la stessa funzione, così i tempi coincidono."""
    p = Path(path)
    limit = int(max_seconds * SAMPLE_RATE) if max_seconds else None
    return _speech_audio(str(p.resolve()), p.stat().st_mtime, limit)


# ---------------------------------------------------------------- video

@lru_cache(maxsize=4)
def key_interval(path: str) -> float:
    """Distanza media (s) tra i fotogrammi chiave nei primi due minuti."""
    import av

    keys, last = 0, 0.0
    with open_media(Path(path)) as c:
        st = video_stream(c)
        if st is None:
            return 0.0
        first = None
        try:
            for packet in c.demux(st):
                if packet.pts is None:
                    continue
                t = float(packet.pts * packet.time_base)
                first = t if first is None else first
                last = max(last, t - first)
                keys += bool(packet.is_keyframe)
                if last > 120:
                    break
        except av.error.FFmpegError:
            pass
    return last / max(keys, 1)


def key_frames(path: Path):
    """Fotogrammi da esaminare: (tempo, fotogramma). Di norma i fotogrammi chiave (veloce); se sono
    troppo radi, uno ogni `SPARSE_STEP` secondi. I pacchetti rovinati si saltano."""
    import av

    sparse = key_interval(str(path)) > SPARSE_KEYS
    with open_media(path) as c:
        st = video_stream(c)
        if st is None:
            return
        origin = time_origin(c)
        if sparse:
            st.thread_type = "AUTO"
        else:
            st.codec_context.skip_frame = "NONKEY"
        due = -1.0
        packets = c.demux(st)
        while True:
            try:
                packet = next(packets)
            except (StopIteration, av.error.FFmpegError):
                return
            try:
                decoded = packet.decode()
            except av.error.FFmpegError:
                continue
            for fr in decoded:
                if fr.time is None:
                    continue
                t = fr.time - origin
                if sparse:
                    if t < due:
                        continue
                    due = t + SPARSE_STEP
                yield t, fr


def probe(path: Path) -> dict:
    """Caratteristiche del file e avvisi (checkpoint `ingresso.json`)."""
    warn = []
    with open_media(path) as c:
        st = video_stream(c)
        out = {"durata": round((c.duration or 0) / 1e6, 1), "tracce_audio": len(c.streams.audio),
               "video": None}
        if not c.streams.audio:
            raise RegistrazioneError(
                "La registrazione non ha audio: Vox non può ricavarne un report. In OBS controlla che "
                "nel Mixer audio ci siano «Audio del desktop» e «Mic/Aux» e che le tracce siano spuntate.")
        if st is not None:
            cc = st.codec_context
            out["video"] = {"larghezza": cc.width, "altezza": cc.height}
    if out["video"]:
        out["video"]["fotogrammi_chiave_s"] = round(key_interval(str(path)), 1)
        if out["video"]["altezza"] < 700:
            warn.append(f"video a bassa risoluzione ({out['video']['larghezza']}×{out['video']['altezza']}): "
                        "nomi e disegni condivisi si leggono peggio")
    else:
        warn.append(NO_VIDEO)
    out["avvisi"] = warn
    return out


def audio_warnings(info: dict) -> list[str]:
    """Avvisi dalle informazioni di `speech_audio`."""
    warn = []
    if info.get("guadagno_db", 0) >= 10:
        warn.append(f"audio molto basso (alzato di {info['guadagno_db']:.0f} dB): qualche parola può mancare")
    return warn
