"""Pipeline "report di call": video → report snello + allegato (.docx e PDF).

Fasi, ognuna con checkpoint in `<out>/<nome>/_lavoro/`:
trascrizione → fotogrammi → partecipanti → voci → nomi → blocchi (map)
→ report (reduce) → verifica sulla trascrizione → schermate → documenti → PDF.

Le fasi voci e nomi (Fase 4) si saltano se manca sherpa-onnx o il modello delle voci:
in quel caso gli interventi si attribuiscono dal solo contenuto, come prima.
"""

import json
import re
import shutil
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from . import __version__
from .core import (affidabilita, claude, diarize, env_check, frames, ingresso, partecipanti, rubrica as rub,
                   transcribe, verifica)
from .core.jobs import RECORD, Job
from .core.quando import quando
from .docs import call_report, pdf
from .profiles import Profile

RUBRICA = "rubrica.json"               # copia della rubrica usata
CORREZIONI = "correzioni_nomi.json"   # nomi corretti a mano dalla GUI (voce → nome)

# file di checkpoint di ogni fase, in ordine: `rifai` cancella dalla fase indicata in poi
STEPS = {
    "trascrizione": ["ingresso.json", "trascrizione.json"],
    "fotogrammi": ["fotogrammi.json", "fogli.json", "fotogrammi", "fogli"],
    "partecipanti": ["partecipanti.json"],
    "voci": ["voci.json", "voci_impronte.npy", CORREZIONI],
    "nomi": ["riquadri.json", "evidenze.json", "voci_fogli", "nomi.json"],
    "blocchi": ["blocchi"],
    "report": ["report.json"],
    "verifica": ["verifica.json", "report_verificato.json"],
    "schermate": ["schermate.json", "schermate"],
}


def call_meta(video: Path) -> dict:
    """Data e ora della registrazione (`core/quando.py`); `ora` vuota se non si conosce, `nota` se incerte."""
    q = quando(video)
    return {"data": f"{q.giorno:%d/%m/%Y}", "ora": f"{q.giorno:%H:%M}" if q.ora else "", "iso": f"{q.giorno:%Y-%m-%d}",
            "nota_data": q.nota, "video": video.name}


def call_id(video: Path) -> str:
    """Sigla della registrazione, senza il nome del file (può citare clienti)."""
    import hashlib
    return hashlib.sha1(f"{video.name}|{video.stat().st_size}".encode()).hexdigest()[:12]


def default_name(video: Path) -> str:
    meta = call_meta(video)
    # senza l'ora, due registrazioni dello stesso giorno si distinguono dal file
    return f"Call_{meta['iso']}_{meta['ora'].replace(':', '') or call_id(video)[:6]}"


def reset_from(job: Job, step: str, steps: dict = STEPS) -> None:
    """Cancella i checkpoint da `step` in poi, dall'ultimo al primo: se un file è bloccato restano solo
    fasi coerenti tra loro. L'intenzione si scrive prima (`rifai`), così la ripresa finisce il lavoro."""
    names = list(steps)
    job.record(rifai=step)
    for s in reversed(names[names.index(step):]):
        for item in reversed(steps[s]):
            _remove(job.path(item))
    job.record(rifai="", richiesto="", cambiato="")
    job.log(f"Checkpoint cancellati dalla fase '{step}' in poi")


class FileAperto(RuntimeError):
    """Un file del lavoro è aperto in un altro programma (di solito il report in Word)."""

    def __init__(self, p: Path):
        super().__init__(f"«{Path(p).name}» è aperto in un altro programma (Word?): chiudilo e premi «Riprendi».")


def docs_free(record: dict) -> None:
    """Prima di spendere minuti e richieste: i documenti da riscrivere non devono essere aperti in Word."""
    for f in map(Path, record.get("file", [])):
        try:
            if f.is_file():
                with f.open("r+b"):
                    pass
        except PermissionError as exc:
            raise FileAperto(f) from exc
        except OSError:
            pass


def _remove(p: Path) -> None:
    for attempt in range(4):
        try:
            if p.is_dir():
                shutil.rmtree(p)
            elif p.exists():
                p.unlink()
            return
        except OSError as exc:      # antivirus o sincronizzazione: spesso passa da solo
            if attempt == 3:
                raise FileAperto(p) from exc
            time.sleep(0.5)


def split_blocks(segments: list[dict], seconds: float) -> list[list[dict]]:
    """Blocchi di circa `seconds`, tagliati tra un segmento e l'altro."""
    blocks, cur, start = [], [], 0.0
    for s in segments:
        if cur and s["start"] - start >= seconds:
            blocks.append(cur)
            cur, start = [], s["start"]
        cur.append(s)
    if cur:
        blocks.append(cur)
    return blocks


def transcript_text(segments: list[dict]) -> str:
    """Una riga per segmento; con le voci separate, anche chi parla («?» se non identificato, «Nome?»
    se il nome è incerto). `[incerto]`: frase che Whisper ha capito male."""
    def who(s):
        if "persona" not in s:
            return ""
        return f"{s['persona'] or '?'}{'?' if s['persona'] and s.get('persona_incerta') else ''}: "
    return "\n".join(f"[{frames.hms(s['start'])}] {who(s)}{'[incerto] ' if s.get('incerto') else ''}{s['text']}"
                     for s in segments)


ATTRIBUZIONE_VOCI = (
    "Ogni riga della trascrizione indica chi parla («Nome: …»), riconosciuto dalla voce e dal "
    "riquadro evidenziato nel video; «?» indica una voce non identificata, «Nome?» un nome incerto: "
    "usalo solo se la conversazione lo conferma, altrimenti scrivi «un partecipante». Attribuisci i contributi "
    "con questi nomi; scostati solo se la conversazione li contraddice in modo evidente (es. una "
    "persona viene chiamata per nome e risponde un'altra). I contributi di «?» includili solo se "
    "dal contenuto è chiaro chi parla.")
ATTRIBUZIONE_TESTO = "Se non è chiaro chi parla, non includere il contributo."


def voice_list(diar: dict, evid: dict, segments: list[dict], recorder: str = "") -> str:
    """Descrizione delle voci per il prompt `nomi`: tempo, foglio dei campioni, frasi d'esempio."""
    lines = []
    for v in diar["voci"]:
        if v.get("chi_registra"):
            sheet = ("**voce di chi registra** (dal microfono locale, nessun campione"
                     + (f"; chi registra è {recorder}" if recorder else "")
                     + ("; scelta incerta tra le voci del microfono"
                        if diar.get("microfono", {}).get("incerta") else "")
                     + (f"; ma {diar['microfono']['dubbio']}: se dalle frasi è chiaramente un altro, dai il suo nome"
                        if diar.get("microfono", {}).get("dubbio") else "") + ")")
        elif v.get("microfono"):
            sheet = ("**persona nella stanza di chi registra** (dal suo microfono, non è chi registra; "
                     "nessun campione)")
        elif v["secondi"] < diarize.MIN_VOICE:
            continue
        else:
            ev = evid.get(v["id"], {})
            boxed = [s for s in ev.get("campioni", []) if s.get("riquadro")]
            whole = [f"#{n} `voci_fogli/{s['file']}`" for n, s in enumerate(ev.get("campioni", []), 1)
                     if s.get("file")]
            parts = []
            if boxed:
                parts.append(f"foglio `voci_fogli/{ev['foglio']}` con {len(boxed)} campioni")
            if whole:
                parts.append("fotogrammi interi: " + ", ".join(whole))
            sheet = "; ".join(parts) or "nessun campione"
        own = [s for s, d in zip(segments, diar["segmenti"]) if d["voce"] == v["id"]]
        longest = sorted(own, key=lambda s: s["end"] - s["start"], reverse=True)[:4]
        frasi = "; ".join(f"«{s['text'][:160]}» ({frames.hms(s['start'])})"
                          for s in sorted(longest, key=lambda s: s["start"]))
        lines.append(f"- {v['id']}: {v['secondi'] / 60:.1f} min di parlato, {sheet}. Frasi: {frasi}")
    mic = diar.get("microfono", {})
    if lines and not_separate(mic):
        lines.append(f"\n**Attenzione**: nella registrazione la voce di chi registra"
                     f"{f' ({recorder})' if recorder else ''} non è separata e in Teams il suo riquadro non si evidenzia "
                     "mai: nei campioni può comparire evidenziato chi aveva parlato prima. Se dalle frasi una voce è "
                     "chiaramente sua, dalle il suo nome; se frasi e riquadri non concordano, certezza bassa.")
    return "\n".join(lines) or "(nessuna voce)"


def not_separate(mic: dict) -> bool:
    """La voce di chi registra è mescolata a quella degli altri: una sola traccia, o la seconda è una copia.
    Con due tracce vere e il microfono in silenzio, invece, chi registra non ha parlato."""
    return not mic.get("chi_registra") and not mic.get("usata") and (mic.get("tracce", 1) < 2 or bool(mic.get("motivo")))


NON_VISTO = "non si legge; è il nome scritto in «Chi registra», la sua presenza non è confermata"


def voices_and_names(job: Job, prof: Profile, video: Path, tr: dict, part: dict, context: str,
                     names: str, frame_list: str, recorder: str = "",
                     book: dict | None = None, voice: str = "", mine: bool = False) -> float | None:
    """Fasi voci e nomi. Scrive `persona` in ogni segmento di `tr`; restituisce la quota del
    parlato attribuita (None se le voci non si possono separare su questo PC). `voice`: il nome scritto in
    «Chi registra», con cui si salva la sua voce (`recorder` può essere completato dalla rubrica);
    `mine`: l'utente ha risposto che la registrazione è sua."""
    voice = voice or recorder
    if not diarize.available():
        job.log("Voci non separate: manca sherpa-onnx o il modello in models\\diarizzazione "
                "(attribuzione dal solo contenuto)")
        return None
    import numpy as np

    def lights():
        return job.step("riquadri.json", "Riquadri evidenziati nel video", lambda: diarize.scan_highlights(video))

    def do_voci():
        last = {"f": 0.0}

        def prog(f):
            job.progress(f)
            if f - last["f"] >= 0.25:
                last["f"] = f
                job.log(f"  impronte delle voci {f:.0%}")
        saved = diarize.load_print(voice) if recorder else None
        res, emb = diarize.diarize(video, tr["segments"], progress=prog, saved_print=saved, lights=lights)
        np.save(job.path("voci_impronte.npy"), emb)
        # i segmenti divisi ai cambi di voce sostituiscono quelli di Whisper: gli indici di
        # `voci.json` valgono per questi. Prima si salva la trascrizione, poi (job.step) le voci
        split = res.pop("trascrizione")
        if len(split) != len(tr["segments"]):
            job.log(f"  {len(tr['segments'])} frasi divise in {len(split)} ai cambi di voce")
        tr["segments"] = split
        job.save("trascrizione.json", tr)
        return res

    voci = job.step("voci.json", "Separazione delle voci", do_voci)
    big = [v for v in voci["voci"] if v["secondi"] >= diarize.MIN_VOICE]
    job.log(f"  {len(big)} voci: " + ", ".join(f"{v['id']} {v['secondi'] / 60:.1f} min" for v in big))
    mic = voci.get("microfono") or {}
    if mic.get("usata"):
        room = [v for v in voci["voci"] if v.get("microfono")]
        job.log(f"  traccia del microfono: {mic['quota']:.0%} del parlato, voci "
                + ", ".join(f"{v['id']} {v['secondi'] / 60:.1f} min {v['livello_db']:.0f} dB" for v in room)
                + (f"; in dubbio {mic['in_dubbio']:.0f} s" if mic.get("in_dubbio") else ""))
        job.log(f"  chi registra (traccia del microfono): {mic.get('chi_registra', '–')}, "
                f"{mic.get('scelta', '')}" + (" – INCERTO, controlla con «Correggi nomi»"
                                              if mic.get("incerta") else ""))
        if mic.get("motivo_traccia"):
            job.log(f"  {mic['motivo_traccia']}")
    elif mic.get("motivo"):
        job.log(f"  traccia del microfono: {mic['motivo']}")
    elif mic.get("da_impronta"):
        job.log(f"  una sola traccia audio: chi registra riconosciuto dalla sua voce ({mic['chi_registra']}, "
                f"impronta {mic['da_impronta']:.2f})")
    elif mic:
        job.log("  una sola traccia audio: chi registra non si distingue dagli altri "
                "(in OBS registra il microfono anche sulla traccia 2, vedi la guida)")
    riq = lights()
    seen = sum(bool(f["riquadri"]) for f in riq)
    if riq:
        job.log(f"  riquadri evidenziati in {seen} fotogrammi chiave su {len(riq)}"
                + (" (con l'immagine ingrandita)" if riq[0].get("zoom") else ""))
    if riq and seen / len(riq) < diarize.HIGHLIGHT_WARN:
        job.log("  ATTENZIONE: quasi nessun riquadro di chi parla riconosciuto nel video "
                "(Teams non a schermo, vista senza riquadri o colore del bordo diverso): "
                "chi è evidenziato lo cerca Claude nei fotogrammi interi, controlla con «Correggi nomi»")
    evid = job.step("evidenze.json", "Campioni delle voci",
                    lambda: diarize.evidence(video, voci, riq, job.path("voci_fogli")))

    def do_nomi():
        p = job.path("voci_impronte.npy")
        emb = np.load(p) if p.is_file() else np.zeros((0, 1), np.float32)
        shown = [x["nome"] for x in part["partecipanti"]]
        saved = diarize.load_print(voice) if recorder else None
        mic = voci.setdefault("microfono", {})
        mic["dubbio"] = diarize.recorder_doubt(voci, emb, recorder, shown, saved, mine)
        answer = ask(job, prof, "nomi", "nomi", {
            "contesto": context, "partecipanti": names, "video": part["descrizione_video"],
            "voci": voice_list(voci, evid, tr["segments"], recorder), "fotogrammi": frame_list,
            "rubrica": rub.testo(book or rub.VUOTA)},
            tools=["Read"])

        def resolve():
            return diarize.resolve_names(voci, emb, evid, answer, len(tr["segments"]), recorder, scan=riq)
        res = resolve()
        match = diarize.print_match(voci, emb, saved)
        if match < diarize.PRINT_ALONE and not mic["dubbio"]:
            mic["dubbio"] = diarize.same_name_elsewhere(voci, emb, res["voci"], recorder)
            res = resolve() if mic["dubbio"] else res
        # la voce si impara solo quando è provato che è la sua
        note = ""
        if recorder and mic.get("usata") and mic.get("chi_registra") and not mic.get("incerta") and not mic["dubbio"] \
                and (saved is None or match >= diarize.PRINT_ALONE):
            secs = next((v["secondi"] for v in voci["voci"] if v["id"] == mic["chi_registra"]), 0.0)
            vec = diarize.voice_print(voci, emb, mic["chi_registra"])
            if secs < diarize.PRINT_SECONDS:
                note = f"non aggiornata: solo {secs:.0f} s di voce (servono {diarize.PRINT_SECONDS:.0f} s)"
            elif vec is not None:
                note = f"aggiornata ({diarize.save_print(voice, vec, secs, call_id(video))} call)"
        return {**res, "risposta": answer, "dubbio_chi_registra": mic["dubbio"], "impronta": note}

    nomi = job.step("nomi.json", "Nomi delle voci", do_nomi)
    if nomi.get("impronta"):
        job.log(f"  impronta di {recorder} {nomi['impronta']}")
    if nomi.get("dubbio_chi_registra"):
        job.log(f"  chi registra INCERTO: {nomi['dubbio_chi_registra']}")
    for vid, info in nomi["voci"].items():
        if info["secondi"] >= diarize.MIN_VOICE or info.get("stanza"):
            acc = f", campioni concordi {info['accordo']:.0%}" if "accordo" in info else ""
            job.log(f"  {vid}: {info['nome'] or 'non identificata'} ({info['modo']}{acc}"
                    f"{', INCERTA' if info.get('incerta') else ''})")
    job.log(f"  parlato attribuito: {nomi['copertura']:.0%} · "
            + ", ".join(f"{n} {s / 60:.1f} min" for n, s in nomi["persone"].items()))
    unsure = nomi.get("incerti") or [False] * len(nomi["segmenti"])     # lavori fino alla 0.1.4
    # chi c'è in call: riquadri, voci e chi registra, così due persone con lo stesso nome si vedono
    labels = [p["nome"] for p in part["partecipanti"]] + [n for n in nomi["persone"] if n] + [recorder]
    full = {n: rub.completo(n, book, labels) for n in nomi["persone"] if n} if book else {}
    for n, f in full.items():
        if f != n:
            job.log(f"  {n}: dalla rubrica, {f}")
    for s, nome, inc in zip(tr["segments"], nomi["segmenti"], unsure):
        s["persona"] = full.get(nome, nome)
        s["persona_incerta"] = inc
    if job.has(CORREZIONI):
        return apply_corrections(job, tr["segments"], voci, job.load(CORREZIONI))
    return nomi["copertura"]


def apply_corrections(job: Job, segments: list[dict], voci: dict, corr: dict) -> float:
    """Nomi corretti a mano: `voci` {V1: nome} vale per tutti i segmenti della voce
    (anche se era mista); `persone` {vecchio: nuovo} rinomina ovunque. Nome vuoto = «?».
    Restituisce la nuova quota del parlato attribuita."""
    by_voice = corr.get("voci", {})
    rename = corr.get("persone", {})
    for s, d in zip(segments, voci["segmenti"]):
        if d["voce"] in by_voice:
            s["persona"] = by_voice[d["voce"]].strip()
            s["persona_incerta"] = False
        elif s["persona"] in rename:
            s["persona"] = rename[s["persona"]].strip()
    total = sum(s["end"] - s["start"] for s in segments) or 1.0
    covered = sum(s["end"] - s["start"] for s in segments if s["persona"])
    job.log(f"  nomi corretti a mano: {len(by_voice)} voci, {len(rename)} persone rinominate; "
            f"parlato attribuito {covered / total:.0%}")
    return round(covered / total, 3)


def ask(job: Job, prof: Profile, step: str, label: str, values: dict,
        tools: list[str] | None = None, timeout: int = 1800) -> dict:
    prompt = prof.prompt(step, **values)
    for attempt in (1, 2):
        try:
            res = claude.run(prompt, schema=prof.schema(step), system_prompt=prof.system(),
                             tools=tools, add_dirs=[job.work] if tools else None,
                             cwd=job.work, timeout=timeout)
            claude.log_model(job, res)
            if res.data is None:
                raise claude.ClaudeError("Claude non ha restituito il risultato strutturato.")
            job.log(f"  {label}: risposta di Claude in {(res.duration_ms or 0) / 1000:.0f} s")
            return res.data
        except claude.ClaudeLimitError:
            raise
        except claude.ClaudeError as exc:
            if attempt == 2:
                raise
            job.log(f"  {label}: {exc} – nuovo tentativo")


def run(video: Path, out_root: Path, nome: str | None = None, *, with_transcript: bool = False,
        max_shots: int = 12, block_minutes: float = 20, workers: int = 3,
        model: str | None = None, redo: str | None = None, recorder: str = "", rubrica: str = "",
        mine: bool = False, echo=print) -> list[Path]:
    video = Path(video).resolve()
    job = Job(Path(out_root) / (nome or default_name(video)), echo=echo, steps=STEPS)
    before = job.load(RECORD) if job.has(RECORD) else {}
    job.record(tipo="call", video=str(video), esito="in corso", aggiornato=now(),
               opzioni={"trascrizione": with_transcript, "max_schermate": max_shots,
                        "blocco_min": block_minutes, "chi_registra": recorder, "rubrica": rubrica,
                        "registrata_da_me": mine})

    def go():
        todo = asked(before, redo, STEPS)
        old = before.get("opzioni", {}).get("chi_registra")
        if old is not None and old.strip() != recorder.strip() and job.has("nomi.json"):
            job.log("«Chi registra» è cambiato: rifaccio nomi e report")
            job.record(cambiato="nomi")
            todo.append("nomi")
        step = min(todo, key=list(STEPS).index, default="")
        job.record(richiesto=redo or before.get("richiesto", ""))
        docs_free(before)
        prepare(job, video, step, before, STEPS)
        book = load_book(job, rubrica)
        return _run(job, video, with_transcript, max_shots, block_minutes, workers, model,
                    recorder.strip(), book, mine)
    return guarded(job, go)


def asked(before: dict, redo: str | None, steps: dict) -> list[str]:
    """Le fasi da cui rifare il lavoro, da `lavoro.json`: «Riprendi» non sa che cosa si era chiesto.

    `rifai`: cancellazione cominciata e interrotta, va finita per forza. `richiesto`: solo chiesto, e fermato
    prima di toccare i file (report aperto in Word): vale finché non si chiede altro. `cambiato`: lo impone
    un'opzione diversa (chi registra, tipo di lezione), qualunque cosa si chieda dopo."""
    return [s for s in (before.get("rifai"), redo or before.get("richiesto"), before.get("cambiato")) if s in steps]


def prepare(job: Job, video: Path, redo: str | None, before: dict, steps: dict) -> None:
    """Prima di riusare le fasi già fatte: «Rifai» (anche uno interrotto a metà), un'altra registrazione
    nella stessa cartella, o lo stesso file diventato più lungo (era ancora in corso)."""
    first = next(iter(steps))
    if redo in steps:
        reset_from(job, redo, steps)
        if redo == first:
            return
    if not job.has("trascrizione.json"):
        return
    size = job.load("ingresso.json").get("dimensione") if job.has("ingresso.json") else None
    if size is not None and size != video.stat().st_size:
        job.log("Il file della registrazione è cambiato dall'ultima volta: rifaccio tutto")
        reset_from(job, first, steps)


def load_book(job: Job, name: str) -> dict:
    """Rubrica scelta (nome, o percorso di un file .json). Vale quella aggiornata su questo PC; se non
    c'è più, o il lavoro viene da un altro PC, la copia salvata nel lavoro."""
    saved = rub.pulita(job.load(RUBRICA)) if job.has(RUBRICA) else dict(rub.VUOTA)
    book = dict(rub.VUOTA)
    if name:
        p = Path(name)
        book = rub.leggi(p) if p.suffix.lower() == ".json" and p.is_file() else rub.carica(name)
        shown = p.stem if p.suffix.lower() == ".json" else name
        if not (book["persone"] or book["sigle"]) and (saved["persone"] or saved["sigle"]):
            book = saved
            job.log(f"Rubrica «{shown}» non trovata: uso la copia salvata nel lavoro")
        elif not (book["persone"] or book["sigle"]):
            job.log(f"ATTENZIONE: la rubrica «{shown}» è vuota, non esiste o non si legge: il report si fa senza")
        job.log(f"Rubrica «{shown}»: {len(book['persone'])} persone, {len(book['sigle'])} sigle")
    if book != saved and job.has("nomi.json"):
        # nomi vecchi e nuovi nello stesso report: si riparte dai nomi (le correzioni a mano restano)
        job.log("La rubrica è cambiata: rifaccio nomi e report")
        reset_from(job, "nomi")
    if book["persone"] or book["sigle"]:
        job.save(RUBRICA, book)
    else:
        job.path(RUBRICA).unlink(missing_ok=True)
    return book


def log_setup(job: Job) -> None:
    """Versione di Vox e GPU in testa al log e in `lavoro.json`: due lavori della stessa call fatti
    su PC diversi si confrontano solo sapendo con che cosa sono stati fatti."""
    gpu = env_check.gpu_name()
    job.log(f"Ingeniotec Vox {__version__} · GPU {gpu or 'non letta'}")
    job.record(versione=__version__, gpu=gpu)


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def guarded(job: Job, fn) -> list[Path]:
    """Esegue il lavoro e ne scrive l'esito in `lavoro.json` (completato, interrotto, errore)."""
    try:
        files = fn()
    except PermissionError as exc:      # documento aperto in Word mentre lo si riscrive
        job.record(esito="errore", messaggio=str(FileAperto(exc.filename2 or exc.filename or "Un file")), aggiornato=now())
        job.log(f"ERRORE: {type(exc).__name__}: {exc}")
        raise FileAperto(exc.filename2 or exc.filename or "Un file") from exc
    except claude.ClaudeLimitError as exc:
        job.record(esito="limite", messaggio=str(exc), aggiornato=now())
        raise
    except KeyboardInterrupt:
        job.record(esito="interrotto", messaggio="Annullato dall'utente.", aggiornato=now())
        raise
    except BaseException as exc:
        job.log(f"ERRORE: {type(exc).__name__}: {exc}")
        job.log_detail(traceback.format_exc())
        job.record(esito="errore", messaggio=f"{exc}", aggiornato=now())
        raise
    job.record(esito="completato", messaggio="", aggiornato=now(),
               file=[str(Path(f).resolve()) for f in files])
    return files


def retire_old(job: Job, new: list[Path]) -> None:
    """Documenti di un giro precedente con un altro nome (Claude ha cambiato il titolo):
    spostati in `_lavoro/versioni_precedenti` perché non restino accanto ai nuovi."""
    old = job.load(RECORD).get("file", []) if job.has(RECORD) else []
    keep = {Path(n).resolve() for p in new for n in (p, Path(p).with_suffix(".pdf"))}
    for f in map(Path, old):
        if f.is_file() and f.resolve() not in keep and f.resolve().parent == job.out.resolve():
            dst = job.path("versioni_precedenti") / f.name
            dst.parent.mkdir(exist_ok=True)
            f.replace(dst)
            job.log(f"  {f.name}: nome cambiato, versione precedente in _lavoro/versioni_precedenti")


SENZA_VIDEO = {"titolo_finestra": "", "piattaforma": "", "partecipanti": [],
               "descrizione_video": "La registrazione contiene solo l'audio: non c'è nessuna immagine."}


def check_input(job: Job, video: Path) -> dict:
    """Controllo del file (`ingresso.json`): risoluzione, tracce, avvisi."""
    res = job.step("ingresso.json", "Controllo della registrazione", lambda: ingresso.probe(video))
    v = res["video"]
    job.log(f"  {f'video {v['larghezza']}×{v['altezza']}' if v else 'solo audio'}, "
            f"{res['tracce_audio']} tracce audio")
    for a in res["avvisi"]:
        job.log(f"  ATTENZIONE: {a}")
    return res


def log_audio(job: Job, tr: dict) -> None:
    a = tr.get("audio")
    if not a:
        return
    if a.get("sommate"):
        job.log("  le tracce audio contengono voci diverse: unite per la trascrizione")
    elif a.get("traccia", 1) != 1:
        job.log(f"  audio completo sulla traccia {a['traccia']}")
    for w in ingresso.audio_warnings(a):
        job.log(f"  ATTENZIONE: {w}")


def _run(job: Job, video: Path, with_transcript: bool, max_shots: int, block_minutes: float,
         workers: int, model: str | None, recorder: str = "", book: dict = rub.VUOTA,
         mine: bool = False) -> list[Path]:
    log_setup(job)
    job.log(f"Report di call da {video}")
    meta = call_meta(video)
    prof = Profile("call_report")

    # 1. trascrizione
    state = {"last": 0.0}

    def progress(f):
        job.progress(f)
        if f - state["last"] >= 0.1:
            state["last"] = f
            job.log(f"  trascrizione {f:.0%}")

    entry = check_input(job, video)
    tr = job.step("trascrizione.json", "Trascrizione",
                  lambda: transcribe.transcribe(video, model=model, progress=progress))
    log_audio(job, tr)
    meta["durata"] = tr["duration"]
    if not tr["segments"]:
        raise ingresso.RegistrazioneError(ingresso.NO_SPEECH)

    # 2. fotogrammi candidati e fogli di anteprima
    fr = job.step("fotogrammi.json", "Fotogrammi candidati",
                  lambda: frames.candidates(video, job.path("fotogrammi")))
    sheets = job.step("fogli.json", "Fogli di anteprima",
                      lambda: frames.contact_sheets(fr, job.path("fotogrammi"), job.path("fogli")))
    frame_list = frames.listing(fr, sheets)
    n_screens = max((f.get("schermo", 1) for f in fr), default=1)
    if n_screens > 1:
        job.log(f"  registrazione con {n_screens} schermi affiancati: "
                + ", ".join(f"schermo {k} {sum(f.get('schermo') == k for f in fr)} fotogrammi"
                            for k in range(1, n_screens + 1)))

    # 3. partecipanti dai riquadri con i nomi
    part = job.step("partecipanti.json", "Partecipanti dai fotogrammi",
                    lambda: read_people(job, prof, frame_list) if fr else dict(SENZA_VIDEO))
    meta["piattaforma"] = part["piattaforma"].split("(")[0].strip(" ,;.")[:40]     # a volte aggiunge una spiegazione
    shown = [p["nome"] for p in part["partecipanti"]]
    labels = shown + [recorder]
    typed, recorder = recorder, rub.completo(recorder, book, labels)
    people = list(dict.fromkeys(rub.completo(n, book, labels) for n in shown))
    if recorder and recorder.casefold() not in {n.casefold() for n in people}:
        people.append(recorder)
    names = ", ".join(people) or "non rilevati"
    # con ciò che si è visto nei riquadri (logo, sfondo): da lì può venire l'azienda
    notes = {rub.completo(p["nome"], book, labels): p["note"] for p in part["partecipanti"] if p["note"].strip()}
    if recorder and not partecipanti.presente(recorder, shown):
        notes[recorder] = NON_VISTO
    names_notes = "; ".join(n + (f" [nel video: {notes[n]}]" if n in notes else "") for n in people) or names
    book_text = rub.testo(book)
    context = (f"registrazione «{video.name}» del {meta['data']}" + (f" ore {meta['ora']}" if meta["ora"] else "")
               + (f" ({meta['nota_data']})" if meta["nota_data"] else "") + ", durata "
               f"{call_report.duration_text(meta['durata'])}, {part['piattaforma'] or 'piattaforma non nota'}"
               + (f", finestra «{part['titolo_finestra']}»" if part["titolo_finestra"] else ""))

    # 4. voci e nomi (chi parla in ogni segmento)
    copertura = voices_and_names(job, prof, video, tr, part, context, names, frame_list, recorder, book,
                                 voice=typed, mine=mine)
    if any(s.get("persona") == recorder and not s.get("persona_incerta") for s in tr["segments"]):
        names_notes = names_notes.replace(f" [nel video: {NON_VISTO}]", "")
    attribuzione = ATTRIBUZIONE_TESTO if copertura is None else ATTRIBUZIONE_VOCI
    # chi parla con un nome sicuro è presente anche se non era nell'elenco letto dai riquadri
    late = [n for n in dict.fromkeys(s.get("persona", "") for s in tr["segments"] if not s.get("persona_incerta"))
            if n and n.casefold() not in {p.casefold() for p in people}]
    if late:
        people += late
        names = ", ".join(people)
        names_notes = "; ".join(x for x in (names_notes if len(people) > len(late) else "", *late) if x)

    # 5. estratto di ogni blocco (in parallelo, checkpoint per blocco)
    blocks = split_blocks(tr["segments"], block_minutes * 60)
    job.log(f"Analisi della trascrizione in {len(blocks)} parti …")

    def do_block(i: int) -> dict:
        seg = blocks[i]
        return job.step(f"blocchi/blocco_{i + 1:02d}.json", f"Parte {i + 1}/{len(blocks)}",
                        lambda: ask(job, prof, "blocco", f"parte {i + 1}", {
                            "contesto": context, "partecipanti": names, "rubrica": book_text,
                            "attribuzione": attribuzione, "n": i + 1, "tot": len(blocks),
                            "inizio": frames.hms(seg[0]["start"]), "fine": frames.hms(seg[-1]["end"]),
                            "trascrizione": transcript_text(seg)}))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        extracts = list(pool.map(do_block, range(len(blocks))))

    # 6. report finale
    blocchi_json = "\n\n".join(f"### Parte {i + 1}\n" + json.dumps(e, ensure_ascii=False)
                               for i, e in enumerate(extracts))
    rep = job.step("report.json", "Composizione del report",
                   lambda: ask(job, prof, "report", "report", {
                       "contesto": context, "partecipanti": names_notes, "rubrica": book_text,
                       "video": part["descrizione_video"], "tot": len(blocks),
                       "blocchi": blocchi_json}))
    # nome, ruolo e azienda della rubrica valgono più di quelli dedotti, ma i nomi corretti a mano no
    fixed = job.load(CORREZIONI) if job.has(CORREZIONI) else {}
    manual = {n.strip() for n in [*fixed.get("voci", {}).values(), *fixed.get("persone", {}).values()] if n.strip()}
    for n in rub.cautela(rep, book, [*labels, *manual, *people], " ".join(s["text"] for s in tr["segments"])):
        job.log(f"  «{n}» è solo in rubrica: nel report resta la parte del nome vista o detta in call")
    known = set()
    for p in rep["partecipanti"]:
        who = rub.trova(p["nome"], book, [*labels, *(x["nome"] for x in rep["partecipanti"])])
        if who and (p["nome"] not in manual or who["nome"] == p["nome"]):
            p["nome"], p["ruolo"] = who["nome"], rub.ruolo(who) or p["ruolo"]
            known.add(p["nome"])

    # 6b. ogni affermazione riletta sulla trascrizione
    alone = ""
    who_doubt = ""
    if job.has("voci.json") and job.has("nomi.json"):
        mic, found = job.load("voci.json").get("microfono", {}), job.load("nomi.json")
        if "meet" not in meta["piattaforma"].lower() and fr and not job.has(CORREZIONI):
            if not_separate(mic):
                alone = "una sola traccia audio" if mic.get("tracce", 1) < 2 else "la traccia 2 non è il solo microfono"
            elif not mic.get("chi_registra") and any(v.get("riquadro_raro") for v in found["voci"].values()):
                # traccia del microfono muta, ma c'è una voce mentre la quale non si accende nessun riquadro
                alone = "la traccia del microfono è vuota"
        if mic.get("chi_registra") not in fixed.get("voci", {}):
            who_doubt = found.get("dubbio_chi_registra", "")
    # nomi letti in modo diverso dalle varie letture, se non li conferma la rubrica o una correzione a mano
    keys = {partecipanti.chiave(x) for n in part.get("dubbi", []) for x in (n, rub.completo(n, book, labels))}
    sure = {partecipanti.chiave(n) for n in (*known, *manual, recorder)}
    doubt = [p["nome"] for p in rep["partecipanti"] if partecipanti.chiave(p["nome"]) in keys - sure]
    affid = affidabilita.valuta(entry, tr, copertura, non_separata=alone, nomi_dubbi=doubt, chi_registra=who_doubt)
    rep = check_report(job, prof, rep, tr, context, names_notes, book, affid, known)
    job.log(f"  affidabilità {affidabilita.testo(affid)}")
    job.record(affidabilita=affid)

    # 7. schermate
    arg_list = "\n".join(f"- {a['titolo']} ({a['inizio']}–{a['fine']})" for a in rep["argomenti"])
    sel = job.step("schermate.json", "Scelta delle schermate",
                   lambda: ask(job, prof, "schermate", "schermate", {
                       "contesto": context, "argomenti": arg_list,
                       "fotogrammi": frame_list, "max": max_shots}, tools=["Read"])
                   if fr else {"schermate": []})
    by_id = {f["id"]: f for f in fr}
    shots = []
    for s in sel["schermate"][:max_shots]:
        f = by_id.get(s["id"])
        if not f:
            job.log(f"  schermata {s['id']} sconosciuta: ignorata")
            continue
        dst = frames.crop(job.path("fotogrammi") / f["file"], job.path("schermate") / f"{f['id']}.jpg",
                          s["ritaglio"])
        shots.append({**s, "t": f["t"], "path": dst})

    # 8. documenti e PDF
    base = job.out / nome_file(rep["titolo"], meta)
    allegato = base.with_name(base.name + " - Allegato.docx")
    report = base.with_name(base.name + " - Report.docx")
    job.phase("documenti")
    retire_old(job, [report, allegato])
    job.log("Composizione dei documenti …")
    meta["affidabilita"] = affidabilita.testo(affid)
    meta["poco_chiari"] = unclear_ranges(tr["segments"])
    call_report.build_report(rep, meta, report, allegato.with_suffix(".pdf").name)
    call_report.build_allegato(rep, meta, shots, allegato, tr if with_transcript else None,
                               copertura=copertura)
    job.phase("pdf")
    job.log("Esportazione PDF con Word …")
    pdfs = pdf.export([report, allegato])
    for p in pdfs:
        n = pdf.page_count(p)
        pdf.contact_sheet(p, job.path(f"controllo_{p.stem}.png"))
        job.log(f"  {p.name}: {n} pagine")
    job.log(f"Fatto. Documenti in {job.out}")
    return [report, allegato, *pdfs]


def read_people(job: Job, prof: Profile, frame_list: str) -> dict:
    """Partecipanti dai fotogrammi, con due letture indipendenti e altre due al massimo se non concordano: un cognome
    letto male in un riquadro piccolo uscirebbe nel report come certo (`core/partecipanti.py`). Copre anche
    il caso in cui Claude descrive i riquadri ma lascia vuoto l'elenco."""
    def read(k: int) -> dict:
        return ask(job, prof, "partecipanti", f"partecipanti, lettura {k}", {"fotogrammi": frame_list}, tools=["Read"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        reads = list(pool.map(read, (1, 2)))

    people, doubt = partecipanti.unisci([r["partecipanti"] for r in reads])
    seen = any(r["piattaforma"].strip() or r["partecipanti"] for r in reads)       # si vede una riunione
    while seen and len(reads) < 4 and (doubt or not people):
        job.log("  le letture dei nomi non bastano o non coincidono: un'altra")
        reads.append(read(len(reads) + 1))
        people, doubt = partecipanti.unisci([r["partecipanti"] for r in reads])
    if doubt:
        empty = sum(not r["partecipanti"] for r in reads)
        job.log(f"  {len(doubt)} nomi letti con poca sicurezza" + (f" ({empty} letture vuote su {len(reads)})" if empty else ""))
    base = max(reads, key=lambda r: len(r["partecipanti"]))
    return {**base, "partecipanti": people, "dubbi": doubt}


def check_report(job: Job, prof: Profile, rep: dict, tr: dict, context: str, names: str, book: dict,
                 affid: dict, known: set) -> dict:
    """Fase `verifica`: Claude rilegge ogni affermazione sulla trascrizione intera. Se la richiesta non
    riesce il report esce lo stesso, ma la riga «Affidabilità» dice che non è stato riletto."""
    text = transcript_text(tr["segments"])
    items = {k: v for k, v in verifica.elenco(rep).items()
             if not (k[0] == "R" and (rep["partecipanti"][int(k[1:]) - 1]["nome"] in known or "(" not in v))}
    if not job.has("verifica.json"):        # i titoli degli argomenti possono cambiare: schermate da riscegliere
        for item in STEPS["schermate"]:
            _remove(job.path(item))

    spoken = re.sub(r"[\W_]+", "", verifica._plain(" ".join(s["text"] for s in tr["segments"])))

    def line(k: str, v: str) -> str:
        codes = [c for c in sorted(verifica.codici(re.sub(r"\d+:\d\d:\d\d", " ", v))) if c not in spoken]
        odd = verifica.non_dette(v, tr["segments"])
        point = verifica.indicato(v, tr["segments"])
        return (f"- [{k}] {v}" + (f" [non detto vicino a questo minuto: {', '.join(odd)}]" if odd else "")
                + (f" [a {point} chi parla indica lo schermo senza dire quale area]" if point else "")
                + (f" [sigla mai detta così: {', '.join(c.upper() for c in codes)}]" if codes else ""))
    try:
        res = job.step("verifica.json", "Verifica del report sulla trascrizione",
                       lambda: ask(job, prof, "verifica", "verifica", {
                           "contesto": context, "partecipanti": names, "rubrica": rub.testo(book),
                           "affermazioni": "\n".join(line(k, v) for k, v in items.items()),
                           "trascrizione": text}))
    except claude.ClaudeLimitError:
        raise
    except claude.ClaudeError as exc:
        job.log(f"  ATTENZIONE: verifica non riuscita ({exc}): il report non è stato riletto")
        affid["motivi"].append("il report non è stato riletto sulla trascrizione (richiesta non riuscita)")
        if affid["livello"] == affidabilita.ALTA:
            affid["livello"] = affidabilita.MEDIA
        job.record(verifica_mancante=True)      # la finestra lascia «Riprendi»
        return rep
    job.record(verifica_mancante=False)
    new, done = verifica.applica(rep, res, text, tr.get("duration"))
    fixed = sum(d["esito"] == "correggere" for d in done)
    count = {k: sum(d["esito"] == k for d in done) for k in ("da_verificare", "tolto", "ignorata")}
    job.log(f"  {len(items)} affermazioni rilette: {fixed} corrette, {count['da_verificare']} da verificare"
            + (f", {count['tolto']} interventi tolti" if count["tolto"] else "")
            + (f", {count['ignorata']} indicazioni non valide ignorate" if count["ignorata"] else ""))
    # il dettaglio sta solo in report_verificato.json: il log può finire in una segnalazione pubblica
    marked = verifica.da_verificare(new)
    if any(marked):
        affid["da_verificare"] = list(marked)
    job.save("report_verificato.json", {"report": new, "modifiche": done})
    return new


def unclear_ranges(segments: list[dict], n: int = 10) -> list[str]:
    """I tratti più lunghi che si capiscono male, da riascoltare: «0:12:30–0:13:05»."""
    runs: list[list[float]] = []
    for s in segments:
        if not s.get("incerto"):
            continue
        if runs and s["start"] - runs[-1][1] < 15:
            runs[-1][1] = s["end"]
        else:
            runs.append([s["start"], s["end"]])
    top = sorted(sorted(runs, key=lambda r: r[1] - r[0], reverse=True)[:n])
    return [f"{frames.hms(a)}–{frames.hms(b)}" for a, b in top if b - a >= 3]


def nome_file(titolo: str, meta: dict) -> str:
    clean = re.sub(r'[<>:"/\\|?*]+', " ", titolo)
    clean = re.sub(r"\s+", " ", clean).strip()[:80]
    # una data che può essere quella dello scaricamento non va nel nome del documento
    return clean if meta.get("nota_data", "").startswith("da verificare") else f"{meta['iso']} {clean}"
