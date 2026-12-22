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
                          "T1", "N0", "N1"}, sorted(codes)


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
    _, done = run(ch("I1.1", testo="x", chi="un partecipante", citazione=q))
    assert done[0]["esito"] == "tolto"
    for who in ("B", "PERSONA B [EXT]", "Persona B (Azienda Y)"):       # nome scritto in altro modo
        r, _ = run(ch("I1.1", testo="Manda la planimetria", chi=who, citazione=q, min="0:03:00"))
        assert r["interventi"][1] == {"persona": "Persona B", "contributi":
                                      [{"testo": "Manda la planimetria", "min": "0:03:00"}]}, who
    r, _ = run(ch("I1.1", testo="Propone 25", chi="A (Azienda X)", citazione=q))
    assert r["interventi"][0]["contributi"][0]["testo"] == "Propone 25 (da verificare)" or \
        r["interventi"][0]["contributi"][0]["testo"] == "Propone 25", "stessa persona: resta al suo posto"


def test_ruoli_e_sigle_non_sostenuti() -> None:
    r, _ = run(ch("R1", "da_verificare"), ch("T1", "da_verificare"), ch("A1.2", "da_verificare"))
    assert r["partecipanti"][0]["ruolo"] == "" and r["termini"][0]["significato"] == "non spiegata nella call"
    assert r["argomenti"][0]["punti"] == ["Sezione 16", "Posa interrata (da verificare)"]


def test_codici_sbagliati_o_doppi() -> None:
    r, done = run(ch("Q9"), ch("D7", "da_verificare"), ch("S1", "da_verificare"), ch("S1", "da_verificare"),
                  ch("", "da_verificare"))
    assert [d["esito"] for d in done] == ["ignorata", "ignorata", "da_verificare", "ignorata", "ignorata"]
    assert r["sintesi"][0].count("da verificare") == 1
    r, done = run(ch("[D1]", testo="Cavi da 25 mm²", citazione="per i cavi mettiamo il venticinque, non il sedici",
                     min="9:99:99"))
    assert r["decisioni"][0] == {"testo": "Cavi da 25 mm²", "min": "0:01:00"}, "minuto impossibile ignorato"
    r, _ = run(ch("Z1", testo="Inviare la planimetria", chi="-", citazione="la planimetria la mando io entro giovedì"))
    assert r["azioni"][0]["chi"] == "Persona A", "«-» non svuota il responsabile"


def test_numeri() -> None:
    n = verifica.numeri
    assert n("trentacinque, quarantuno e settantotto") == {35, 41, 78} and n("duemilatrentuno") == {2031}
    assert n("48.000 m², 3,5 %, 0,6 kg") == {48000, 3.5, 0.6} and n("tre e mezzo per cento, 3 e mezzo") == {3.5}
    assert n("tre virgola cinque") == {3.5} and n("thirty five chairs at nine tables") == {35, 9}
    assert n("centoquarantacinque metri, trecento, mille") == {145, 300, 1000}
    assert n("[0:12:30] un quadro, una linea, sei d'accordo?") == set(), n("[0:12:30] un quadro, una linea, sei")
    assert n("centrale, cento, venticello, ottimo, dieta, treno, centro") == {100}, n("centrale cento treno centro")


def test_numero_cambiato_nella_citazione() -> None:
    """Una citazione giusta al 90 % con il numero sbagliato non è una prova."""
    r, done = run(ch("D1", testo="Cavi da 50 mm²", citazione="per i cavi mettiamo il cinquanta, non il sedici"))
    assert done[0]["esito"] == "da_verificare" and "50" not in r["decisioni"][0]["testo"]
    r, done = run(ch("D1", testo="Cavi da 240 mm²", citazione="per i cavi mettiamo il venticinque, non il sedici"))
    assert done[0]["esito"] == "da_verificare", "numero del testo nuovo mai detto"
    _, done = run(ch("S1", testo="Si sostituiscono 12 macchine.", citazione="le macchine da sostituire sono dodici"))
    assert done[0]["esito"] == "correggere", "12 e dodici sono lo stesso numero"


def test_minuti_codici_e_orari() -> None:
    tr = ("[0:12:10] Persona A: allora qui installiamo dieci pompe di rilancio nuove\n[0:12:15] Persona B: va bene\n"
          "[0:12:20] Persona A: il quadro generale è AB 123 e parte lunedì alle 14 e 30")

    def one(**k):
        return verifica.applica(REP, {"modifiche": [ch("D1", **k)]}, tr)[1][0]["esito"]
    q = "allora qui installiamo {} pompe di rilancio nuove"
    assert one(testo="Dieci pompe", citazione=q.format("dieci")) == "correggere"
    assert one(testo="15 pompe", citazione=q.format("15")) == "da_verificare", "15 è un minuto di riga"
    assert one(testo="Commessa AB123", citazione="il quadro generale è AB123 e parte lunedì") == "correggere"
    assert one(testo="Commessa AB132", citazione="il quadro generale è AB132 e parte lunedì") == "da_verificare"
    for text, quote in (("Minimo 10 pompe, circa 10", q.format("dieci")), ("Non 14 ma 10 pompe", "e parte lunedì alle 14 e 30"),
                        ("Dieci pompe", "[0:12:10] Persona A: " + q.format("dieci"))):
        assert one(testo=text, citazione=quote) == "correggere", text
    assert verifica.codici("I 4 ventilatori, 12 m") == set() and verifica.codici("il quadro B 3, scala E 2") == {"b3", "e2"}
    assert verifica.codici("minimo 12, non 18, 40 cm, 5 kg/m2, ABCD 7, G16, AB_123") == {"abcd7", "g16", "ab123"}
    assert one(testo="Si parte alle 14:30", citazione="e parte lunedì alle 14 e 30") == "correggere"
    assert one(testo="Si parte alle 15:30", citazione="e parte lunedì alle 14 e 30") == "da_verificare"
    assert verifica.numeri("dal 3.5.2026, a 0:25 del video, alle 11:00") == {3, 5, 2026, 11}


def test_spostato_alla_persona_esatta() -> None:
    rep = copy.deepcopy(REP)
    rep["partecipanti"] = [{"nome": n, "ruolo": ""} for n in ("Marco", "Marco Rossi", "Anna Neri")]
    rep["interventi"] = [{"persona": n, "contributi": [{"testo": f"frase di {n}", "min": "0:01:00"}]}
                         for n in ("Marco", "Marco Rossi", "Anna Neri")]
    r, _ = verifica.applica(rep, {"modifiche": [ch("I3.1", testo="Manda la planimetria", chi="Marco Rossi",
                                                   citazione="la planimetria la mando io entro giovedì")]}, TR)
    assert [len(p["contributi"]) for p in r["interventi"]] == [1, 2] and r["interventi"][1]["persona"] == "Marco Rossi"


def test_conta_dei_dubbi() -> None:
    rep = copy.deepcopy(REP)
    rep["decisioni"][0]["testo"] += " (da verificare)"
    rep["argomenti"][0]["punti"][0] += " (parola capita male nell'audio, da verificare)"
    assert verifica.da_verificare(rep) == (1, 1)


def test_titoli() -> None:
    q = "per i cavi mettiamo il venticinque, non il sedici"
    r, _ = run(ch("N1", testo="Sezione dei cavi", citazione=q), ch("N0", "da_verificare"))
    assert r["argomenti"][0]["titolo"] == "Sezione dei cavi" and r["titolo"] == "Prova"


def test_punto_indicato_sullo_schermo() -> None:
    segs = [{"start": 100, "end": 104, "text": "quest'area blu è la reception"},
            {"start": 105, "end": 109, "text": "la scala la lasciamo lì in"}, {"start": 109, "end": 111, "text": "mezzo così si gira intorno"}]
    assert verifica.indicato("Scala in mezzo all'area blu (min. 0:01:45)", segs) == "0:01:45 «lì in mezzo»"
    assert verifica.indicato("Scala al centro dell'area blu", segs), "la sintesi non ha minuto"
    assert not verifica.indicato("Scala nell'area blu (min. 0:01:45)", segs)
    assert not verifica.indicato("Scale al centro (min. 0:20:00)", segs), "lontano"
    assert not verifica.indicato("Una fascia laterale", segs), "un'altra posizione"
    plant = [{"start": 100, "end": 104, "text": "portiamo il cavo per la centrale termica"}]
    assert not verifica.indicato("Il cavo alimenta la centrale termica", plant), "«la centrale» non è «là centrale»"


def test_indizi_di_parole_mai_dette() -> None:
    seg = [{"start": 100, "end": 110, "text": "lì c'è un serbatoio, e poi quella parte blu"}]
    assert verifica.non_dette("Serbatoio esistente nell'area blu centrale (min. 0:01:45)", seg) == \
        ["esistente", "centrale"]
    assert verifica.non_dette("Quadro nuovo", seg) == [], "senza minuto nessun indizio"


BOOK = {"persone": [{"visto": "Rossi M (Guest)", "nome": "Mario Rossi", "azienda": "Azienda X", "ruolo": "DL"},
                    {"visto": "", "nome": "Marco Verdi", "azienda": "", "ruolo": ""},
                    {"visto": "", "nome": "Marco Bianchi", "azienda": "Azienda Y", "ruolo": ""}],
        "sigle": [{"sigla": "ABC", "significato": "Edificio servizi"}]}


def book(*people) -> dict:
    """«Nome Cognome» oppure («Nome Cognome», «come appare»)."""
    rows = [p if isinstance(p, tuple) else (p, "") for p in people]
    return rub.pulita({"persone": [{"nome": n, "visto": v, "azienda": "Azienda X"} for n, v in rows]})


MR, MV = "Mario Rossi", "Marco Verdi"
# etichetta, altri nomi in call, rubrica, nome nel report, proposta in «Correggi nomi»
ABBINAMENTI = [
    (MR, [], [MR], MR, ""), ("Rossi Mario", [], [MR], MR, ""), ("Rossi, Mario", [], [MR], MR, ""),
    ("Rossi Mario (Guest)", [], [MR], MR, ""), ("[EXT] Mario Rossi", [], [MR], MR, ""),
    ("Mario Rossi (Tu)", [], [MR], MR, ""), ("Mario Rossi - ACME", [], [MR], MR, ""),
    ("Rossi Mario ACME", [], [(MR, "Rossi Mario ACME")], MR, ""),
    ("Rossi Mario ACME", [], [MR], "Rossi Mario ACME", ""),
    ("NICOLO FERRE", [], ["Nicolò Ferré"], "Nicolò Ferré", ""),
    ("Anna D’Angelo", [], ["Anna D'Angelo"], "Anna D'Angelo", ""),
    (MR, [], ["Mario Luca Rossi"], "Mario Luca Rossi", ""),
    ("Mario Luca Rossi", [], [MR], "Mario Luca Rossi", ""),
    (MR, [], [MR, "Mario Luca Rossi"], MR, None), (MR, [], ["Mario Rossi Bianchi"], MR, "Mario Rossi Bianchi"),
    ("Maria Grazia", [], ["Maria Grazia Neri"], "Maria Grazia", "Maria Grazia Neri"),
    ("Mario", ["Mario Bianchi"], [(MR, "Rossi, Mario")], "Mario", ""),
    ("Marco", [], [MV], "Marco", MV), ("Marco", [], [(MV, "Marco")], "Marco", MV),
    ("Marco", ["Marco Neri"], [(MV, "Marco")], "Marco", ""), ("Marco", ["Neri Marco (Guest)"], [MV], "Marco", ""),
    ("Marco", [], [MV, "Marco Neri"], "Marco", ""), ("Rossi", [], [MR], "Rossi", MR),
    ("Rossi", [], [MR, "Anna Rossi"], "Rossi", ""), ("Anna Rossi", [], [MR], "Anna Rossi", ""),
    ("Mario Bianchi", [], [MR], "Mario Bianchi", ""), ("M. Rossi", [], [MR], "M. Rossi", MR),
    ("Marco V.", [], [MV], "Marco V.", MV), ("MR", [], [MR], "MR", ""),
    ("Sala riunioni 2", [], [(MR, "Sala riunioni 2")], "Sala riunioni 2", MR),
    (MR, ["Mario Luca Rossi"], ["Mario Luca Rossi"], MR, None),
    ("De Luca Marco", [], ["Marco De Luca"], "Marco De Luca", ""), ("Luca", [], ["Marco De Luca"], "Luca", "Marco De Luca"),
    ("", [], [MR], "", ""),
]


def test_abbinamento_mai_un_cognome_non_visto() -> None:
    for name, others, people, want, maybe in ABBINAMENTI:
        b = book(*people)
        assert rub.completo(name, b, others) == want, (name, others, people, rub.completo(name, b, others))
        if maybe is not None:
            assert rub.proposta(name, b, others) == maybe, (name, others, people, rub.proposta(name, b, others))


def test_rete_di_sicurezza_sul_testo() -> None:
    """Claude scrive «Marco Verdi» ma in call si è visto e sentito solo «Marco»."""
    b = book(MV, MR, "Andrea Esempini")
    rep = {"partecipanti": [{"nome": MV, "ruolo": "Azienda X"}, {"nome": MR, "ruolo": "Azienda X"}],
           "sintesi": ["Marco Verdi e Mario Rossi sentono Andrea Esempini."]}
    hit = rub.cautela(rep, b, ["Marco", MR], "allora Marco puoi chiedere a Andrea Esempin")
    assert hit == [MV] and rep["sintesi"] == ["Marco e Mario Rossi sentono Andrea Esempini."], (hit, rep)
    assert rep["partecipanti"][0] == {"nome": "Marco", "ruolo": ""} and rep["partecipanti"][1]["ruolo"]
    rep = {"partecipanti": [], "sintesi": ["Marco Verdi farà il calcolo."]}
    rub.cautela(rep, b, ["Marco"], "ok Marco vedi il disegno, le tende sono verdi")
    assert rep["sintesi"] == ["Marco farà il calcolo."], "parole comuni simili al cognome"
    rep = {"partecipanti": [], "sintesi": ["Marco Verdi farà il calcolo."]}
    assert rub.cautela(rep, b, ["Marco"], "allora Marco Verdi puoi guardare tu?") == [], "cognome detto"
    rep = {"partecipanti": [], "sintesi": ["Mario Rossini propone."]}
    rub.cautela(rep, b, ["Mario Rossini"], "buongiorno a tutti")
    assert rep["sintesi"] == ["Mario Rossini propone."], "un cognome dentro un altro"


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
