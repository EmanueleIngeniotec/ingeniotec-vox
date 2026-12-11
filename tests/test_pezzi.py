"""Impronte delle voci con segmenti di Whisper oltre la fine dell'audio (0.1.3).

    .venv\\Scripts\\python tests\\test_pezzi.py

Call del 11/12/2026: Whisper aveva messo «Ciao!», «Grazie.», «garder» fino a 2254,8 s su un audio di
2237,5 s; i pezzi oltre la fine davano un'impronta vuota e la separazione delle voci si fermava con
«ValueError: … inhomogeneous shape». Serve il modello delle voci in models\\diarizzazione.
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingeniotec_vox.core import diarize  # noqa: E402
from ingeniotec_vox.core.transcribe import SAMPLE_RATE  # noqa: E402


def test_pezzi_oltre_la_fine() -> None:
    if not diarize.available():
        print("salto: manca il modello delle voci")
        return
    rnd = np.random.default_rng(0)
    samples = (rnd.standard_normal(10 * SAMPLE_RATE) * 0.05).astype(np.float32)   # 10 s di audio
    segments = [{"start": 0.0, "end": 6.0}, {"start": 9.6, "end": 10.4},     # a cavallo della fine
                {"start": 10.0, "end": 11.0}, {"start": 11.0, "end": 25.0}]   # tutti oltre la fine
    units = diarize._units(segments)
    emb = diarize._embeddings(samples, units, threads=2)
    assert emb.shape[0] == len(units) and emb.ndim == 2, emb.shape
    assert np.allclose(np.linalg.norm(emb, axis=1), 1.0, atol=1e-3)


if __name__ == "__main__":
    test_pezzi_oltre_la_fine()
    print("ok  test_pezzi_oltre_la_fine")
