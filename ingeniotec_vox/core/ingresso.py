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
JUMP = 5.0              # s: un salto più lungo nei tempi si accetta solo se dura almeno …
JUMP_CONFIRM = 10.0     # … questi secondi di audio (un blocco del file con il tempo rovinato è più corto)
KEY_STEP = 1.0          # s: con più fotogrammi chiave al secondo (MJPEG, montaggi) ne basta uno
GROWING_WAIT = 1.5      # s: se in questo tempo il file cresce, la registrazione non è finita
XCORR_LAG = 800         # campioni (50 ms): ritardo massimo tra le tracce nel confronto
LOW_LEVEL = -32.0       # dBFS (95° percentile al secondo): sotto, l'audio è basso e si alza …
TARGET_LEVEL = -20.0    # … fino a questo livello
MAX_GAIN = 45.0         # dB
ECHO = -6.0             # dB: una traccia ne contiene un'altra solo se ci sta dentro almeno a questo volume
NOISY = 18.0            # dB tra voce e rumore di fondo: sotto, la trascrizione perde parole
SILENT = -75.0          # dBFS: traccia muta

NO_VIDEO = "la registrazione contiene solo l'audio: niente schermate e nomi ricavati solo da ciò che si dice"

MIXER = ("Per le prossime registrazioni guarda in OBS il Mixer audio: ci devono essere «Audio del desktop» e "
         "«Microfono/disp. ausiliario», e le barre devono muoversi mentre si parla.")
NO_AUDIO = ("Il file scelto non ha audio, o non è una registrazione: Vox non può ricavarne un report. " + MIXER)
NO_SPEECH = ("In questa registrazione non si sente parlare nessuno: Vox non può ricavarne un report. Riascoltala: "
             "se le voci ci sono ma sono debolissime, il microfono o l'audio del desktop non erano quelli giusti. "
             + MIXER)


class RegistrazioneError(RuntimeError):
    """Registrazione che non si può elaborare: il messaggio è per l'utente."""


def open_media(path: Path):
    """`av.open` con un messaggio comprensibile se il file è rovinato."""
    import av

    try:
        return av.open(str(path))
    except PermissionError as exc:
        raise RegistrazioneError(
            f"Il file «{Path(path).name}» è in uso da un altro programma, oppure non hai il permesso di "
            "leggerlo. Chiudi il programma che lo sta usando (OBS, un lettore video, la copia in corso) "
            "e riprova.") from exc
    except (av.error.FFmpegError, OSError) as exc:
        raise RegistrazioneError(
            f"Il file «{Path(path).name}» non si apre: è rovinato, incompleto o non è una registrazione. "
            "Succede se il PC si è spento mentre registrava o se la copia non era finita: ricopialo "
            "dall'originale e riprova. Per le prossime registrazioni in OBS scegli il formato mkv "
            f"o MP4 ibrido, che resta leggibile anche se si interrompe. ({exc})") from exc


def video_stream(container):
    """La traccia video, esclusa la copertina che alcuni file audio portano con sé (None se non c'è)."""
    from av.stream import Disposition

    for st in container.streams.video:
        # senza decodificatore (`codec_context` assente) il video non si può leggere: resta l'audio
        if st.disposition & Disposition.attached_pic or st.codec_context is None:
            continue
        return st
    return None


def picture(frame):
    """Fotogramma → immagine PIL, raddrizzata se il file dice che è ruotata (telefono in verticale)."""
    im = frame.to_image()
    turn = getattr(frame, "rotation", 0) or 0
    return im.rotate(turn, expand=True) if turn else im


def has_video(path: Path) -> bool:
    with open_media(path) as c:
        return video_stream(c) is not None


def time_origin(container) -> float:
    """Tempo da togliere a tutti i fotogrammi se l'orologio del file non parte da zero."""
    t = (container.start_time or 0) / 1e6
    return t if abs(t) > FAR_START else 0.0


# ---------------------------------------------------------------- audio

def _decode_track(path: Path, track: int, limit: int | None, left: bool = False):
    """Traccia audio → mono float32 a 16 kHz, allineata ai tempi del file: i pacchetti rovinati si
    saltano e i buchi diventano silenzio, così la voce resta in sincrono con il video.
    `left`: solo il canale sinistro (stereo in controfase, che in mono si annulla)."""
    import av
    import numpy as np

    chunks, total = [], 0

    def add(frames) -> None:
        nonlocal total
        for out in frames:
            arr = out.to_ndarray().reshape(-1)
            if left:
                arr = arr[::2].copy()
            chunks.append(arr)
            total += arr.size

    def new_resampler():
        return av.AudioResampler(format="s16", layout="stereo" if left else "mono", rate=SAMPLE_RATE)

    with open_media(path) as c:
        st = c.streams.audio[track]
        origin = time_origin(c)
        resampler = new_resampler()
        fed = 0.0       # secondi di audio dati finora al convertitore, silenzio compreso
        fmt = None
        waiting: list = []      # fotogrammi dopo un salto lungo, in attesa di conferma

        def feed(fr, t) -> None:
            nonlocal resampler, fed, fmt, total
            key = (fr.format.name, fr.layout.name, fr.sample_rate)
            if fmt is not None and key != fmt:      # formato cambiato a metà registrazione
                add(resampler.resample(None))
                resampler = new_resampler()
            fmt = key
            if t is not None and t - fed > GAP:
                add(resampler.resample(None))
                resampler = new_resampler()
                hole = max(0, round(t * SAMPLE_RATE) - total)
                chunks.append(np.zeros(hole, np.int16))
                total += hole
                fed = t
            fed += fr.samples / fr.sample_rate
            fr.pts = None
            try:
                add(resampler.resample(fr))
            except av.error.FFmpegError:    # intestazione rovinata: formato impossibile
                resampler = new_resampler()
                fed = total / SAMPLE_RATE

        def settle() -> None:
            """Salto lungo vero (tempi coerenti per `JUMP_CONFIRM` s) → silenzio; altrimenti è il
            tempo di un blocco rovinato e l'audio prosegue da dov'era."""
            nonlocal waiting
            held, waiting = waiting, []
            if not held:
                return
            lasted = sum(fr.samples / fr.sample_rate for _, fr in held[:-1])
            # dopo un blocco rovinato i tempi tornano indietro; se vanno solo avanti (anche con altre
            # pause: alcuni programmi non scrivono nulla mentre si tace) il salto è vero
            back = any(b[0] < a[0] - 1.0 for a, b in zip(held, held[1:]))
            real = not back and held[-1][0] - held[0][0] >= lasted - 1.0
            for t, fr in held:
                feed(fr, t if real or abs(t - fed) < JUMP else None)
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
                if not fr.samples or not fr.sample_rate:
                    continue
                t = fr.time - origin if fr.time is not None else None
                if waiting:
                    waiting.append((t if t is not None else waiting[-1][0], fr))
                    if sum(f.samples / f.sample_rate for _, f in waiting) >= JUMP_CONFIRM:
                        settle()
                elif t is not None and t - fed > JUMP and total:
                    waiting = [(t, fr)]
                else:
                    feed(fr, t)
        settle()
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


def voice_to_noise(x) -> float | None:
    """Quanto la voce sta sopra il rumore di fondo (dB): in ogni minuto, i momenti forti meno quelli
    deboli; vale il minuto mediano."""
    import numpy as np

    size = SAMPLE_RATE // 20        # quadri di 50 ms
    n = len(x) // size
    if n < 40:
        return None
    db = 20 * np.log10(np.sqrt((x[:n * size].reshape(n, size) ** 2).mean(axis=1)) + 1e-7)
    per = 60 * 20
    rows = [db[k:k + per] for k in range(0, n, per) if n < per or len(db[k:k + per]) >= per // 2]
    return round(float(np.median([np.percentile(r, 95) - np.percentile(r, 10) for r in rows])), 1)


def active_level(lev) -> float:
    """Livello (dBFS) di una traccia mentre c'è qualcuno che parla: 95° percentile dei soli secondi attivi.
    Contando anche i silenzi, la traccia di chi parla poco sembrerebbe bassissima."""
    import numpy as np

    top = float(np.sort(lev)[-min(5, len(lev))])
    on = lev[lev >= max(-60.0, top - 25)]
    return float(np.percentile(on if len(on) else lev, 95))


def missing_share(base, other) -> tuple[float, float]:
    """Quanto dell'audio di `other` manca in `base`: (secondi, quota dei secondi confrontati).

    Si guardano i secondi in cui `other` ha un segnale non trascurabile rispetto a `base`: se `base`
    lo contiene, le due onde si somigliano (correlazione), anche con qualche millisecondo di ritardo, **e**
    `other` ci sta dentro a volume pieno. Con le casse al posto delle cuffie il microfono riprende anche gli
    altri, ma più piano: è un'eco, non una copia."""
    import numpy as np

    n = min(len(base), len(other)) // SAMPLE_RATE
    if not n:
        return 0.0, 0.0
    lb, lo = levels(base[:n * SAMPLE_RATE]), levels(other[:n * SAMPLE_RATE])
    floor = max(-60.0, active_level(lo) - 25)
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
        power = max(float(b @ b), 1e-12)
        alike = peak / max(float(np.linalg.norm(a)) * power ** 0.5, 1e-9) >= 0.3
        absent += not (alike and 20 * np.log10(max(peak / power, 1e-9)) >= ECHO)
    share = absent / len(pick)
    return share * len(idx), share


def _lacks(base, other) -> bool:
    return missing_share(base, other)[0] >= 5


@lru_cache(maxsize=1)
def _speech_audio(path: str, _mtime: float, limit: int | None):
    import numpy as np

    with open_media(Path(path)) as c:
        n = len(c.streams.audio)
    if not n:
        raise RegistrazioneError(
            NO_AUDIO)
    tracks, db, live, read = [], [], [], False
    for k in range(n):
        x = _decode_track(Path(path), k, limit)
        read = read or len(x) > 0
        lev = levels(x)
        db.append(active_level(lev))
        # chi registra può parlare per pochi secondi in un'ora: conta il quinto secondo più forte
        alive = float(np.sort(lev)[-min(5, len(lev))]) > SILENT
        # dalla terza in poi si scartano le copie (OBS ne registra fino a 6, spesso uguali: a 3 ore l'una
        # riempirebbero la memoria)
        # una traccia contenuta nella 1 ma diversa può essere il solo microfono: quella si tiene
        if k >= 2 and alive and any(not _lacks(t, x) and not _lacks(x, t) for t in tracks if len(t)):
            alive = False
        if alive:
            live.append(k)
        else:
            x = x[:0]
        tracks.append(x)
    info = {"tracce": n, "livelli_db": [round(d, 1) for d in db], "sommate": False, "guadagno_db": 0.0}
    if not live and not limit:      # stereo in controfase: in mono si annulla, un canale solo si sente
        for k in range(n):
            x = _decode_track(Path(path), k, limit, left=True)
            if len(x) and active_level(levels(x)) > SILENT:
                tracks[k], db[k] = x, active_level(levels(x))
                live.append(k)
                break
    if not live:
        if not read:
            raise RegistrazioneError(
                "L'audio di questa registrazione è in un formato che Vox non sa leggere. Aprila con VLC "
                "(menu Media → Converti) e salvala in MP4, poi riprova.")
        raise RegistrazioneError("L'audio della registrazione è muto: Vox non può ricavarne un report. " + MIXER)

    # la traccia che contiene già tutte le altre (con la guida di Vox è la 1); altrimenti la somma
    base = next((b for b in live if not any(_lacks(tracks[b], tracks[k]) for k in live if k != b)), None)
    other, flat = {}, None
    if base is not None:
        samples = tracks[base]
        info["traccia"] = base + 1
        other = {k: tracks[k] for k in live if k != base}
    else:
        top = max(db[k] for k in live)
        size = max(len(tracks[k]) for k in live)
        samples, flat = np.zeros(size, np.float32), np.zeros(size, np.float32)
        for k in live:          # tracce portate allo stesso livello: un microfono basso non si perde
            g = 10 ** (min(top - max(db[k], -60.0), 24.0) / 20)
            part = tracks[k] * np.float32(g)
            samples[:len(part)] += part
            flat[:len(part)] += tracks[k]
            other[k] = part
        info["sommate"] = True
    # traccia candidata a «solo microfono»: la 2, come da guida (o la 1 se il mix completo è la 2)
    mic_k = next((k for k in ([1] + [k for k in live if k != 1]) if k in other), None)
    mic = other.get(mic_k)
    # per riconoscere chi registra valgono i volumi originali, non quelli alzati per la trascrizione; con
    # tracce separate, o più di due, quale sia il microfono lo decide `diarize` (impronta, riquadri)
    order = [mic_k, *(k for k in other if k != mic_k)] if mic is not None else []
    raw = (flat if flat is not None else samples, {k: tracks[k] for k in order})
    info["microfoni"] = [k + 1 for k in order]

    level = active_level(levels(samples))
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
    info["voce_rumore_db"] = voice_to_noise(samples)
    info.update(livello_db=round(level, 1), guadagno_db=round(max(float(gain), 0.0), 1),
                microfono=None if mic is None else mic_k + 1)
    return samples, mic, info, raw


def speech_audio(path: Path, max_seconds: float | None = None):
    """Tutto il parlato della registrazione: (campioni mono a 16 kHz, traccia del microfono o None,
    informazioni). Trascrizione e voci usano la stessa funzione, così i tempi coincidono."""
    p = Path(path)
    limit = int(max_seconds * SAMPLE_RATE) if max_seconds else None
    return _speech_audio(str(p.resolve()), p.stat().st_mtime, limit)[:3]


def mic_pair(path: Path, track: int | None = None):
    """(tutto l'audio, traccia candidata a «solo microfono») ai volumi originali, o None se non c'è.
    `track`: numero della traccia (da 1) tra `info["microfoni"]`; senza, la più probabile."""
    import numpy as np

    p = Path(path)
    mix, tracks = _speech_audio(str(p.resolve()), p.stat().st_mtime, None)[3]
    if not tracks:
        return None
    mic = tracks[track - 1] if track else next(iter(tracks.values()))
    return mix, np.pad(mic, (0, max(0, len(mix) - len(mic))))[:len(mix)]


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


@lru_cache(maxsize=4)
def keys_decode(path: str) -> bool:
    """I pacchetti chiave si decodificano da soli? Con «open GOP» o «intra refresh» quasi mai: servono tutti,
    altrimenti il report uscirebbe senza schermate e senza nomi."""
    import av

    sent = got = 0
    with open_media(Path(path)) as c:
        st = video_stream(c)
        if st is None:
            return True
        st.codec_context.skip_frame = "NONKEY"
        try:
            for packet in c.demux(st):
                if packet.size and not packet.is_keyframe:
                    continue
                sent += bool(packet.size)
                try:
                    got += len(packet.decode())
                except av.error.FFmpegError:
                    pass
                if sent >= 12:
                    got += len(st.codec_context.decode(None))
                    break
        except av.error.FFmpegError:
            pass
    return sent < 4 or got >= sent / 2


def key_frames(path: Path):
    """Fotogrammi da esaminare: (tempo, fotogramma). Di norma i fotogrammi chiave (veloce); se sono
    troppo radi, uno ogni `SPARSE_STEP` secondi. I pacchetti rovinati si saltano."""
    import av

    sparse = key_interval(str(path)) > SPARSE_KEYS or not keys_decode(str(path))
    with open_media(path) as c:
        st = video_stream(c)
        if st is None:
            return
        origin = time_origin(c)
        if sparse:
            st.thread_type = "AUTO"
        else:
            st.codec_context.skip_frame = "NONKEY"
        due = float("-inf")
        packets = c.demux(st)
        while True:
            try:
                packet = next(packets)
            except (StopIteration, av.error.FFmpegError):
                return
            # solo i pacchetti chiave: VP9 ignora `skip_frame` e decodificherebbe tutto (ore per un'ora)
            if not sparse and packet.size and not packet.is_keyframe:
                continue
            if not sparse and packet.size and packet.pts is not None:
                at = float(packet.pts * packet.time_base)
                if at < due:
                    continue
                due = at + KEY_STEP - 0.05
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
    import time

    warn = []
    size = Path(path).stat().st_size
    if time.time() - Path(path).stat().st_mtime < 120:      # appena scritto: è ancora in corso?
        time.sleep(GROWING_WAIT)
        if Path(path).stat().st_size != size:
            raise RegistrazioneError(
                "La registrazione è ancora in corso, o la copia del file non è finita: ferma la "
                "registrazione (o aspetta la fine della copia) e riprova.")
    with open_media(path) as c:
        st = video_stream(c)
        out = {"durata": round((c.duration or 0) / 1e6, 1), "dimensione": size,
               "tracce_audio": len(c.streams.audio), "video": None}
        if st is None and any(s.codec_context is None for s in c.streams.video):
            warn.append("il video è in un formato che Vox non sa leggere: usato solo l'audio")
        if not c.duration and Path(path).suffix.lower() != ".webm":
            warn.append("il file non è stato chiuso bene: la fine della registrazione può mancare")
        if not c.streams.audio:
            raise RegistrazioneError(
                NO_AUDIO)
        if st is not None:
            cc = st.codec_context
            out["video"] = {"larghezza": cc.width, "altezza": cc.height}
    if out["video"]:
        out["video"]["fotogrammi_chiave_s"] = round(key_interval(str(path)), 1)
        if min(out["video"]["altezza"], out["video"]["larghezza"]) < 700:
            warn.append(f"video a bassa risoluzione ({out['video']['larghezza']}×{out['video']['altezza']}): "
                        "i disegni condivisi si leggono peggio e un nome può avere una lettera sbagliata")
    else:
        warn.append(NO_VIDEO)
    out["avvisi"] = warn
    return out


def audio_warnings(info: dict) -> list[str]:
    """Avvisi dalle informazioni di `speech_audio`."""
    warn = []
    if info.get("voce_rumore_db") is not None and info["voce_rumore_db"] < NOISY:
        warn.append("rumore di fondo forte: qualche parola può essere sbagliata")
    if info.get("guadagno_db", 0) >= 10:
        warn.append(f"audio molto basso (alzato di {info['guadagno_db']:.0f} dB): qualche parola può mancare")
    return warn
