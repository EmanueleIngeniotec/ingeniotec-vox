"""Quanto regge Vox con una registrazione scarsa: copie peggiorate di un tratto di una call vera.

    .venv\\Scripts\\python tests\\prova_degradate.py crea <video> <cartella> --da 600 --secondi 600
    .venv\\Scripts\\python tests\\prova_degradate.py esegui <cartella> [variante …]
    .venv\\Scripts\\python tests\\prova_degradate.py confronta <cartella> [--riferimento LAVORO --da 600]

`crea` prepara le varianti, `esegui` fa le fasi fino ai nomi (usa Claude: 2 richieste a variante),
`confronta` misura, secondo per secondo, quante volte il nome è lo stesso dell'originale (o di un
lavoro completo già controllato). Le copie contengono dati veri: solo in `_out/`, mai nel repository.
"""

import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingeniotec_vox import pipeline_call  # noqa: E402
from ingeniotec_vox.core import diarize, ingresso  # noqa: E402

SR = ingresso.SAMPLE_RATE
# nome: (altezza video o None, crf, fps)
VIDEO = {"originale": (0, 20, 10), "720p": (720, 24, 10), "360p": (360, 26, 10), "compresso": (0, 40, 10)}
AUDIO = ["basso", "separate", "solo_audio", "troncato", "rumore"]


def cut_audio(video: Path, start: float, secs: float) -> list:
    with ingresso.open_media(video) as c:
        n = len(c.streams.audio)
    a, b = int(start * SR), int((start + secs) * SR)
    return [ingresso._decode_track(video, k, b)[a:b] for k in range(min(n, 2))]


def write(dst: Path, src: Path | None, tracks: list, start: float, secs: float, height=0, crf=20, fps=10):
    import av
    with av.open(str(dst), "w") as out:
        vs = None
        if src:
            inp = av.open(str(src))
            iv = inp.streams.video[0]
            iv.thread_type = "AUTO"
            h = height or iv.codec_context.height
            w = round(iv.codec_context.width * h / iv.codec_context.height / 2) * 2
            vs = out.add_stream("libx264", rate=fps, options={"crf": str(crf), "preset": "veryfast"})
            vs.width, vs.height, vs.pix_fmt = w, h, "yuv420p"
            vs.gop_size = fps * 8
        streams = []
        for _ in tracks:
            s = out.add_stream("aac", rate=SR)
            s.layout, s.bit_rate = "mono", 64000
            streams.append(s)
        if vs:
            inp.seek(int(start * 1e6))
            nxt = 0
            for fr in inp.decode(iv):
                t = fr.time - start
                if t >= secs:
                    break
                if t < nxt / fps:
                    continue
                f = fr.reformat(width=w, height=h, format="yuv420p")
                f.pts, f.time_base = nxt, Fraction(1, fps)
                out.mux(vs.encode(f))
                nxt = int(t * fps) + 1
            out.mux(vs.encode())
        for s, x in zip(streams, tracks):
            pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
            for i in range(0, len(pcm) - 1023, 1024):
                f = av.AudioFrame.from_ndarray(pcm[None, i:i + 1024], format="s16", layout="mono")
                f.sample_rate, f.pts, f.time_base = SR, i, Fraction(1, SR)
                out.mux(s.encode(f))
            out.mux(s.encode())


def remux(dst: Path, video: Path, tracks: list):
    """Stesso video di `video` (copiato), audio diverso."""
    import av
    with av.open(str(video)) as inp, av.open(str(dst), "w") as out:
        iv = inp.streams.video[0]
        vs = out.add_stream_from_template(iv)
        streams = []
        for _ in tracks:
            s = out.add_stream("aac", rate=SR)
            s.layout, s.bit_rate = "mono", 64000
            streams.append(s)
        for p in inp.demux(iv):
            if p.dts is not None:
                p.stream = vs
                out.mux(p)
        for s, x in zip(streams, tracks):
            pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
            for i in range(0, len(pcm) - 1023, 1024):
                f = av.AudioFrame.from_ndarray(pcm[None, i:i + 1024], format="s16", layout="mono")
                f.sample_rate, f.pts, f.time_base = SR, i, Fraction(1, SR)
                out.mux(s.encode(f))
            out.mux(s.encode())


def interleave(path: Path) -> None:
    """Audio e video alternati nel file, come li scrive OBS: solo così il troncamento è realistico."""
    import heapq

    import av
    tmp = path.with_suffix(".tmp.mkv")
    n = 0
    with av.open(str(path)) as c:
        n = len(c.streams)
    inputs = [av.open(str(path)) for _ in range(n)]
    with av.open(str(tmp), "w") as out:
        dst = [out.add_stream_from_template(inputs[0].streams[k]) for k in range(n)]

        def packets(k):
            for p in inputs[k].demux(inputs[k].streams[k]):
                if p.dts is not None:
                    yield float(p.dts * p.time_base), k, p
        for _, k, p in heapq.merge(*(packets(k) for k in range(n)), key=lambda x: x[:2]):
            p.stream = dst[k]
            out.mux(p)
    for c in inputs:
        c.close()
    tmp.replace(path)


def crea(a) -> None:
    from concurrent.futures import ThreadPoolExecutor
    d = a.cartella
    d.mkdir(parents=True, exist_ok=True)
    tracks = cut_audio(a.video, a.da, a.secondi)
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda kv: write(d / f"{kv[0]}.mkv", a.video, tracks, a.da, a.secondi, *kv[1]),
                    VIDEO.items()))
    base = d / "originale.mkv"
    remux(d / "basso.mkv", base, [t * 10 ** (-30 / 20) for t in tracks])
    rnd = np.random.default_rng(0).standard_normal(len(tracks[0])).astype(np.float32)
    level = np.sqrt((tracks[0] ** 2).mean())
    remux(d / "rumore.mkv", base, [tracks[0] + rnd * level * 0.35])
    if len(tracks) > 1:
        remux(d / "separate.mkv", base, [tracks[0] - tracks[1], tracks[1]])
    write(d / "solo_audio.m4a", None, tracks[:1], a.da, a.secondi)
    interleave(base)
    raw = base.read_bytes()
    (d / "troncato.mkv").write_bytes(raw[:int(len(raw) * 0.6)])
    print("\n".join(f"{f.name} {f.stat().st_size / 1e6:.1f} MB" for f in sorted(d.glob("*.m*"))))


class Stop(Exception):
    pass


def esegui(a) -> None:
    def stop(*_):
        raise Stop
    pipeline_call.split_blocks = stop
    diarize.save_print = lambda *_: 0       # l'impronta vera di chi registra non si tocca
    for f in sorted(a.cartella.glob("*.m*")):
        if a.varianti and f.stem not in a.varianti:
            continue
        try:
            pipeline_call.run(f, a.cartella / "lavori", f.stem, recorder=a.chi_registra, redo=a.rifai,
                              echo=lambda m, n=f.stem: print(f"[{n}] {m}", flush=True))
        except Stop:
            pass


def persons(work: Path) -> list[tuple]:
    segs = json.loads((work / "trascrizione.json").read_text("utf-8"))["segments"]
    nomi = json.loads((work / "nomi.json").read_text("utf-8"))
    voci = json.loads((work / "voci.json").read_text("utf-8"))
    corr = work / pipeline_call.CORREZIONI
    fix = json.loads(corr.read_text("utf-8")).get("voci", {}) if corr.is_file() else {}
    unsure = nomi.get("incerti") or [False] * len(segs)
    return [(s["start"], s["end"], fix.get(v["voce"], n), u)
            for s, n, u, v in zip(segs, nomi["segmenti"], unsure, voci["segmenti"])]


def simili(a: str, b: str) -> bool:
    """Stessa persona scritta in modo un po' diverso (a 360p un nome si può leggere con una lettera sbagliata)."""
    from difflib import SequenceMatcher
    a, b = a.casefold(), b.casefold()
    return a == b or a.split()[:1] == b.split()[:1] or SequenceMatcher(None, a, b).ratio() >= 0.8


def grid(ps: list, start: float, secs: float) -> list:
    """Per ogni decimo di secondo: None (silenzio) o (nome, incerto)."""
    g = [None] * int(secs * 10)
    for s, e, n, u in ps:
        for k in range(max(0, int((s - start) * 10)), min(len(g), int((e - start) * 10))):
            g[k] = (n, u)
    return g


def al_riquadro(work: Path, highlights: list, ps: list) -> str:
    """Prova diretta: chi è evidenziato nel video mentre si parla. Ogni riquadro (posizione) prende il
    nome più frequente; si contano i fotogrammi in cui il nome assegnato è un altro."""
    from collections import Counter, defaultdict
    seen = defaultdict(Counter)
    for f in highlights:
        if len(f["riquadri"]) != 1:
            continue
        name = next((n for s, e, n, _ in ps if s <= f["t"] - diarize.LAG / 2 <= e), None)
        if name:
            seen[tuple(round(v / 80) for v in f["riquadri"][0])][name] += 1
    total = sum(sum(c.values()) for c in seen.values())
    right = sum(c.most_common(1)[0][1] for c in seen.values())
    return f"{right}/{total}"


def confronta(a) -> None:
    works = {p.name: p / "_lavoro" for p in sorted((a.cartella / "lavori").iterdir())
             if (p / "_lavoro" / "nomi.json").is_file()}
    dur = max(e for _, e, *_ in persons(works["originale"]))
    ref = grid(persons(a.riferimento / "_lavoro"), a.da, dur) if a.riferimento else \
        grid(persons(works["originale"]), 0, dur)
    lights = json.loads((works["originale"] / "riquadri.json").read_text("utf-8"))
    print(f"{'variante':<12}{'uguale':>8}{'scritto':>9}{'«?»':>8}{'incerto':>9}{'DIVERSO':>9}   (quote del parlato comune); "
          "concorda con il riquadro evidenziato; «scritto» = stessa persona, nome scritto diverso")
    for name, w in works.items():
        g = grid(persons(w), 0, dur)
        both = [(r[0], x) for r, x in zip(ref, g) if r and x and r[0]]
        n = len(both) or 1
        spelt = sum(bool(x[0]) and simili(r, x[0]) and r.casefold() != x[0].casefold() for r, x in both)
        same = sum(simili(r, x[0]) for r, x in both)
        none = sum(not x[0] for r, x in both)
        unsure = sum(bool(x[0]) and not simili(r, x[0]) and x[1] for r, x in both)
        wrong = n - same - none - unsure
        print(f"{name:<12}{same / n:>8.1%}{spelt / n:>9.1%}{none / n:>8.1%}{unsure / n:>9.1%}{wrong / n:>9.1%}"
              f"   {n / 600:.1f} min; {al_riquadro(w, lights, persons(w))}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("crea")
    c.add_argument("video", type=Path)
    c.add_argument("cartella", type=Path)
    e = sub.add_parser("esegui")
    e.add_argument("cartella", type=Path)
    e.add_argument("varianti", nargs="*")
    e.add_argument("--chi-registra", default="")
    e.add_argument("--rifai")
    r = sub.add_parser("confronta")
    r.add_argument("cartella", type=Path)
    r.add_argument("--riferimento", type=Path)
    for x in (c, r):
        x.add_argument("--da", type=float, default=0)
    c.add_argument("--secondi", type=float, default=600)
    a = p.parse_args()
    {"crea": crea, "esegui": esegui, "confronta": confronta}[a.cmd](a)


if __name__ == "__main__":
    main()
