"""Riprendere, rifare e cambiare idea: i checkpoint restano sempre coerenti tra loro (0.1.5).

    .venv\\Scripts\\python tests\\test_lavori.py

Trascrizione, Claude e Word sono finti: nessuna richiesta, nessun uso della GPU.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="vox_lavori_"))
os.environ["LOCALAPPDATA"] = str(TMP / "dati")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from ingeniotec_vox import pipeline_call as pc  # noqa: E402
from ingeniotec_vox.core import claude, diarize, ingresso, rubrica as rub  # noqa: E402

CALLS: list[str] = []
FAIL: set[str] = set()


def segs(n: int) -> list[dict]:
    return [{"start": k * 5.0, "end": k * 5.0 + 5, "text": f"frase {k} con dodici quadri", "logprob": -0.1}
            for k in range(n)]


N = {"frasi": 6}


def fake_transcribe(video, **_):
    CALLS.append("trascrizione")
    s = segs(N["frasi"])
    return {"segments": s, "duration": len(s) * 5.0, "language": "it", "language_probability": 1.0}


def fake_diarize(video, segments, **_):
    CALLS.append("voci")
    pezzi = [[s["start"], s["end"], "V1" if k % 2 else "V2", k] for k, s in enumerate(segments)]
    return ({"voci": [{"id": v, "secondi": 60} for v in ("V1", "V2")], "microfono": {}, "pezzi": pezzi,
             "segmenti": [{"voce": p[2]} for p in pezzi], "trascrizione": segments}, np.eye(len(segments), 8))


def report(names) -> dict:
    return {"titolo": "Prova", "oggetto": "Quadri", "partecipanti": [{"nome": n, "ruolo": ""} for n in names],
            "sintesi": ["Si parla di quadri."], "decisioni": [], "azioni": [], "punti_aperti": [],
            "argomenti": [{"titolo": "Quadri", "inizio": "0:00:00", "fine": "0:00:30", "sintesi": "Quadri.",
                           "punti": []}], "interventi": [], "termini": []}


def fake_ask(job, prof, step, label, values, **_):
    CALLS.append(step)
    if step in FAIL:
        raise claude.ClaudeError("rete assente")
    if step == "nomi":
        return {"voci": [{"voce": "V1", "nome": "Rossi Mario", "certezza": "alta", "motivo": "", "campioni": []},
                         {"voce": "V2", "nome": "Persona B", "certezza": "alta", "motivo": "", "campioni": []}]}
    if step == "blocco":
        return {"riassunto": values["trascrizione"]}
    if step == "report":
        text = values["blocchi"]
        return report([n for n in ("Mario Rossi", "Rossi Mario", "Persona B", "Persona C") if n in text])
    return {"modifiche": []}


pc.transcribe.transcribe = fake_transcribe
diarize.diarize = fake_diarize
diarize.available = lambda: True
diarize.scan_highlights = lambda v: []
diarize.save_print = lambda *_: 0
pc.ask = fake_ask
pc.log_setup = lambda job: None
ingresso.probe = lambda v: {"durata": 30.0, "dimensione": v.stat().st_size, "tracce_audio": 1, "video": None,
                            "avvisi": []}
pc.frames.candidates = lambda *a, **k: []
pc.frames.contact_sheets = lambda *a, **k: []
pc.pdf.export = lambda docs: [Path(d).with_suffix(".pdf") for d in docs]
pc.pdf.page_count = lambda p: 1
pc.pdf.contact_sheet = lambda *a: None


def job(name: str, **kw):
    v = TMP / f"{name}.mkv"
    if not v.exists():
        v.write_bytes(b"x" * 100)
    CALLS.clear()
    pc.run(v, TMP / "out", name, echo=lambda *_: None, **kw)
    return TMP / "out" / name / "_lavoro"


def read(w: Path, name: str):
    return json.loads((w / name).read_text("utf-8"))


def aligned(w: Path) -> bool:
    n = len(read(w, "trascrizione.json")["segments"])
    return n == len(read(w, "voci.json")["segmenti"]) == len(read(w, "nomi.json")["segmenti"])


def test_ripresa_senza_rifare_nulla() -> None:
    job("a")
    assert CALLS == ["trascrizione", "voci", "nomi", "blocco", "report", "verifica"], CALLS
    w = job("a")
    assert CALLS == [] and aligned(w)


def test_rifai_interrotto_da_un_file_aperto() -> None:
    w = job("b")
    N["frasi"] = 9
    (w / "fotogrammi").mkdir(exist_ok=True)
    held = open(w / "fotogrammi" / "f001.jpg", "wb")
    try:
        job("b", redo="trascrizione")
        raise AssertionError("nessun errore")
    except pc.FileAperto as exc:
        assert "chiudilo" in str(exc)
    finally:
        held.close()
    assert read(w, "lavoro.json")["esito"] == "errore" and aligned_or_missing(w)
    w = job("b")            # «Riprendi» finisce la cancellazione cominciata
    N["frasi"] = 6
    assert CALLS[0] == "trascrizione" and aligned(w) and len(read(w, "voci.json")["segmenti"]) == 9


def aligned_or_missing(w: Path) -> bool:
    return not (w / "voci.json").exists() or aligned(w)


def test_report_aperto_in_word() -> None:
    """Si scopre subito, prima di rifare blocchi e report."""
    w = job("i")
    doc = next((w.parent).glob("*Report.docx"))
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    h = k.CreateFileW(str(doc), 0x80000000, 1, None, 3, 0x80, None)     # aperto come fa Word: altri solo in lettura
    try:
        job("i", redo="blocchi")
        raise AssertionError("nessun errore")
    except pc.FileAperto as exc:
        assert "Report.docx" in str(exc) and CALLS == [], CALLS
    finally:
        k.CloseHandle(wintypes.HANDLE(h))
    assert read(w, "lavoro.json")["richiesto"] == "blocchi"
    job("i")                                # «Riprendi», senza dire che cosa rifare
    assert CALLS == ["blocco", "report", "verifica"], CALLS
    job("i")
    assert CALLS == [], "fatto una volta, non si ripete"


def test_nuova_richiesta_dopo_un_rifai_bloccato() -> None:
    """«Rifai da capo» fermato dal report aperto, poi «Correggi nomi»: vale l'ultima richiesta, e i nomi
    corretti a mano non si perdono."""
    w = job("k")
    rec = read(w, "lavoro.json")
    (w / "lavoro.json").write_text(json.dumps({**rec, "richiesto": "trascrizione"}), "utf-8")
    (w / pc.CORREZIONI).write_text(json.dumps({"voci": {"V1": "Persona C"}}), "utf-8")
    job("k", redo="blocchi")
    assert CALLS == ["blocco", "report", "verifica"] and (w / pc.CORREZIONI).exists(), CALLS
    (w / "lavoro.json").write_text(json.dumps({**rec, "rifai": "trascrizione"}), "utf-8")
    job("k", redo="blocchi")
    assert CALLS[0] == "trascrizione", "cancellazione già cominciata: si finisce"
    (w / "lavoro.json").write_text(json.dumps({**rec, "cambiato": "nomi"}), "utf-8")
    job("k", redo="blocchi")
    assert CALLS == ["nomi", "blocco", "report", "verifica"], "chi registra cambiato: vale comunque"


def test_chi_registra_cambiato() -> None:
    job("j", recorder="Persona R")
    job("j", recorder="Persona S")
    assert CALLS == ["nomi", "blocco", "report", "verifica"], CALLS


def test_file_cresciuto_dopo_il_primo_giro() -> None:
    job("c")
    (TMP / "c.mkv").write_bytes(b"x" * 200)
    job("c")
    assert CALLS[0] == "trascrizione"


def test_rubrica_cambiata() -> None:
    rub.salva("Prova", {"persone": [{"nome": "Mario Rossi", "azienda": "Azienda X"}]})
    w = job("d", rubrica="Prova")
    who = read(w, "report_verificato.json")["report"]["partecipanti"]
    assert {"nome": "Mario Rossi", "ruolo": "Azienda X"} in who, who
    job("d", rubrica="Prova")
    assert CALLS == [], "stessa rubrica: niente da rifare"
    rub.salva("Prova", {"persone": [{"nome": "Mario Rossi", "azienda": "Azienda Y"}]})
    job("d", rubrica="Prova")
    assert CALLS == ["nomi", "blocco", "report", "verifica"], CALLS
    rub.elimina("Prova")
    job("d", rubrica="Prova")
    assert CALLS == [] and (w / "rubrica.json").exists(), "rubrica eliminata: vale la copia"
    job("d")
    assert CALLS == ["nomi", "blocco", "report", "verifica"] and not (w / "rubrica.json").exists()


def test_nome_corretto_a_mano_non_si_tocca() -> None:
    rub.salva("Lunga", {"persone": [{"nome": "Persona Lunga C", "azienda": "Azienda X"}]})
    w = job("e", rubrica="Lunga")
    (w / pc.CORREZIONI).write_text(json.dumps({"voci": {"V1": "Persona C"}}), "utf-8")
    w = job("e", rubrica="Lunga", redo="blocchi")
    who = read(w, "report_verificato.json")["report"]["partecipanti"]
    assert {"nome": "Persona C", "ruolo": ""} in who, who


def test_verifica_non_riuscita_si_riprova() -> None:
    FAIL.add("verifica")
    w = job("f")
    rec = read(w, "lavoro.json")
    assert rec["esito"] == "completato" and rec["verifica_mancante"], rec
    assert rec["affidabilita"]["livello"] == "Media"
    FAIL.clear()
    job("f")
    assert CALLS == ["verifica"] and not read(w, "lavoro.json")["verifica_mancante"]


def test_nel_log_niente_testo_del_report() -> None:
    old = fake_ask

    def ask(job_, prof, step, label, values, **k):
        if step == "verifica":
            return {"modifiche": [{"codice": "S1", "esito": "da_verificare", "testo": "", "chi": "", "quando": "",
                                   "min": "", "citazione": "", "motivo": "frase riservata"}]}
        return old(job_, prof, step, label, values, **k)
    pc.ask = ask
    try:
        w = job("g")
    finally:
        pc.ask = old
    log = (w / "vox.log").read_text("utf-8")
    assert "Si parla di quadri" not in log and "riservata" not in log
    assert "1 da verificare" in log
    assert "«da verificare»: 1 in questo report" in log, "la riga «Affidabilità» lo dice"


def test_letture_dei_nomi() -> None:
    from ingeniotec_vox.core.jobs import Job
    answers = []

    def ask(job_, prof, step, label, values, **k):
        return {"piattaforma": "Microsoft Teams", "titolo_finestra": "", "descrizione_video": "",
                "partecipanti": [{"nome": n, "note": ""} for n in answers.pop(0)]}
    j, old = Job(TMP / "letture", echo=lambda *_: None), pc.ask
    pc.ask = ask
    try:
        good, bad = ["Anna Verdi", "Carlo Rossi"], ["Anna Verdi", "Carlo Bossi"]
        for reads, people, doubt in (([good, good], good, []), ([good, [], good], good, []),
                                     ([good, bad, good], good, []), ([[], [], [], []], [], []),
                                     ([good, ["Anna Verdi"], good], good, []),
                                     ([good, [], [], []], good, good)):
            answers[:] = [list(x) for x in reads]
            res = pc.read_people(j, None, "")
            assert ([p["nome"] for p in res["partecipanti"]], res["dubbi"]) == (people, doubt), (reads, res)
            assert not answers, "tante letture quante servono"
    finally:
        pc.ask = old


def test_nessuno_parla() -> None:
    N["frasi"] = 0
    try:
        job("h")
        raise AssertionError("nessun errore")
    except ingresso.RegistrazioneError as exc:
        assert "parlare" in str(exc)
    finally:
        N["frasi"] = 6


if __name__ == "__main__":
    try:
        for name, fn in list(globals().items()):
            if name.startswith("test_"):
                fn()
                print("ok ", name, flush=True)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
