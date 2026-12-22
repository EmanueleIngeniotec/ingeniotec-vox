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
LANG_SURE = 0.55            # lingua di un tratto: sotto questa probabilità vale quella principale
LANG_CERTAIN = 0.95         # sicurezza con cui si accetta anche una lingua mai sentita prima
LANG_REAL = 0.05            # quota del parlato oltre la quale una seconda lingua c'è davvero
LOGPROB_MIN = -0.5          # sotto, la frase è trascritta con poca sicurezza (tarato sulle call del 2026)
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


class PerWindow:
    """Lingua riconosciuta a ogni tratto di ~30 s, non una volta sola per tutta la call.

    Whisper, se gli si dice «italiano», traduce a orecchio chi parla inglese («light switch» → «luce
    svizzera») e a volte salta il parlato, senza segnarlo. Qui si mette davanti al modello, lascia
    scegliere la lingua di ogni tratto e se è molto incerta usa quella principale."""

    def __init__(self, model, main: str, allowed=()):
        """`allowed`: lingue ammesse oltre a italiano, inglese e alla principale (quelle sentite più volte).
        Le altre solo se il modello è molto sicuro: un accento straniero passa facilmente per spagnolo o
        portoghese, e il testo uscirebbe tradotto."""
        self._model, self.main = model, main
        self.allowed = {main, "it", "en", *allowed}
        self.lang, self.mixed = main, False         # tratto in corso, letto da chi riceve i segmenti

    def __getattr__(self, name):
        return getattr(self._model, name)

    def detect_language(self, *args, **kw):
        results = self._model.detect_language(*args, **kw)
        ranked = list(results[0])
        if not ranked or ranked[0][1] < LANG_CERTAIN:
            ranked = [x for x in ranked if x[0].strip("<|>") in self.allowed] or ranked
        total = sum(p for _, p in ranked) or 1.0
        ranked = [(tok, p / total) for tok, p in ranked]
        if ranked:
            first = ranked[0][1]
            self.mixed = first < 0.6 and len(ranked) > 1 and ranked[1][1] >= 0.2
            if first < LANG_SURE:
                ranked.sort(key=lambda x: x[0] != f"<|{self.main}|>")
            self.lang = ranked[0][0].strip("<|>")
        return [ranked, *results[1:]]


def cut_points(speech: list[dict], samples, step: float = 1800.0, slack: float = 180.0) -> list[int]:
    """Dove dividere una registrazione lunga (campioni): a metà della pausa più vicina a ogni `step`
    secondi. Tutta insieme, una lezione di 4 ore occuperebbe più di 12 GB di memoria."""
    import numpy as np

    n, cuts = len(samples), []
    pauses = [(a["end"], b["start"]) for a, b in zip(speech, speech[1:]) if b["start"] > a["end"]]
    target = int(step * SAMPLE_RATE)
    while n - (cuts[-1] if cuts else 0) > target * 1.5:
        want, lim = (cuts[-1] if cuts else 0) + target, int(slack * SAMPLE_RATE)
        near = [(a + b) // 2 for a, b in pauses if abs((a + b) // 2 - want) <= lim]
        if near:
            cuts.append(min(near, key=lambda c: abs(c - want)))
        else:                       # nessuna pausa: il punto più silenzioso
            size = int(0.8 * SAMPLE_RATE)
            part = samples[want - lim:want + lim]
            rows = np.abs(part[:len(part) // size * size]).reshape(-1, size).mean(axis=1)
            cuts.append(want - lim + int(rows.argmin()) * size + size // 2)
    return cuts


def untranscribed(speech: list[dict], segments: list[dict], minimum: float = 8.0) -> list[tuple[float, float]]:
    """Tratti in cui si sente parlare ma Whisper non ha scritto nulla (s)."""
    out = []
    spans = sorted((s["start"], s["end"]) for s in segments)
    for v in speech:
        a, b = v["start"] / SAMPLE_RATE, v["end"] / SAMPLE_RATE
        free = [(a, b)]
        for s, e in spans:
            if e <= a or s >= b:
                continue
            free = [p for x, y in free for p in ((x, min(y, s)), (max(x, e), y)) if p[1] - p[0] > 0]
        out += [(x, y) for x, y in free if y - x >= minimum]
    return out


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
        elif s.get("due_lingue"):
            why = "due lingue insieme"
        elif s.get("compressione", 0) > 2.4 or (
                LOOP.search(s["text"]) and not (probs and sum(probs) / len(probs) >= 0.7)):
            why = "ripetizioni"
            # le cifre ripetute possono essere un codice: si segnano ma non si accorciano
            s["text"] = LOOP.sub(lambda m: m[0] if re.search(r"\d", m[1]) else m[1] + " …", s["text"])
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
    from faster_whisper.vad import get_speech_timestamps

    samples, _, audio_info = speech_audio(audio, max_seconds)
    duration = len(samples) / SAMPLE_RATE

    wm = WhisperModel(resolve_model(model), device="cuda", compute_type="float16")
    langs = {language: 1.0} if language else detect_languages(wm, samples)
    main = max(langs, key=langs.get)
    if not language:
        wm.model = PerWindow(wm.model, main, langs)
    speech = get_speech_timestamps(samples)
    edges = [0, *cut_points(speech, samples), len(samples)]
    result, talk = [], {}

    def listen(a: int, b: int, **opts) -> None:
        """Trascrive samples[a:b] e aggiunge i segmenti a `result`, con i tempi della registrazione."""
        t0, t1 = a / SAMPLE_RATE, b / SAMPLE_RATE
        # condition_on_previous_text=False: un errore non si trascina nelle frasi dopo (ripetizioni a ciclo)
        segments, _ = wm.transcribe(samples[a:b], language=main, beam_size=5,
                                    word_timestamps=True, condition_on_previous_text=False,
                                    multilingual=not language, **{"vad_filter": True, **opts})
        for s in segments:
            if t0 + s.start >= t1:      # oltre la fine dell'audio: testo inventato da Whisper
                continue
            words = [[round(t0 + w.start, 2), round(min(t0 + w.end, t1), 2), w.word, round(w.probability, 2)]
                     for w in s.words or [] if t0 + w.start < t1]
            seg = {"start": round(t0 + s.start, 2), "end": round(min(t0 + s.end, t1), 2),
                   "text": s.text.strip(), "logprob": round(s.avg_logprob, 2),
                   "no_speech": round(s.no_speech_prob, 2),
                   "compressione": round(s.compression_ratio, 2), "parole": words}
            if not language:
                lang = wm.model.lang
                talk[lang] = talk.get(lang, 0.0) + s.end - s.start
                if lang != main:
                    seg["lingua"] = lang
                if wm.model.mixed:
                    seg["due_lingue"] = True
            result.append(seg)
            if progress and duration:
                progress(min((t0 + s.end) / duration, 1.0))

    for a, b in zip(edges, edges[1:]):
        listen(a, b)
    # a volte Whisper salta un tratto in cui si parla: riascoltato da solo, di solito lo scrive
    for x, y in untranscribed(speech, result, 3.0):
        listen(int(x * SAMPLE_RATE), int(y * SAMPLE_RATE), vad_filter=False)
    total = sum(talk.values())
    if total:
        langs = {k: v / total for k, v in sorted(talk.items(), key=lambda x: -x[1])
                 if k == main or v / total >= LANG_REAL}
    mark_uncertain(result, list(langs))
    lost = untranscribed(speech, result)
    for x, y in lost:
        result.append({"start": round(x, 2), "end": round(y, 2), "text": "(si sente parlare ma non si capisce)",
                       "logprob": -9.0, "no_speech": 0.0, "compressione": 1.0, "parole": [],
                       "incerto": "non trascritto"})
    result.sort(key=lambda s: s["start"])
    return {
        "language": main,
        "language_probability": round(langs.get(main, 1.0), 3),
        "lingue": {k: round(v, 3) for k, v in langs.items()},
        "duration": round(duration, 2),
        "audio": audio_info,
        "segments": result,
    }
