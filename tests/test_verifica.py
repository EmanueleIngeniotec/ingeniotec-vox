"""Applicazione della verifica del report e rubrica (0.1.5).

    .venv\\Scripts\\python tests\\test_verifica.py
"""

import copy
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingeniotec_vox.core import rubrica as rub, verifica  # noqa: E402

REP = {
    "titolo": "Prova", "oggetto": "Impianto elettrico",
    "partecipanti": [{"nome": "Persona A", "ruolo": "progettista, Azienda X"}, {"nome": "Persona B", "ruolo": ""}],
    "sintesi": ["Si sostituiscono dieci macchine."],
    "decisioni": [{"testo": "Cavi da 16 mm²", "min": "0:01:00"}, {"testo": "Due quadri", "min": "0:02:00"}],
    "azioni": [{"chi": "Persona A", "cosa": "Inviare la planimetria", "quando": "venerdì", "min": "0:03:00"}],
    "punti_aperti": [{"testo": "Manca la potenza", "min": "0:04:00"}],
    "argomenti": [{"titolo": "Cavi", "inizio": "0:00:00", "fine": "0:05:00", "sintesi": "Si parla di cavi.",
                   "punti": ["Sezione 16", "Posa interrata"]}],
    "interventi": [{"persona": "Persona A", "contributi": [{"testo": "Propone 16", "min": "0:01:00"},
                                                           {"testo": "Chiede i tempi", "min": "0:02:00"}]}],
    "termini": [{"termine": "ABC", "significato": "Azienda Di Prova"}],
}
TR = """[0:01:00] Persona A: allora per i cavi mettiamo il venticinque, non il sedici, va bene?
[0:03:00] Persona B: la planimetria la mando io entro giovedì prossimo
[0:05:00] Persona A: le macchine da sostituire sono dodici, le vecchie si tolgono"""


def ch(codice, esito="correggere", **k):
    return {"codice": codice, "esito": esito, "testo": "", "chi": "", "quando": "", "min": "", "citazione": "",
            "motivo": "", **k}


def run(*changes):
    before = copy.deepcopy(REP)
    out = verifica.applica(REP, {"modifiche": list(changes)}, TR)
    assert REP == before, "il report di partenza non si tocca"
    return out


def test_elenco_completo() -> None:
    codes = verifica.elenco(REP)
    assert set(codes) == {"O1", "S1", "D1", "D2", "Z1", "P1", "A1", "A1.1", "A1.2", "I1.1", "I1.2", "R1", "R2",
                          "T1"}, sorted(codes)


def test_correzione_con_citazione_vera() -> None:
    r, done = run(ch("D1", testo="Cavi da 25 mm²", citazione="per i cavi mettiamo il venticinque, non il sedici"))
    assert r["decisioni"][0]["testo"] == "Cavi da 25 mm²" and done[0]["esito"] == "correggere"


def test_correzione_con_citazione_inventata() -> None:
    r, done = run(ch("D1", testo="Cavi da 50 mm²", citazione="mettiamo cinquanta millimetri quadri di rame"))
    assert r["decisioni"][0]["testo"] == "Cavi da 16 mm² (da verificare)" and done[0]["esito"] == "da_verificare"


def test_azione_e_persona() -> None:
    r, _ = run(ch("Z1", testo="Inviare la planimetria", chi="Persona B", quando="giovedì prossimo", min="0:03:00",
                  citazione="la planimetria la mando io entro giovedì prossimo"))
    assert r["azioni"][0] == {"chi": "Persona B", "cosa": "Inviare la planimetria", "quando": "giovedì prossimo",
                              "min": "0:03:00"}


def test_intervento_di_un_altro() -> None:
    q = "la planimetria la mando io entro giovedì prossimo"
    r, _ = run(ch("I1.1", testo="Manda la planimetria", chi="Persona B", citazione=q),
               ch("I1.2", esito="da_verificare"))
    who = {p["persona"]: [c["testo"] for c in p["contributi"]] for p in r["interventi"]}
    assert who == {"Persona A": ["Chiede i tempi (da verificare)"], "Persona B": ["Manda la planimetria"]}, who
    r, _ = run(ch("I1.1", testo="x", chi="Uno Sconosciuto", citazione=q))
    assert [len(p["contributi"]) for p in r["interventi"]] == [1], "persona non presente: si toglie"


def test_ruoli_e_sigle_non_sostenuti() -> None:
    r, _ = run(ch("R1", "da_verificare"), ch("T1", "da_verificare"), ch("A1.2", "da_verificare"))
    assert r["partecipanti"][0]["ruolo"] == "" and r["termini"][0]["significato"] == "non spiegata nella call"
    assert r["argomenti"][0]["punti"] == ["Sezione 16", "Posa interrata (da verificare)"]


def test_codici_sbagliati_o_doppi() -> None:
    r, done = run(ch("Q9"), ch("D7", "da_verificare"), ch("S1", "da_verificare"), ch("S1", "da_verificare"),
                  ch("", "da_verificare"))
    assert len(done) == 1 and r["sintesi"][0].count("da verificare") == 1


BOOK = {"persone": [{"visto": "Rossi M (Guest)", "nome": "Mario Rossi", "azienda": "Azienda X", "ruolo": "DL"},
                    {"visto": "", "nome": "Marco Verdi", "azienda": "", "ruolo": ""},
                    {"visto": "", "nome": "Marco Bianchi", "azienda": "Azienda Y", "ruolo": ""}],
        "sigle": [{"sigla": "ABC", "significato": "Edificio servizi"}]}


def test_abbinamento_solo_se_unico() -> None:
    f = rub.completo
    assert f("Rossi M", BOOK) == "Mario Rossi" and f("ROSSI Mario [EXT]", BOOK) == "Mario Rossi"
    assert f("Mario", BOOK) == "Mario Rossi" and f("Marco", BOOK) == "Marco", "due Marco: resta com'è"
    assert f("Verdi", BOOK) == "Marco Verdi" and f("Luca", BOOK) == "Luca" and f("", BOOK) == ""
    assert f("Mario", BOOK, ["Mario", "Mario Neri"]) == "Mario", "un altro Mario in call: non si sceglie"
    assert f("Marco Neri", BOOK) == "Marco Neri", "cognome diverso"


def test_salva_e_rilegge() -> None:
    old = os.environ.get("LOCALAPPDATA")
    with tempfile.TemporaryDirectory() as d:
        os.environ["LOCALAPPDATA"] = d
        try:
            assert rub.elenco() == [] and rub.carica("x") == {"persone": [], "sigle": []}
            p = rub.salva('Prova: "1/2"', {"persone": [{"visto": " a  b "}, {"azienda": "sola"}], "sigle": [{}]})
            assert p.parent.parent.parent == Path(d) and rub.elenco() == [p.stem]
            assert rub.carica(p.stem)["persone"] == [{"visto": "a b", "nome": "a b", "azienda": "", "ruolo": ""}]
            p.write_text("{rotto", "utf-8")
            assert rub.carica(p.stem)["persone"] == []
            rub.elimina(p.stem)
            assert rub.elenco() == []
        finally:
            os.environ["LOCALAPPDATA"] = old or ""


def test_testo_per_claude() -> None:
    t = rub.testo(BOOK)
    assert "Mario Rossi (nella riunione appare come «Rossi M (Guest)»): DL, Azienda X" in t and "ABC = " in t
    assert rub.testo(rub.VUOTA) == ""


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name, flush=True)
