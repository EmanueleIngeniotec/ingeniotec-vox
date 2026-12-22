"""Registrazioni con due monitor affiancati (0.1.4): ogni candidato è uno schermo solo.

    .venv\\Scripts\\python tests\\test_schermi.py

Video sintetico 1280×360 (32:9, cioè due schermi 640×360), un fotogramma chiave al secondo:
lo schermo 1 cambia a 0 s e 40 s, lo schermo 2 a 0 s e 25 s.
"""

import sys
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingeniotec_vox.core import frames  # noqa: E402


def make_video(path: Path, seconds: int = 60) -> None:
    import av

    with av.open(str(path), "w") as out:
        st = out.add_stream("libx264", rate=1)
        st.width, st.height, st.pix_fmt = 1280, 360, "yuv420p"
        st.codec_context.gop_size = 1
        for t in range(seconds):
            img = np.zeros((360, 1280, 3), np.uint8)
            img[:, :640] = (200, 30, 30) if t < 40 else (30, 200, 30)
            img[:, 640:] = (30, 30, 200) if t < 25 else (230, 230, 230)
            fr = av.VideoFrame.from_ndarray(img, format="rgb24")
            fr.pts, fr.time_base = t, Fraction(1, 1)
            for p in st.encode(fr):
                out.mux(p)
        for p in st.encode():
            out.mux(p)


def test_numero_schermi() -> None:
    assert frames.screens(1920, 1080) == 1
    assert frames.screens(1920, 1200) == 1
    assert frames.screens(3840, 1080) == 2
    assert frames.screens(5760, 1080) == 3


def test_candidati_per_schermo() -> None:
    from PIL import Image

    with tempfile.TemporaryDirectory() as tmp:
        video = Path(tmp) / "due_schermi.mp4"
        make_video(video)
        found = frames.candidates(video, Path(tmp) / "fotogrammi")
        got = [(f["t"], f["schermo"]) for f in found]
        assert got == [(0.0, 1), (0.0, 2), (25.0, 2), (40.0, 1)], got
        with Image.open(Path(tmp) / "fotogrammi" / found[0]["file"]) as im:
            assert im.size == (640, 360), im.size            # uno schermo, non tutta la tela
        assert frames.label(found[2]) == "f003 (0:00:25, schermo 2)"
        sheets = frames.contact_sheets(found, Path(tmp) / "fotogrammi", Path(tmp) / "fogli")
        import re
        text = frames.listing(found, sheets)        # Claude non può elencare i file: ogni percorso deve esistere
        paths = re.findall(r"`([^`]+)`", text)
        assert len(paths) == len(found) + len(sheets) and all((Path(tmp) / p).is_file() for p in paths), paths
        assert len(sheets) == 1 and sheets[0]["ids"] == ["f001", "f002", "f003", "f004"]


def _continua(w: int = 1280, h: int = 360, shift: int = 0) -> np.ndarray:
    """Un'unica schermata larga: righe orizzontali e sfumatura che attraversano il centro."""
    y, x = np.mgrid[0:h, 0:w]
    img = (60 + 0.08 * x + 0.1 * y).astype(np.float32)
    img[((y + shift) % 37) < 3] = 220                         # righe di testo/bordi orizzontali
    return img.clip(0, 255).astype(np.uint8)


def test_ultrawide_unico_non_si_divide() -> None:
    gs = [_continua(shift=s) for s in range(0, 60, 6)]
    assert frames.split(gs, 2) == 1


def test_galleria_su_ultrawide_non_si_divide() -> None:
    """Teams a tutto schermo su un 32:9: due webcam diverse, separate da uno spazio al centro."""
    rng = np.random.default_rng(0)
    gs = []
    for _ in range(6):
        img = np.full((360, 1280), 31, np.uint8)
        img[:25] = 20                                         # barra del titolo, continua
        img[40:330, 120:638] = rng.integers(40, 220, (290, 518))   # webcam 1
        img[40:330, 642:1160] = rng.integers(40, 220, (290, 518))  # webcam 2, spazio 4 px
        gs.append(img)
    assert frames.split(gs, 2) == 1


def test_due_monitor_si_dividono() -> None:
    a, b = _continua(shift=0), _continua(shift=17)[:, ::-1]
    two = np.concatenate([a[:, :640], b[:, :640]], axis=1)   # righe sfalsate tra i due lati
    assert frames.split([two] * 4, 2) == 2
    bars = two.copy()
    bars[:, 600:680] = 0                                      # monitor con bande nere ai lati
    assert frames.split([bars] * 4, 2) == 2
    assert frames.split([two], 1) == 1


def test_video_ultrawide_unico() -> None:
    import av

    with tempfile.TemporaryDirectory() as tmp:
        video = Path(tmp) / "ultrawide.mp4"
        with av.open(str(video), "w") as out:
            st = out.add_stream("libx264", rate=1)
            st.width, st.height, st.pix_fmt = 1280, 360, "yuv420p"
            st.codec_context.gop_size = 1
            for t in range(30):
                g = _continua(shift=t * 5)
                fr = av.VideoFrame.from_ndarray(np.dstack([g] * 3), format="rgb24")
                fr.pts, fr.time_base = t, Fraction(1, 1)
                for p in st.encode(fr):
                    out.mux(p)
            for p in st.encode():
                out.mux(p)
        assert frames.video_screens(video) == 1
        found = frames.candidates(video, Path(tmp) / "fotogrammi")
        assert found and all("schermo" not in f for f in found)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
