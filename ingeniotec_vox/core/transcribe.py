"""Trascrizione locale con faster-whisper su GPU."""

import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from . import cuda_dll
from .ingresso import SAMPLE_RATE, speech_audio

MODEL_NAME = "large-v3"
MODEL_DIRNAME = "faster-whisper-large-v3"


@dataclass
class Segment:
    start: float
    end: float
    text: str


def resolve_model(explicit: str | None = None) -> str:
    """Percorso del modello: argomento > VOX_MODEL_DIR > cartella `models` accanto
    all'eseguibile > nome Hugging Face (cache locale o download)."""
    if explicit:
        return explicit
    if os.environ.get("VOX_MODEL_DIR"):
        return os.environ["VOX_MODEL_DIR"]
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()
    local = base / "models" / MODEL_DIRNAME
    if (local / "model.bin").is_file():
        return str(local)
    return MODEL_NAME


def transcribe(audio: Path, model: str | None = None, max_seconds: float | None = None,
               language: str | None = None, progress=None) -> dict:
    """Trascrive `audio` (qualsiasi formato leggibile da PyAV, anche video).

    `max_seconds` limita l'elaborazione all'inizio del file (test rapidi).
    `progress(frazione)` viene chiamata a ogni segmento riconosciuto.
    """
    cuda_dll.register()
    from faster_whisper import WhisperModel

    samples, _, audio_info = speech_audio(audio, max_seconds)
    duration = len(samples) / SAMPLE_RATE

    wm = WhisperModel(resolve_model(model), device="cuda", compute_type="float16")
    segments, info = wm.transcribe(samples, language=language, vad_filter=True, beam_size=5)
    result = []
    for s in segments:
        if s.start >= duration:     # oltre la fine dell'audio: testo inventato da Whisper
            continue
        result.append(Segment(round(s.start, 2), round(min(s.end, duration), 2), s.text.strip()))
        if progress and duration:
            progress(min(s.end / duration, 1.0))
    return {
        "language": info.language,
        "language_probability": round(info.language_probability, 3),
        "duration": round(duration, 2),
        "audio": audio_info,
        "segments": [asdict(s) for s in result],
    }
