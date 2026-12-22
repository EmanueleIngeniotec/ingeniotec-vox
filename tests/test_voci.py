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


def test_chi_parla_al_microfono() -> None:
    """Il microfono è 15 dB sotto la riunione: mezzo secondo di un altro non copre tre secondi di chi registra."""
    sr, rng = ingresso.SAMPLE_RATE, np.random.default_rng(3)

    def talk(level, spans, total=60):
        x = rng.standard_normal(total * sr).astype(np.float32) * level
        on = np.zeros(total * sr, np.float32)
        for a, b in spans:
            on[int(a * sr):int(b * sr)] = 1
        return x * on
    me = talk(0.03, [(0, 3), (12, 14.5), (21, 24)])
    others = talk(0.2, [(6, 9), (14.6, 15), (30, 55)])
    units = [(0, 0, 3), (1, 6, 9), (2, 12, 15), (3, 30, 33), (4, 40, 43)]
    for echo in (0, 10 ** (-20 / 20)):          # cuffie, casse
        mic = me + others * echo + rng.standard_normal(len(me)).astype(np.float32) * 10 ** (-60 / 20)
        v = diarize.mic_verdict(others + mic, mic, units)
        assert list(v) == [1, 0, 1, 0, 0], (echo, v)
    assert diarize.mic_shares(others + me, me, units)[2] < 0.5, "la sola energia sbaglierebbe"


def test_mai_a_meta_parola() -> None:
    w = [[0, 1.6, " allora", .9], [2.0, 2.2, " c", .9], [2.6, 2.8, "'è", .9], [2.8, 4.4, " spazio", .9]]
    assert diarize._word_units(0, w) == [(0, 0, 1.6), (0, 2.0, 4.4)]
    mine = np.array([True] * 24 + [False] * 21)
    u = diarize.split_on_mic([(0, 0, 4.4)], [seg("", 0, 4.4, parole=w)], mine, np.ones(45, bool))
    assert all(x[1] != 2.6 for x in u), u


def test_nomi_letti_piu_volte() -> None:
    from ingeniotec_vox.core import partecipanti as pa

    def r(*names):
        return [{"nome": n, "note": ""} for n in names]
    a, b, c = r("Carlo Rossi", "Anna Verdi"), r("Carlo Bossi", "Anna Verdi"), r("Anna Verdi", "Rossi Carlo")
    out, doubt = pa.unisci([a, b, c])
    assert [p["nome"] for p in out] == ["Carlo Rossi", "Anna Verdi"] and doubt == [], (out, doubt)
    out, doubt = pa.unisci([a, b, r("Carlo Tossi", "Anna Verdi")])
    assert len(out) == 2 and doubt == [out[0]["nome"]], "tre grafie diverse: dubbio"
    out, doubt = pa.unisci([r("Carlo"), r("Carlo Rossi"), r("Carlo Rossi")])
    assert [p["nome"] for p in out] == ["Carlo Rossi"] and not doubt
    out, doubt = pa.unisci([r("Andrea Ese…"), r("Andrea Esempino"), r("Andrea Ese…")])
    assert len(out) == 1 and not doubt, out
    out, _ = pa.unisci([r("Marco Neri", "Marco Verdi"), r("Marco Neri", "Marco Verdi")])
    assert len(out) == 2, "due persone con lo stesso nome restano due"
    n, v = "Marco Neri", "Marco Verdi"
    for order in ((r(n), r(v, n), r(n, v), r(v, n)), (r(v), r(n, v), r(v, n), r(n, v))):
        out, _ = pa.unisci(list(order))
        assert sorted(p["nome"] for p in out) == [n, v], "letti in ordine diverso: nessuno sparisce"
    out, doubt = pa.unisci([r("GB", "Anna Verdi", "Marco Neri"), [], r("Anna Verdi")])
    assert [p["nome"] for p in out] == ["Anna Verdi", "Marco Neri"] and doubt == ["Marco Neri"], (out, doubt)
    out, doubt = pa.unisci([[], r("Anna Verdi"), r("Anna Verdi")])
    assert [p["nome"] for p in out] == ["Anna Verdi"] and not doubt


def recorded(saved=None, shown=("Persona A", "Persona B"), other="Persona B", recorder="Persona A", **mic):
    """Due voci: V1 dal microfono (impronta sull'asse 0), V2 con il nome `other` dai riquadri (asse 1)."""
    pezzi = [[k * 8.0, k * 8.0 + 7, "V2" if k % 2 else "V1", k] for k in range(8)]
    emb = np.zeros((8, 3), np.float32)
    emb[::2, 0] = emb[1::2, 1] = 1
    diar = {"voci": [{"id": "V1", "secondi": 90, "microfono": True, "chi_registra": True}, {"id": "V2", "secondi": 60}],
            "pezzi": pezzi, "segmenti": [{"voce": p[2]} for p in pezzi], "microfono": {"chi_registra": "V1", "usata": True, **mic}}
    evid = {"V2": {"campioni": [{"t": p[0] + 1.5} for p in pezzi if p[2] == "V2"]}}
    ans = {"voci": [{"voce": "V2", "nome": other, "certezza": "alta", "campioni": [{"n": i, "nome": other} for i in range(1, 5)]}]}
    diar["microfono"]["dubbio"] = diarize.recorder_doubt(diar, emb, recorder, list(shown), saved)
    r = diarize.resolve_names(diar, emb, evid, ans, 8, recorder=recorder)
    diar["microfono"]["dubbio"] = diar["microfono"]["dubbio"] or diarize.same_name_elsewhere(diar, emb, r["voci"], recorder)
    return diar["microfono"]["dubbio"], diarize.resolve_names(diar, emb, evid, ans, 8, recorder=recorder)


def test_registrazione_di_un_collega() -> None:
    """Il nome in «Chi registra» resta scritto: vale solo se la voce è la sua o se lui è in riunione."""
    mine, stranger = np.array([1, 0, 0], np.float32), np.array([0, 0, 1], np.float32)
    alike = np.array([.7, 0, .714], np.float32)         # voce di un'altra persona, un po' simile (0,70)
    why, r = recorded()
    assert not why and not any(r["incerti"]), "primo uso, il nome si legge nella riunione"
    assert not recorded(saved=mine, shown=())[0], "voce già nota: basta quella"
    assert not recorded(saved=alike)[0], "somiglianza media, ma il nome si legge"
    assert not recorded(saved=mine, da_impronta=1.0, usata=False)[0], "una traccia: voce e nome"
    assert recorded(saved=mine, shown=(), da_impronta=1.0, usata=False)[0], "una traccia: la voce da sola non basta"
    for kw in ({"saved": alike, "shown": ("Persona B",)}, {"saved": alike, "da_impronta": .7, "usata": False},
               {"saved": alike, "other": "Persona A"}, {"shown": ("Persona B",)}, {"shown": ()}, {"saved": stranger}, {"other": "Persona A"},
               {"da_impronta": 0.9, "usata": False}):
        why, r = recorded(**kw)
        assert why and r["voci"]["V1"]["incerta"] and r["incerti"][0], (kw, r)
    a = affidabilita.valuta({}, {"segments": [seg("a", persona="A")], "duration": 5}, 1.0, chi_registra="non è provato")
    assert a["livello"] == "Media" and "Correggi nomi" in affidabilita.testo(a)


def test_nome_presente() -> None:
    from ingeniotec_vox.core.partecipanti import presente
    for name, people in (("Carlo Rossi", ["ROSSI Carlo"]), ("Carlo", ["Carlo Rossi"]), ("Carlo Rossi", ["Carlo"]),
                         ("Carlo Rossi", ["Carlo Ros…"]), ("Carlo Rossi", ["Rossi Ca…"]), ("Niccolò Neri", ["Nicolo Neri"])):
        assert presente(name, people), (name, people)
    for name, people in (("Carlo Rossi", ["Paolo Rossi", "Anna Verdi"]), ("Carlo Rossi", []), ("", ["Anna"]), ("Carlo Rossi", ["Rossi Pa…"])):
        assert not presente(name, people), (name, people)


def test_microfono_muto_o_mescolato() -> None:
    from ingeniotec_vox.pipeline_call import not_separate
    assert not_separate({"tracce": 1, "usata": False}) and not_separate({"tracce": 2, "usata": False, "motivo": "copia"})
    assert not not_separate({"tracce": 2, "usata": True}) and not not_separate({"tracce": 2, "usata": False})


def test_riquadro_quasi_mai_acceso() -> None:
    """Teams, una sola traccia: la voce di chi registra ha il riquadro acceso di rado, il suo nome non è certo."""
    diar = {"voci": [{"id": "V1", "secondi": 60}, {"id": "V2", "secondi": 60}],
            "pezzi": [[k * 10.0, k * 10.0 + 9, "V1" if k % 2 else "V2", k] for k in range(12)]}
    scan = [{"t": k * 10.0 + 5, "riquadri": [[0, 0, 9, 9]] if k % 2 or k == 0 else []} for k in range(12)]
    assert diarize.rarely_lit(diar, scan) == {"V2"}
    assert diarize.rarely_lit(diar, [{**f, "riquadri": []} for f in scan]) == set(), "video senza riquadri: non si sa"
    diar2, emb, evid, ans, n = world(["Persona A"] * 3)
    ok = diarize.resolve_names(diar2, emb, evid, ans, n, scan=[])
    assert not any(ok["incerti"])


def test_casse_vicine() -> None:
    """Eco a 3 dB sotto la riunione: gli altri restano gli altri, non diventano «?»."""
    sr, rng = ingresso.SAMPLE_RATE, np.random.default_rng(4)
    others = np.repeat(rng.random(120), sr // 2)[:60 * sr].astype(np.float32) * 0.2 * \
        rng.standard_normal(60 * sr).astype(np.float32)
    others[:20 * sr] = 0
    me = np.zeros(60 * sr, np.float32)
    me[2 * sr:14 * sr] = rng.standard_normal(12 * sr).astype(np.float32) * 0.1
    mic = me + np.roll(others, 400) * 10 ** (-3 / 20)
    v = diarize.mic_verdict(others + mic, mic, [(0, 3, 6), (1, 25, 28), (2, 40, 43), (3, 50, 53)])
    assert list(v) == [1, 0, 0, 0], v


def test_taglio_al_cambio_di_microfono() -> None:
    w = words((0, .4, "la"), (.4, .8, "mando"), (.8, 1.4, "subito"), (1.5, 2.2, "va"), (2.2, 3, "bene"))
    mine = np.array([True] * 15 + [False] * 15)
    u = diarize.split_on_mic([(0, 0, 3.0)], [seg("", 0, 3, parole=w)], mine, np.ones(30, bool))
    assert u == [(0, 0, 1.4), (0, 1.5, 3.0)], u
    one = np.array([True] * 26 + [False] * 4)
    assert diarize.split_on_mic([(0, 0, 3.0)], [seg("", 0, 3, parole=w)], one, np.ones(30, bool)) == [(0, 0, 3.0)]


def test_quale_traccia_e_il_microfono() -> None:
    a, b = np.array([1, 0, 0], np.float32), np.array([0, 1, 0], np.float32)     # chi registra, un altro
    units = [(k, k * 10.0, k * 10.0 + 8) for k in range(8)]
    emb = np.stack([a if k % 2 else b for k in range(8)])
    w = np.full(8, 8.0)
    mine = np.array([1.0 if k % 2 else 0.0 for k in range(8)])
    v = {2: 1 - mine, 1: mine}      # la 2, candidata di solito, qui è l'audio degli altri
    assert diarize.choose_mic(v, units, emb, w, saved=a)[:2] == (1, False)
    lit = [{"t": t, "riquadri": [] if int(t // 10) % 2 else [[0, 0, 9, 9]]} for t in np.arange(0.5, 80, 1.0)]
    assert diarize.choose_mic(v, units, emb, w, lights=lambda: lit)[:2] == (1, False), "dai riquadri"
    always = [{**f, "riquadri": [[0, 0, 9, 9]]} for f in lit]
    assert diarize.choose_mic({2: mine}, units, emb, w, lights=lambda: always)[:2] == (2, False), "guida: sempre la 2"
    assert diarize.choose_mic({2: 1 - mine}, units, emb, w, lights=lambda: lit)[:2] == (2, True), "tracce scambiate"
    assert diarize.choose_mic({2: 1 - mine}, units, emb, w, saved=b, lights=lambda: lit)[:2] == (2, False)
    none = [{**f, "riquadri": []} for f in lit]
    assert diarize.choose_mic(v, units, emb, w, lights=lambda: none)[1], "nessun riquadro nel video non è una prova"
    assert diarize.choose_mic(v, units, emb, w, lights=lambda: always)[1], "Meet: si evidenzia anche chi registra"
    few = [f for f in lit if f["riquadri"] or f["t"] < 13]
    assert diarize.choose_mic(v, units, emb, w, lights=lambda: few)[:2] == (1, True), "la 2 è degli altri, la 1 forse"
    assert diarize.choose_mic(v, units, emb, w)[:2] == (2, True), "senza prove: la 2, ma incerta"
    assert diarize.choose_mic({2: mine}, units, emb, w)[:2] == (2, False), "come da guida"


def test_microfono_diverso_dall_impronta() -> None:
    a, b, c = np.eye(3, dtype=np.float32)
    stats = {1: {"db": -20, "centro": b}, 2: {"db": -40, "centro": c}}
    assert diarize.pick_recorder(stats, saved=a)[:2] == (1, True), "più forte ma non è la sua voce: incerto"


def test_pezzo_in_dubbio_resta_senza_nome() -> None:
    diar, emb, evid, ans, n = world(["Persona A", "Persona A", ""], voice_of=lambda k: "V1" if k < 2 else diarize.DOUBT)
    diar["voci"] = [v for v in diar["voci"] if v["id"] != diarize.DOUBT]
    r = diarize.resolve_names(diar, emb, evid, ans, n)
    assert r["segmenti"] == ["Persona A", "Persona A", ""], r


def test_chi_registra_incerto_si_vede() -> None:
    diar, emb, evid, ans, n = world(["", ""])
    diar["voci"][0].update(microfono=True, chi_registra=True)
    diar["microfono"] = {"incerta": True}
    r = diarize.resolve_names(diar, emb, evid, ans, n, recorder="Persona R")
    assert r["segmenti"] == ["Persona R"] * 2 and all(r["incerti"]), r


def test_campione_con_un_altro_nome() -> None:
    names = ["Persona A"] * 5 + ["Persona B"]
    r = diarize.resolve_names(*world(names))
    assert r["segmenti"] == ["Persona A"] * 5 + [""], r["segmenti"]


def test_due_campioni_nello_stesso_istante() -> None:
    diar, emb, evid, ans, n = world(["Persona A", "Persona A", ""])
    diar["pezzi"][1][:2] = [3.1, 5.0]
    evid["V1"]["campioni"][1]["t"] = 4.0
    assert all(diarize.resolve_names(diar, emb, evid, ans, n)["incerti"]), "un solo momento non basta"


def test_frasi_incerte() -> None:
    s = [seg("Posiamo la tubazione lungo la strada."), seg("grazie. " * 12), seg("Привет как дела"),
         seg("Forse il quadro.", logprob=-1.2), seg("Rumore", no_speech=0.8, logprob=-0.7),
         seg("Il carico è 10 Ω e ΔV 4 %."), seg("No, no, no, va bene."),
         seg("ecco", parole=words((0, 1, "a"), (1, 2, "b"), (2, 3, "c")))]
    s[-1]["parole"] = [[0, 1, " a", 0.2], [1, 2, " b", 0.3], [2, 3, " c", 0.4]]
    transcribe.mark_uncertain(s, ["it"])
    got = [x.get("incerto") for x in s]
    assert got == [None, "ripetizioni", "alfabeto estraneo", "poca sicurezza", "poca sicurezza",
                   None, None, "poca sicurezza"], got
    assert len(s[1]["text"]) < 30, s[1]["text"]


def test_ripetizioni_vere_e_codici() -> None:
    sure = [[0, 1, " no", 0.95]] * 5
    s = [seg("Il codice è 0 0 0 0 7", parole=[[0, 1, " 0", 0.4]] * 4), seg("no no no no, aspetta", parole=sure)]
    transcribe.mark_uncertain(s, ["it"])
    assert s[0]["text"] == "Il codice è 0 0 0 0 7" and s[0]["incerto"], "le cifre non si perdono"
    assert "incerto" not in s[1] and s[1]["text"].startswith("no no no no"), "detto davvero"


def test_lingua_di_ogni_tratto() -> None:
    class Model:
        out = []

        def detect_language(self, _):
            return [self.out]
    m = Model()
    p = transcribe.PerWindow(m, "it")
    m.out = [("<|en|>", 0.98), ("<|it|>", 0.01)]
    assert p.detect_language(0)[0][0][0] == "<|en|>" and p.lang == "en" and not p.mixed
    m.out = [("<|pt|>", 0.6), ("<|it|>", 0.3), ("<|en|>", 0.1)]
    assert p.detect_language(0)[0][0][0] == "<|it|>" and p.lang == "it", "portoghese mai sentito: è un accento"
    m.out = [("<|it|>", 0.96), ("<|en|>", 0.03)]
    assert transcribe.PerWindow(m, "en").detect_language(0)[0][0][0] == "<|it|>", "italiano in una call inglese"
    m.out = [("<|de|>", 0.97), ("<|it|>", 0.01)]
    assert p.detect_language(0)[0][0][0] == "<|de|>", "tedesco sicuro"
    m.out = [("<|pt|>", 0.6), ("<|it|>", 0.3), ("<|en|>", 0.1)]
    assert transcribe.PerWindow(m, "it", ["pt"]).detect_language(0)[0][0][0] == "<|pt|>"
    m.out = [("<|en|>", 0.45), ("<|it|>", 0.43)]
    assert p.detect_language(0)[0][0][0] == "<|it|>" and p.lang == "it" and p.mixed, "incerta: la principale"


def test_registrazione_lunga_a_tratti() -> None:
    sr = transcribe.SAMPLE_RATE
    x = np.zeros(4 * 3600 * sr, np.int8)                # solo la lunghezza conta: 4 ore
    speech = [{"start": k * 100 * sr, "end": (k * 100 + 95) * sr} for k in range(144)]
    cuts = [c / sr for c in transcribe.cut_points(speech, x)]
    assert 6 <= len(cuts) <= 7 and all(95 <= c % 100 <= 100 for c in cuts), cuts
    assert all(1500 < b - a < 2800 for a, b in zip([0, *cuts], [*cuts, 4 * 3600])), cuts
    assert transcribe.cut_points(speech[:20], x[:2000 * sr]) == [], "una call di mezz'ora resta intera"


def test_parlato_senza_testo() -> None:
    sr = transcribe.SAMPLE_RATE
    lost = transcribe.untranscribed([{"start": 0, "end": 60 * sr}], [seg("a", 0, 20), seg("b", 25, 40)])
    assert lost == [(40, 60)], lost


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
    pezzi = [[k * 8.0, k * 8.0 + secs, voice_of(k), k] for k in range(n)]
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
    a = affidabilita.valuta({}, {"segments": good, "duration": 100}, 1.0, non_separata="una sola traccia audio")
    assert a["livello"] == "Media" and "una sola traccia" in affidabilita.testo(a)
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
