"""Controlli senza video né GPU su riquadri di Teams e Meet e impronta di chi registra (0.1.3–0.1.4).

    .venv\\Scripts\\python tests\\test_riquadri.py

Riquadri: un fotogramma 1080p sintetico per tema, con i colori del bordo misurati sulle call
reali (OM_473, 27/11/2026: tema scuro 127,132,245 spesso 3 px; tema chiaro indaco scuro 2 px,
sbiadito dalla compressione) e Google Meet (IC_537, 16/11/2026: azzurro #A8C7FA, 4 px).
Impronta: file temporaneo al posto di %LOCALAPPDATA%.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingeniotec_vox.core import diarize  # noqa: E402

DARK = {"sfondo": (31, 31, 31), "riquadro": (60, 60, 60), "bordo": [(128, 132, 229), (126, 138, 238),
                                                                      (99, 100, 167)]}
LIGHT = {"sfondo": (245, 245, 247), "riquadro": (190, 180, 170), "bordo": [(59, 62, 113), (96, 90, 160)]}
MEET = {"sfondo": (18, 18, 18), "riquadro": (60, 60, 60), "bordo": [(155, 183, 234), (168, 196, 247),
                                                                      (166, 197, 249), (173, 204, 255)]}
TILE = (962, 73, 1389, 312)          # riquadro della griglia 4×4 di Teams a 1080p


def frame(theme: dict, boxes: list, fade: float = 0.0, seed: int = 0) -> np.ndarray:
    """Fotogramma con i riquadri `boxes` evidenziati; `fade` = quota di pixel del bordo persi."""
    rnd = np.random.default_rng(seed)
    img = np.empty((1080, 1920, 3), np.uint8)
    img[:] = theme["sfondo"]
    for x in range(100, 1800, 431):
        for y in range(73, 1040, 243):
            img[y:y + 239, x:x + 427] = theme["riquadro"]
    for x0, y0, x1, y1 in boxes:
        for k, col in enumerate(theme["bordo"]):
            for side in (np.s_[y0 + k, x0:x1 + 1], np.s_[y1 - k, x0:x1 + 1],
                         np.s_[y0:y1 + 1, x0 + k], np.s_[y0:y1 + 1, x1 - k]):
                img[side] = col
        if fade:
            band = np.zeros(img.shape[:2], bool)
            band[y0:y1 + 1, x0:x1 + 1] = True
            band[y0 + 3:y1 - 2, x0 + 3:x1 - 2] = False
            lost = band & (rnd.random(band.shape) < fade)
            img[lost] = theme["riquadro"]
    return img


def near(found: list, want: tuple, tol: int = 3) -> bool:
    return any(all(abs(a - b) <= tol for a, b in zip(f, want)) for f in found)


def test_temi() -> None:
    for nome, theme in (("scuro", DARK), ("chiaro", LIGHT), ("meet", MEET)):
        found = diarize.highlight_boxes(frame(theme, [TILE]))
        assert len(found) == 1 and near(found, TILE), (nome, found)
        # bordo sbiadito: ~25% dei pixel persi, come il lato superiore misurato nel tema chiaro
        found = diarize.highlight_boxes(frame(theme, [TILE], fade=0.25))
        assert near(found, TILE), (nome, "sbiadito", found)
        assert diarize.highlight_boxes(frame(theme, [])) == [], (nome, "nessuno")


def test_due_riquadri_vicini() -> None:
    below = (962, 316, 1389, 554)
    for theme in (DARK, LIGHT):
        found = diarize.highlight_boxes(frame(theme, [TILE, below]))
        assert near(found, TILE) and near(found, below), found
        assert all(y1 - y0 >= diarize.BOX_H[0] for _, y0, _, y1 in found), found   # niente striscia


def test_cielo_blu_non_e_un_bordo() -> None:
    img = frame(LIGHT, [])
    img[316:554, 962:1389] = (100, 150, 220)       # sfondo virtuale con cielo (equitix)
    assert diarize.highlight_boxes(img) == []


def test_felpa_blu_dentro_il_bordo_meet() -> None:
    # Fadelli (IC_537, 16/11): felpa blu scuro, tinta di Teams, dentro il bordo azzurro di Meet
    img = frame(MEET, [TILE])
    img[120:300, 1050:1300] = (33, 52, 112)
    assert near(diarize.highlight_boxes(img), TILE)


def test_linea_lunga_non_e_un_riquadro() -> None:
    # rettangolo azzurro lungo e basso in un disegno CAD condiviso (IC_537, 16/11): proporzioni 6:1
    img = frame(MEET, [(300, 500, 1100, 630)])
    assert diarize.highlight_boxes(img) == []


def test_impronta() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["LOCALAPPDATA"] = tmp
        f = Path(tmp) / "Ingeniotec Vox" / diarize.PRINT_FILE
        f.parent.mkdir()
        vec = np.ones(4, np.float32) / 2
        # impronta 0.1.2 da una sola call, senza «secondi»: ignorata e poi sostituita
        f.write_text(json.dumps({"mario rossi": {"nome": "Mario Rossi", "modello": diarize.EMBEDDING_MODEL,
                                                 "chiamate": 1, "impronta": [-0.5] * 4}}), "utf-8")
        assert diarize.load_print("Mario Rossi") is None
        assert diarize.save_print("Mario Rossi", vec, 120.0) == 1
        assert np.allclose(diarize.load_print("Mario Rossi"), vec)
        assert diarize.save_print("Mario Rossi", vec, 90.0) == 2
        data = json.loads(f.read_text("utf-8"))["mario rossi"]
        assert data["secondi"] == 210.0, data


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"ok  {name}")
