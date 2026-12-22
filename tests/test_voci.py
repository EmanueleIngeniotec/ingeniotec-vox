"""Frasi incerte, divisione ai cambi di voce, regole dei nomi, affidabilità (0.1.5).

    .venv\\Scripts\\python tests\\test_voci.py
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingeniotec_vox import pipeline_call  # noqa: E402
from ingeniotec_vox.core import affidabilita, diarize, ingresso, transcribe  # noqa: E402


def seg(text, a=0.0, b=5.0, **k):
    return {"start": a, "end": b, "text": text, "logprob": -0.2, "no_speech": 0.0, "compressione": 1.3,
            "parole": [], **k}


def words(*spec):
    """(inizio, fine, parola) → formato di trascrizione.json"""
    return [[a, b, " " + w, 0.9] for a, b, w in spec]


def test_frasi_incerte() -> None:
    s = [seg("Posiamo la tubazione lungo la strada."), seg("grazie. " * 12), seg("Привет как дела"),
         seg("Forse il quadro.", logprob=-1.2), seg("Rumore", no_speech=0.8, logprob=-0.7),
         seg("Il carico è 10 Ω e ΔV 4 %."), seg("No, no, no, va bene."),
         seg("ecco", parole=words((0, 1, "a"), (1, 2, "b"), (2, 3, "c")))]
    s[-1]["parole"] = [[0, 1, " a", 0.2], [1, 2, " b", 0.3], [2, 3, " c", 0.4]]
    transcribe.mark_uncertain(s, ["it"])
    got = [x.get("incerto") for x in s]
    assert got == [None, "ripetizioni", "alfabeto estraneo", "poca sicurezza", "forse non è parlato",
                   None, None, "poca sicurezza"], got
    assert len(s[1]["text"]) < 30, s[1]["text"]


def test_stessa_frase_per_molti_segmenti() -> None:
    s = [seg("Sì."), *[seg("The.") for _ in range(5)], seg("Bene."), seg("Sì."), seg("Sì.")]
    transcribe.mark_uncertain(s, ["it"])
    assert [bool(x.get("incerto")) for x in s] == [False] + [True] * 5 + [False] * 3


def test_pezzi_sulle_parole() -> None:
    w = words((0, .5, "a"), (.6, 1.8, "b"), (2.4, 3, "c"), (3, 4, "d"), (4, 5, "e"), (5, 6.2, "f"))
    u = diarize._word_units(0, w)
    assert u[0] == (0, 0, 1.8), "si taglia alla pausa"
    assert u[-1][2] == 6.2 and all(b[1] >= a[2] for a, b in zip(u, u[1:])), u


def test_segmento_con_due_voci_si_divide() -> None:
    w = words((0, 1, "Quanti"), (1, 2, "sono?"), (2.5, 3.5, "Sono"), (3.5, 5, "dodici."))
    s = [seg("Quanti sono? Sono dodici.", 0, 5, parole=w), seg("Bene.", 5, 6)]
    out, pz = diarize.split_turns(s, [[0, 2, "V1", 0], [2.5, 5, "V2", 0], [5, 6, "V1", 1]])
    assert [x["text"] for x in out] == ["Quanti sono?", "Sono dodici.", "Bene."]
    assert [p[3] for p in pz] == [0, 1, 2] and out[1]["start"] == 2.5 and out[0]["end"] == 2


def test_un_si_non_spezza_la_frase() -> None:
    w = words((0, 2, "Allora"), (2, 2.6, "sì"), (2.6, 5, "procediamo."))
    out, pz = diarize.split_turns([seg("x", 0, 5, parole=w)], [[0, 2, "V1", 0], [2, 2.6, "V2", 0], [2.6, 5, "V1", 0]])
    assert len(out) == 1 and {p[3] for p in pz} == {0}


def test_divisione_senza_perdere_parole() -> None:
    rng = np.random.default_rng(1)
    for _ in range(300):
        t, w = 0.0, []
        for k in range(rng.integers(1, 25)):
            d = float(rng.uniform(.1, .9))
            w.append([round(t, 2), round(t + d, 2), f" p{k}", .9])
            t += d + float(rng.choice([0, 0, 0, .5]))
        s = [seg("".join(x[2] for x in w).strip(), 0, w[-1][1], parole=w)]
        units = diarize._word_units(0, w)
        pz = [[a, b, f"V{rng.integers(1, 4)}", i] for i, a, b in units]
        out, new = diarize.split_turns(s, pz)
        assert " ".join(x["text"] for x in out) == s[0]["text"]
        assert len(new) == len(pz) and max(p[3] for p in new) == len(out) - 1
        assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(out, out[1:]))


def world(names: list[str], voice_of=lambda k: "V1", certezza="alta", overall="Persona A", secs=3.0):
    """Voce V1 con un campione per nome; impronte: Persona A sull'asse 0, Persona B sull'asse 1."""
    n = len(names)
    pezzi = [[k * 4.0, k * 4.0 + secs, voice_of(k), k] for k in range(n)]
    emb = np.zeros((n, 3), np.float32)
    for k, x in enumerate(names):
        emb[k, {"Persona A": 0, "Persona B": 1}.get(x, 2)] = 1
    voices = sorted({p[2] for p in pezzi})
    diar = {"voci": [{"id": v, "secondi": 60} for v in voices], "pezzi": pezzi,
            "segmenti": [{"voce": p[2]} for p in pezzi], "microfono": {}}
    evid = {"V1": {"campioni": [{"t": p[0] + 1.5} for p in pezzi if p[2] == "V1"]}}
    ans = {"voci": [{"voce": "V1", "nome": overall, "certezza": certezza, "motivo": "",
                     "campioni": [{"n": i + 1, "nome": x} for i, x in enumerate(names)]}]}
    return diar, emb, evid, ans, n


def test_nome_sicuro_con_due_campioni() -> None:
    r = diarize.resolve_names(*world(["Persona A", "Persona A", ""]))
    assert r["segmenti"] == ["Persona A"] * 3 and not any(r["incerti"]), r


def test_un_solo_campione_e_incerto() -> None:
    r = diarize.resolve_names(*world(["Persona A", "", ""]))
    assert r["segmenti"] == ["Persona A"] * 3 and all(r["incerti"]), r


def test_un_campione_contro_la_conversazione() -> None:
    r = diarize.resolve_names(*world(["Persona A", "", ""], overall="Persona B"))
    assert r["segmenti"] == [""] * 3, r


def test_nome_dalla_sola_conversazione() -> None:
    assert not any(diarize.resolve_names(*world(["", ""], certezza="alta"))["incerti"])
    assert all(diarize.resolve_names(*world(["", ""], certezza="media"))["incerti"])
    assert diarize.resolve_names(*world(["", ""], certezza="bassa"))["segmenti"] == ["", ""]


def test_voce_mista() -> None:
    diar, emb, evid, ans, n = world(["Persona A", "Persona B", "Persona A", "Persona B", "", ""])
    emb[4] = (.7, .7, .1)       # a metà tra le due: non si decide
    emb[5] = (1, 0, 0)          # come A: il pezzo prima sta tra una B e una A, resta senza nome
    r = diarize.resolve_names(diar, emb, evid, ans, n)
    assert r["segmenti"] == ["Persona A", "Persona B", "Persona A", "Persona B", "", "Persona A"], r["segmenti"]


def test_trascrizione_per_claude() -> None:
    t = pipeline_call.transcript_text([
        {**seg("uno"), "persona": "Persona A", "persona_incerta": False},
        {**seg("due"), "persona": "Persona A", "persona_incerta": True, "incerto": "poca sicurezza"},
        {**seg("tre"), "persona": ""}])
    a, b, c = t.split("\n")
    assert a.endswith("Persona A: uno") and b.endswith("Persona A?: [incerto] due") and c.endswith("?: tre"), t
    old = pipeline_call.transcript_text([{"start": 0, "end": 1, "text": "vecchio lavoro"}])
    assert old.endswith("] vecchio lavoro")


def test_affidabilita() -> None:
    good = [seg("x", k, k + 1, persona="Persona A") for k in range(100)]
    a = affidabilita.valuta({}, {"segments": good, "duration": 100}, 1.0)
    assert a["livello"] == "Alta" and affidabilita.testo(a).startswith("Alta"), a
    some = [{**s, "persona_incerta": k < 20} for k, s in enumerate(good)]
    a = affidabilita.valuta({}, {"segments": some, "duration": 100}, 1.0)
    assert a["livello"] == "Media" and a["nomi_sicuri"] == 0.8, a
    none = [{**s, "persona": "", "incerto": "x" if k < 30 else ""} for k, s in enumerate(good)]
    a = affidabilita.valuta({"avvisi": [ingresso.NO_VIDEO]}, {"segments": none, "duration": 100}, 0.0)
    assert a["livello"] == "Bassa" and len(a["motivi"]) == 3, a
    assert affidabilita.valuta({}, {"segments": [], "duration": 0}, None)["livello"] == "Media"
    old = [{k: v for k, v in s.items() if k != "logprob"} for s in good]
    a = affidabilita.valuta({}, {"segments": old, "duration": 100}, 1.0)
    assert a["livello"] == "Media" and "versione precedente" in affidabilita.testo(a), a
    a = affidabilita.valuta({"durata": 1000}, {"segments": good, "duration": 100}, 1.0)
    assert "incompleta" in affidabilita.testo(a)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name, flush=True)
