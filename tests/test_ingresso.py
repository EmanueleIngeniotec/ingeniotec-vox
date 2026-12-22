"""Registrazioni fuori standard: tracce, volume, solo audio, file rotti, bassa risoluzione (0.1.5).

    .venv\\Scripts\\python tests\\test_ingresso.py

File sintetici creati con PyAV in una cartella temporanea: nessuna registrazione vera.
"""

import sys
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingeniotec_vox.core import diarize, frames, ingresso  # noqa: E402

SR = ingresso.SAMPLE_RATE
SECS = 40
TMP = Path(tempfile.mkdtemp(prefix="vox_ingresso_"))


def voice(seed: int, on, level: float = 0.15):
    """Rumore «parlato»: attivo solo negli intervalli `on` (s)."""
    x = np.random.default_rng(seed).standard_normal(SECS * SR).astype(np.float32) * level
    m = np.zeros(SECS * SR, np.float32)
    for a, b in on:
        m[a * SR:b * SR] = 1
    return x * m


REMOTE = voice(1, [(0, 10), (20, 30)])      # gli altri in call
LOCAL = voice(2, [(10, 20), (32, 38)], 0.1)  # chi registra


def media(name: str, tracks: list, video=None, fps: int = 5, gop: int = 5, start: float = 0.0) -> Path:
    import av
    p = TMP / name
    with av.open(str(p), "w") as c:
        vs = None
        if video is not None:
            vs = c.add_stream("mpeg4", rate=fps)
            vs.width, vs.height = video[0].size
            vs.pix_fmt, vs.bit_rate = "yuv420p", 8_000_000
            vs.gop_size = gop
        streams = []
        for _ in tracks:
            s = c.add_stream("pcm_s16le" if p.suffix in (".mkv", ".wav") else "aac", rate=SR)
            s.layout = "mono"
            streams.append(s)
        if vs is not None:
            for i in range(SECS * fps):
                fr = av.VideoFrame.from_image(video[i * len(video) // (SECS * fps)])
                fr.pts, fr.time_base = i, Fraction(1, fps)
                c.mux(vs.encode(fr))
            c.mux(vs.encode())
        for s, x in zip(streams, tracks):
            pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
            for i in range(0, len(pcm) - 1023, 1024):
                fr = av.AudioFrame.from_ndarray(pcm[None, i:i + 1024], format="s16", layout="mono")
                fr.sample_rate, fr.pts, fr.time_base = SR, i + int(start * SR), Fraction(1, SR)
                c.mux(s.encode(fr))
            c.mux(s.encode())
    return p


def active(x, a: float, b: float) -> float:
    return float(np.sqrt((x[int(a * SR):int(b * SR)] ** 2).mean()))


def test_traccia_completa_come_da_guida() -> None:
    s, mic, info = ingresso.speech_audio(media("guida.mkv", [REMOTE + LOCAL, LOCAL]))
    assert info["traccia"] == 1 and not info["sommate"] and info["microfono"] == 2, info
    assert np.allclose(s[:len(REMOTE)], (REMOTE + LOCAL)[:len(s)], atol=2e-4), "campioni invariati"
    assert active(mic, 11, 19) > 0.05 > active(mic, 21, 29)


def test_microfono_solo_sulla_traccia_2() -> None:
    s, mic, info = ingresso.speech_audio(media("separate.mkv", [REMOTE, LOCAL]))
    assert info["sommate"] and info["microfono"] == 2, info
    assert active(s, 1, 9) > 0.05 and active(s, 11, 19) > 0.05, "chi registra è nella trascrizione"
    assert active(mic, 11, 19) > 0.05 > active(mic, 21, 29)


def test_tracce_scambiate_e_mute() -> None:
    _, _, info = ingresso.speech_audio(media("scambiate.mkv", [LOCAL, REMOTE + LOCAL]))
    assert info["traccia"] == 2 and info["microfono"] == 1, info
    s, _, info = ingresso.speech_audio(media("prima_muta.mkv", [np.zeros_like(LOCAL), REMOTE + LOCAL]))
    assert info["traccia"] == 2 and active(s, 1, 9) > 0.05, info


def test_casse_invece_delle_cuffie() -> None:
    """Il microfono sente anche gli altri dalle casse, più piano: non è una copia della traccia 1."""
    for db in (-10, -20, -30, -40):
        echo = np.roll(REMOTE, int(0.02 * SR)) * 10 ** (db / 20)
        s, mic, info = ingresso.speech_audio(media(f"casse{-db}.mkv", [REMOTE, LOCAL + echo]))
        assert info["sommate"] and info["microfono"] == 2, (db, info)
        assert active(s, 1, 9) > 0.05 and active(s, 11, 19) > 0.05, db
        # con la traccia 1 completa, come da guida, non cambia nulla
        _, _, info = ingresso.speech_audio(media(f"casse_guida{-db}.mkv", [REMOTE + LOCAL + echo, LOCAL + echo]))
        assert info["traccia"] == 1 and not info["sommate"], (db, info)


def test_sei_tracce_uguali() -> None:
    mix = REMOTE + LOCAL
    _, _, info = ingresso.speech_audio(media("sei.mkv", [mix] * 6))
    assert info["traccia"] == 1 and not info["sommate"] and info["tracce"] == 6, info


def test_microfono_sulla_terza_traccia() -> None:
    _, _, info = ingresso.speech_audio(media("tre.mkv", [REMOTE + LOCAL, REMOTE, LOCAL, REMOTE + LOCAL]))
    assert info["traccia"] == 1 and info["microfoni"] == [2, 3], ("la copia si scarta, il microfono no", info)
    mix, mic = ingresso.mic_pair(TMP / "tre.mkv", 3)
    assert active(mic, 11, 19) > 0.05 > active(mic, 21, 29) and len(mix) == len(mic)


def test_chi_registra_parla_pochissimo() -> None:
    little = voice(3, [(12, 18)], 0.1)
    _, mic, info = ingresso.speech_audio(media("poco.mkv", [REMOTE + little, little]))
    assert info["microfono"] == 2 and mic is not None, info


def test_audio_basso_si_alza() -> None:
    p = media("basso.mkv", [(REMOTE + LOCAL) * 0.01])
    s, _, info = ingresso.speech_audio(p)
    assert info["guadagno_db"] > 15 and active(s, 1, 9) > 0.04, info
    assert np.abs(s).max() <= 1 and ingresso.audio_warnings(info)


def test_rumore_di_fondo() -> None:
    hiss = np.random.default_rng(9).standard_normal(SECS * SR).astype(np.float32)
    t = np.arange(SECS * SR) / SR
    speech = (REMOTE + LOCAL) * (np.sin(2 * np.pi * 1.5 * t) > -0.4)       # sillabe e pause
    _, _, clean = ingresso.speech_audio(media("pulito.mkv", [speech + hiss * 0.001]))
    _, _, noisy = ingresso.speech_audio(media("fruscio.mkv", [speech + hiss * 0.04]))
    assert not ingresso.audio_warnings(clean) and "rumore" in ingresso.audio_warnings(noisy)[0], (clean, noisy)


def test_buco_nell_audio_resta_in_sincrono() -> None:
    s, _, _ = ingresso.speech_audio(media("ritardo.mkv", [REMOTE], video=[Image.new("RGB", (320, 180))],
                                          start=5.0))
    assert active(s, 0, 4.5) < 1e-3 and active(s, 5.5, 14) > 0.05, "l'audio parte 5 s dopo il video"


def test_messaggi_per_file_inutilizzabili() -> None:
    bad = TMP / "rotto.mp4"
    bad.write_bytes(b"\0" * 5000)
    silent = media("muto.mkv", [np.zeros(SECS * SR, np.float32)])
    no_audio = media("senza_audio.mp4", [], video=[Image.new("RGB", (320, 180))])
    for p, fn, words in ((bad, ingresso.probe, "rovinato"), (no_audio, ingresso.probe, "non ha audio"),
                         (silent, ingresso.speech_audio, "muto")):
        try:
            fn(p)
            raise AssertionError(f"{p.name}: nessun errore")
        except ingresso.RegistrazioneError as exc:
            assert words in str(exc), exc


def test_file_troncato() -> None:
    p = media("intero.mkv", [REMOTE + LOCAL], video=[Image.new("RGB", (320, 180), "navy")])
    cut = TMP / "troncato.mkv"
    cut.write_bytes(p.read_bytes()[:int(p.stat().st_size * 0.6)])
    s, _, _ = ingresso.speech_audio(cut)
    assert len(s) / SR > SECS * 0.4
    assert frames.candidates(cut, TMP / "fc") and diarize.scan_highlights(cut)


def test_pacchetti_audio_rovinati() -> None:
    """Byte sporchi in mezzo al file (disco pieno, copia interrotta): si salta il pezzo, non ci si ferma."""
    p = media("sano.m4a", [REMOTE + LOCAL])
    for seed in range(4):
        raw = bytearray(p.read_bytes())
        rng = np.random.default_rng(seed)
        for at in rng.integers(len(raw) // 10, len(raw) * 8 // 10, 40):
            raw[at:at + 200] = rng.integers(0, 256, 200, dtype=np.uint8).tobytes()
        bad = TMP / f"sporco{seed}.m4a"
        bad.write_bytes(raw[:len(p.read_bytes())])
        s, _, _ = ingresso.speech_audio(bad)
        assert SECS * 0.7 < len(s) / SR < SECS * 1.2, len(s) / SR


def flat(name: str, codec: str, n: int = 60, fps: int = 30, gop: int = 600, rotation: int = 0) -> Path:
    """Video senza audio con il codec indicato."""
    import av
    p = TMP / name
    with av.open(str(p), "w") as c:
        s = c.add_stream(codec, rate=fps)
        s.width, s.height, s.pix_fmt = 320, 180, "yuvj420p" if codec == "mjpeg" else "yuv420p"
        s.gop_size = gop
        for i in range(n):
            fr = av.VideoFrame.from_image(Image.new("RGB", (320, 180), "navy" if i < n / 2 else "white"))
            fr.pts, fr.time_base = i, Fraction(1, fps)
            c.mux(s.encode(fr))
        c.mux(s.encode())
    return p


def test_solo_fotogrammi_chiave_con_ogni_codec() -> None:
    """VP9 ignora «solo chiave» del decodificatore: un'ora di WebM ne richiedeva otto."""
    assert len(list(ingresso.key_frames(flat("vp9.webm", "libvpx-vp9")))) <= 2
    assert len(list(ingresso.key_frames(flat("mjpeg.avi", "mjpeg", n=120)))) <= 5, "tutti chiave: uno al secondo"


def test_copertina_di_un_file_audio() -> None:
    import av
    from io import BytesIO
    src = media("canzone.mkv", [REMOTE + LOCAL])
    p = TMP / "copertina.mp3"
    jpg = BytesIO()
    Image.new("RGB", (300, 300), "red").save(jpg, "JPEG")
    with av.open(str(src)) as i, av.open(str(p), "w") as o:
        a = o.add_stream("libmp3lame", rate=SR)
        v = o.add_stream("mjpeg", rate=1)
        v.width, v.height, v.pix_fmt = 300, 300, "yuvj420p"
        v.disposition = av.stream.Disposition.attached_pic
        pk = av.Packet(jpg.getvalue())
        pk.stream, pk.pts, pk.dts, pk.time_base = v, 0, 0, Fraction(1, 1)
        o.mux(pk)
        for fr in i.decode(audio=0):
            fr.pts = None
            o.mux(a.encode(fr))
        o.mux(a.encode())
    with av.open(str(p)) as c:
        assert c.streams.video, "il file di prova deve avere la copertina"
    r = ingresso.probe(p)
    assert r["video"] is None and r["avvisi"] == [ingresso.NO_VIDEO], r


class Turned:
    """Fotogramma che si dichiara ruotato, come da un telefono tenuto in verticale."""

    def __init__(self, rotation):
        self.rotation = rotation

    def to_image(self):
        return Image.new("RGB", (320, 180))


def test_video_ruotato() -> None:
    assert ingresso.picture(Turned(-90)).size == (180, 320) and ingresso.picture(Turned(0)).size == (320, 180)


def test_un_blocco_con_il_tempo_rovinato() -> None:
    """Un bit sbagliato nel tempo di un blocco mkv: niente minuti di silenzio, il resto non si sposta."""
    raw = bytearray(media("tempi.mkv", [REMOTE + LOCAL]).read_bytes())
    clusters = [k for k in range(len(raw) - 16) if raw[k:k + 4] == b"\x1f\x43\xb6\x75"]
    at = raw.index(b"\xe7", clusters[len(clusters) // 2] + 4)      # Timecode: E7, lunghezza (vint), valore
    size = raw[at + 1] & 0x7f
    value = int.from_bytes(raw[at + 2:at + 2 + size], "big")
    if size < 3:                                                # 2 byte: al massimo 65 s
        raw[at + 2:at + 2 + size] = (value | 0xF000).to_bytes(size, "big")
    else:
        raw[at + 2:at + 2 + size] = (value + 1_200_000).to_bytes(size, "big")
    p = TMP / "salto.mkv"
    p.write_bytes(raw)
    s, _, _ = ingresso.speech_audio(p)
    assert abs(len(s) / SR - SECS) < 1, len(s) / SR
    assert active(s, 21, 29) > 0.05 and active(s, 33, 37) > 0.03


def test_pausa_vera_di_un_minuto() -> None:
    import av
    src = media("pausa0.mkv", [REMOTE + LOCAL])
    p = TMP / "pausa.mkv"
    with av.open(str(src)) as i, av.open(str(p), "w") as o:
        s = o.add_stream_from_template(i.streams.audio[0])
        for pk in i.demux(i.streams.audio[0]):
            if pk.dts is None:
                continue
            if float(pk.pts * pk.time_base) >= 20:
                pk.pts = pk.dts = pk.pts + int(60 / pk.time_base)
            pk.stream = s
            o.mux(pk)
    s, _, _ = ingresso.speech_audio(p)
    assert abs(len(s) / SR - SECS - 60) < 1 and active(s, 25, 75) < 1e-3 < active(s, 81, 89), len(s) / SR


def test_registratore_che_non_scrive_i_silenzi() -> None:
    """Pause senza pacchetti, una dopo l'altra: i tempi vanno solo avanti, i silenzi sono veri."""
    import av
    src = media("pause0.mkv", [REMOTE + LOCAL])
    p = TMP / "pause.mkv"
    with av.open(str(src)) as i, av.open(str(p), "w") as o:
        s = o.add_stream_from_template(i.streams.audio[0])
        for pk in i.demux(i.streams.audio[0]):
            if pk.dts is None:
                continue
            t = float(pk.pts * pk.time_base)
            pk.pts = pk.dts = pk.pts + int((0 if t < 10 else 20 + 6 * (int(t) // 5 - 2)) / pk.time_base)
            pk.stream = s
            o.mux(pk)
    s, _, _ = ingresso.speech_audio(p)
    assert abs(len(s) / SR - (SECS + 20 + 6 * 5)) < 1, len(s) / SR


def test_fotogrammi_chiave_che_non_bastano() -> None:
    """H.264 «open GOP»: decodificando solo le chiavi uscivano 3 fotogrammi su 60."""
    import av
    p = TMP / "opengop.mkv"
    with av.open(str(p), "w") as c:
        s = c.add_stream("libx264", rate=10, options={"x264-params": "open-gop=1:keyint=20:min-keyint=20:scenecut=0:bframes=3"})
        s.width, s.height, s.pix_fmt = 320, 180, "yuv420p"
        for i in range(600):
            fr = av.VideoFrame.from_image(Image.new("RGB", (320, 180), ("navy", "white", "darkred")[i // 200]))
            fr.pts, fr.time_base = i, Fraction(1, 10)
            c.mux(s.encode(fr))
        c.mux(s.encode())
    assert len(list(ingresso.key_frames(p))) >= 60 / ingresso.SPARSE_STEP - 1
    assert len(frames.candidates(p, TMP / "og")) == 3


def test_registrazione_ancora_in_corso() -> None:
    import threading
    p = TMP / "in_corso.mkv"
    whole = media("tutta.mkv", [REMOTE + LOCAL]).read_bytes()
    p.write_bytes(whole[:len(whole) // 2])
    grow = threading.Timer(0.5, lambda: p.open("ab").write(whole[len(whole) // 2:]))
    grow.start()
    try:
        ingresso.probe(p)
        raise AssertionError("nessun errore")
    except ingresso.RegistrazioneError as exc:
        assert "ancora in corso" in str(exc)
    grow.join()
    assert ingresso.probe(p)["dimensione"] == p.stat().st_size


def test_stereo_in_controfase() -> None:
    import av
    p = TMP / "controfase.wav"
    x = (np.clip(REMOTE + LOCAL, -1, 1) * 32767).astype(np.int16)
    with av.open(str(p), "w") as c:
        s = c.add_stream("pcm_s16le", rate=SR)
        s.layout = "stereo"
        for i in range(0, len(x) - 1023, 1024):
            part = x[i:i + 1024]
            fr = av.AudioFrame.from_ndarray(np.stack([part, -part], 1).reshape(1, -1), format="s16", layout="stereo")
            fr.sample_rate, fr.pts, fr.time_base = SR, i, Fraction(1, SR)
            c.mux(s.encode(fr))
        c.mux(s.encode())
    s, _, _ = ingresso.speech_audio(p)
    assert active(s, 1, 9) > 0.05


def test_solo_audio() -> None:
    p = media("solo.m4a", [REMOTE + LOCAL])
    r = ingresso.probe(p)
    assert r["video"] is None and ingresso.NO_VIDEO in r["avvisi"]
    assert frames.candidates(p, TMP / "sa") == [] and diarize.scan_highlights(p) == []
    assert diarize.evidence(p, {"voci": [], "pezzi": []}, [], TMP / "ev") == {}


def teams(size, tile=(1300, 80, 1800, 361)):
    """Schermata 1080p con un riquadro evidenziato come in Teams, portata a `size`."""
    im = Image.new("RGB", (1920, 1080), (32, 31, 31))
    d = ImageDraw.Draw(im)
    d.rectangle([60, 60, 1200, 1000], fill=(235, 235, 235))
    d.rectangle(tile, fill=(70, 70, 70), outline=(127, 132, 245), width=4)
    return im.resize(size, Image.LANCZOS)


def test_riquadri_a_ogni_risoluzione() -> None:
    for size in ((640, 360), (960, 540), (1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)):
        boxes = diarize.find_boxes(teams(size))
        assert len(boxes) == 1, (size, boxes)
        k = size[1] / 1080
        assert all(abs(v - r * k) <= 8 * max(k, 1) for v, r in zip(boxes[0], (1300, 80, 1800, 361))), (size, boxes)


def test_finestra_piccola_secondo_tentativo() -> None:
    small = teams((1920, 1080), tile=(1500, 100, 1600, 156))      # riquadro alto 56 px
    p = media("piccola.mp4", [], video=[small])
    res = diarize.scan_highlights(p)
    assert res[0].get("zoom") and sum(bool(f["riquadri"]) for f in res) > len(res) / 2, res[:2]


def test_senza_riquadri_fotogrammi_interi() -> None:
    """Bordo non riconosciuto (video troppo compresso): alla voce vanno fotogrammi interi, li legge Claude."""
    from ingeniotec_vox import pipeline_call
    grey = teams((1280, 720)).convert("L").convert("RGB")       # nessun colore: bordo invisibile al programma
    p = media("grigio.mkv", [REMOTE], video=[grey])
    scan = diarize.scan_highlights(p)
    assert scan and not any(f["riquadri"] for f in scan)
    diar = {"voci": [{"id": "V1", "secondi": 40}], "segmenti": [{"voce": "V1"}],
            "pezzi": [[k * 4.0, k * 4.0 + 3, "V1", 0] for k in range(10)]}
    ev = diarize.evidence(p, diar, scan, TMP / "interi")
    s = ev["V1"]["campioni"]
    assert len(s) == diarize.WHOLE_SAMPLES and all(x["riquadro"] is None for x in s), ev
    with Image.open(TMP / "interi" / s[0]["file"]) as im:
        assert im.width == diarize.WHOLE_WIDTH and abs(im.width / im.height - 16 / 9) < 0.02
    assert (TMP / "interi" / ev["V1"]["foglio"]).is_file(), "foglio per «Correggi nomi»"
    text = pipeline_call.voice_list(diar, ev, [seg_()])
    assert "fotogrammi interi: #1 `voci_fogli/voce_V1_1.jpg`" in text and "foglio `" not in text, text


def seg_() -> dict:
    return {"start": 0, "end": 3, "text": "prova"}


def test_fotogrammi_chiave_radi() -> None:
    cols = [Image.new("RGB", (320, 180), c) for c in ("navy", "white")]
    p = media("radi.mkv", [REMOTE], video=cols, gop=600)
    assert ingresso.key_interval(str(p)) > ingresso.SPARSE_KEYS
    t = [t for t, _ in ingresso.key_frames(p)]
    assert len(t) == SECS / ingresso.SPARSE_STEP and t[1] - t[0] == ingresso.SPARSE_STEP, t
    assert len(frames.candidates(p, TMP / "radi")) >= 2


if __name__ == "__main__":
    import shutil
    try:
        for name, fn in list(globals().items()):
            if name.startswith("test_"):
                fn()
                print("ok ", name, flush=True)
    finally:
        ingresso._speech_audio.cache_clear()
        shutil.rmtree(TMP, ignore_errors=True)
