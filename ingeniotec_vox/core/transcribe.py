"""Trascrizione locale con faster-whisper su GPU."""

import os
import re
import sys
import unicodedata
from pathlib import Path

from . import cuda_dll
from .ingresso import SAMPLE_RATE, speech_audio

MODEL_NAME = "large-v3"
MODEL_DIRNAME = "faster-whisper-large-v3"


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


LANG_WINDOWS = 8            # punti della call in cui si riconosce la lingua
LANG_SHARE = 0.2            # quota minima perché una seconda lingua conti
LOGPROB_MIN = -0.9          # sotto, la frase è trascritta con poca sicurezza
WORD_PROB_MIN = 0.45        # probabilità media delle parole, idem
LOOP = re.compile(r"(\b[\w'’]+(?:[\s,.;!?…-]+[\w'’]+){0,5}?)(?:[\s,.;!?…-]+\1\b){3,}", re.I)


def detect_languages(wm, samples) -> dict[str, float]:
    """Lingue parlate, con la quota: si ascoltano i 30 s più pieni di `LANG_WINDOWS` tratti della
    registrazione, non solo l'inizio (attese, saluti in un'altra lingua)."""
    import numpy as np

    from .ingresso import levels

    size = 30 * SAMPLE_RATE
    if len(samples) <= size:
        starts = [0]
    else:
        lev = np.maximum(levels(samples), -60)
        run = np.convolve(lev, np.ones(30), "valid") if len(lev) >= 30 else lev[:1]
        starts = [int(p[np.argmax(run[p])]) * SAMPLE_RATE
                  for p in np.array_split(np.arange(len(run)), min(LANG_WINDOWS, len(run)))]
    votes: dict[str, float] = {}
    for s in starts:
        lang, prob, *_ = wm.detect_language(samples[s:s + size])
        votes[lang] = votes.get(lang, 0.0) + float(prob)
    total = sum(votes.values()) or 1.0
    best = max(votes, key=votes.get)
    return {k: v / total for k, v in sorted(votes.items(), key=lambda x: -x[1])
            if k == best or v / total >= LANG_SHARE}


def _foreign(text: str, langs: list[str]) -> bool:
    """Lettere di un alfabeto non latino in una call in lingue europee occidentali."""
    if not set(langs) <= {"it", "en", "de", "fr", "es", "pt", "nl", "sv", "da", "no", "fi", "pl", "ro",
                          "cs", "sl", "hr", "hu", "tr", "ca"}:
        return False
    odd = [c for c in text if c.isalpha() and "LATIN" not in unicodedata.name(c, "LATIN")]
    return len([c for c in odd if ord(c) > 0x3ff]) >= 2      # simboli greci isolati (Δ, Ω) no


def mark_uncertain(segments: list[dict], langs: list[str]) -> None:
    """Segna `incerto` (con il motivo) le frasi che Whisper ha capito male; le ripetizioni a ciclo si
    accorciano, altrimenti riempirebbero la trascrizione di testo inventato."""
    for s in segments:
        why = ""
        probs = [w[3] for w in s.get("parole", []) if len(w) > 3]
        if _foreign(s["text"], langs):
            why = "alfabeto estraneo"
        elif LOOP.search(s["text"]) or s.get("compressione", 0) > 2.4:
            why = "ripetizioni"
            s["text"] = LOOP.sub(r"\1 …", s["text"])
        elif s.get("logprob", 0) < LOGPROB_MIN:
            why = "poca sicurezza"
        elif s.get("no_speech", 0) > 0.6 and s.get("logprob", 0) < -0.6:
            why = "forse non è parlato"
        elif len(probs) >= 3 and sum(probs) / len(probs) < WORD_PROB_MIN:
            why = "poca sicurezza"
        if why:
            s["incerto"] = why
    # la stessa frase breve ripetuta per molti segmenti di fila («The.», «Grazie.») è inventata
    i = 0
    while i < len(segments):
        j = i
        while j + 1 < len(segments) and segments[j + 1]["text"].lower() == segments[i]["text"].lower():
            j += 1
        if j - i >= 3:
            for s in segments[i:j + 1]:
                s["incerto"] = "ripetizioni"
        i = j + 1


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
    langs = {language: 1.0} if language else detect_languages(wm, samples)
    main = max(langs, key=langs.get)
    # condition_on_previous_text=False: un errore non si trascina nelle frasi dopo (ripetizioni a ciclo)
    segments, _ = wm.transcribe(samples, language=main, vad_filter=True, beam_size=5,
                                word_timestamps=True, condition_on_previous_text=False,
                                multilingual=len(langs) > 1)
    result = []
    for s in segments:
        if s.start >= duration:     # oltre la fine dell'audio: testo inventato da Whisper
            continue
        words = [[round(w.start, 2), round(min(w.end, duration), 2), w.word, round(w.probability, 2)]
                 for w in s.words or [] if w.start < duration]
        result.append({"start": round(s.start, 2), "end": round(min(s.end, duration), 2),
                       "text": s.text.strip(), "logprob": round(s.avg_logprob, 2),
                       "no_speech": round(s.no_speech_prob, 2),
                       "compressione": round(s.compression_ratio, 2), "parole": words})
        if progress and duration:
            progress(min(s.end / duration, 1.0))
    mark_uncertain(result, list(langs))
    return {
        "language": main,
        "language_probability": round(langs[main], 3),
        "lingue": {k: round(v, 3) for k, v in langs.items()},
        "duration": round(duration, 2),
        "audio": audio_info,
        "segments": result,
    }
