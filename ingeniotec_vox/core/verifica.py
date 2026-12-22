"""Verifica del report sulla trascrizione: ogni affermazione riceve un codice, Claude le rilegge tutte
sulle parole dette e indica solo quelle da cambiare; qui si applicano, con un controllo sulla citazione."""

import copy
import re
import unicodedata

DA_VERIFICARE = " (da verificare)"
FIELDS = {"D": ("decisioni", "testo"), "Z": ("azioni", "cosa"), "P": ("punti_aperti", "testo")}


def elenco(rep: dict) -> dict[str, str]:
    """Codice → affermazione, per tutto ciò che nel report può essere sbagliato."""
    out = {}
    out["O1"] = rep["oggetto"]
    for i, s in enumerate(rep["sintesi"], 1):
        out[f"S{i}"] = s
    for k, (key, field) in FIELDS.items():
        for i, x in enumerate(rep[key], 1):
            who = f"{x['chi']}: " if key == "azioni" else ""
            when = f" [entro: {x['quando']}]" if x.get("quando") else ""
            out[f"{k}{i}"] = f"{who}{x[field]}{when} (min. {x['min']})"
    for i, a in enumerate(rep["argomenti"], 1):
        out[f"A{i}"] = f"{a['sintesi']} (min. {a['inizio']}–{a['fine']})"
        for j, p in enumerate(a["punti"], 1):
            out[f"A{i}.{j}"] = p
    for i, p in enumerate(rep["interventi"], 1):
        for j, c in enumerate(p["contributi"], 1):
            out[f"I{i}.{j}"] = f"{p['persona']}: {c['testo']} (min. {c['min']})"
    for i, p in enumerate(rep["partecipanti"], 1):
        out[f"R{i}"] = f"{p['nome']}" + (f" ({p['ruolo']})" if p["ruolo"] else "")
    for i, t in enumerate(rep["termini"], 1):
        if t["significato"].strip():
            out[f"T{i}"] = f"{t['termine']} = {t['significato']}"
    return out


def _norm(t: str) -> list[str]:
    t = unicodedata.normalize("NFKD", t.casefold())
    return re.findall(r"[a-z0-9]+", "".join(c for c in t if not unicodedata.combining(c)))


def citata(quote: str, words: list[str], index: dict[str, list[int]]) -> bool:
    """La citazione c'è davvero nella trascrizione? Almeno il 75 % delle sue parole, vicine tra loro."""
    q = _norm(quote)
    if len(q) < 3:
        return False
    need = 0.75 * len(q)
    for w in sorted(set(q), key=lambda w: len(index.get(w, [])))[:4]:
        for pos in index.get(w, []):
            near = set(words[max(0, pos - 2 * len(q)):pos + 2 * len(q)])
            if sum(x in near for x in q) >= need:
                return True
    return False


def _mark(text: str) -> str:
    return text if DA_VERIFICARE.strip() in text else text.rstrip().rstrip(".") + DA_VERIFICARE


def applica(rep: dict, answer: dict, transcript: str) -> tuple[dict, list[dict]]:
    """Nuovo report ed elenco delle modifiche fatte. Una correzione vale solo se la citazione che la
    giustifica si trova nella trascrizione; altrimenti l'affermazione resta, segnata «da verificare»."""
    rep = copy.deepcopy(rep)
    known = elenco(rep)
    words = _norm(transcript)
    index: dict[str, list[int]] = {}
    for i, w in enumerate(words):
        index.setdefault(w, []).append(i)
    done, drop = [], []
    for ch in answer.get("modifiche", []):
        code, action = ch["codice"].strip(), ch["esito"]
        if code not in known or any(d["codice"] == code for d in done):
            continue
        new = ch.get("testo", "").strip()
        if action == "correggere" and (not new or not citata(ch.get("citazione", ""), words, index)):
            action = "da_verificare"
        kind, rest = code[0], code[1:]
        i, _, j = rest.partition(".")
        i, j = int(i) - 1, int(j) - 1 if j else None

        def put(box, key):
            box[key] = new if action == "correggere" else _mark(box[key])
        if kind == "O":
            put(rep, "oggetto")
        elif kind == "S":
            put(rep["sintesi"], i)
        elif kind in FIELDS:
            key, field = FIELDS[kind]
            put(rep[key][i], field)
            if action == "correggere":
                for f in ("chi", "quando"):
                    if key == "azioni" and ch.get(f, "").strip():
                        rep[key][i][f] = "" if ch[f].strip() == "-" else ch[f].strip()
                if re.fullmatch(r"\d+:\d\d:\d\d", ch.get("min", "")):
                    rep[key][i]["min"] = ch["min"]
        elif kind == "A" and j is None:
            put(rep["argomenti"][i], "sintesi")
        elif kind == "A":
            put(rep["argomenti"][i]["punti"], j)
        elif kind == "I":
            box = rep["interventi"][i]["contributi"][j]
            if action == "correggere" and ch.get("chi", "").strip() and \
                    _norm(ch["chi"]) != _norm(rep["interventi"][i]["persona"]):
                drop.append((i, j, ch["chi"].strip(), new or box["testo"]))     # detto da un altro
            else:
                put(box, "testo")
        elif kind == "R":
            # il ruolo o l'azienda non confermati si tolgono: meglio vuoto che sbagliato
            rep["partecipanti"][i]["ruolo"] = new if action == "correggere" else ""
        elif kind == "T":
            rep["termini"][i]["significato"] = new if action == "correggere" else "non spiegata nella call"
        done.append({"codice": code, "esito": action, "prima": known[code], "dopo": new if action == "correggere"
                     else "", "motivo": ch.get("motivo", ""), "citazione": ch.get("citazione", "")})
    _move(rep, drop)
    return rep, done


def _move(rep: dict, moves: list[tuple]) -> None:
    """Interventi attribuiti alla persona sbagliata: passano a quella giusta («un partecipante» si toglie)."""
    for i, j, who, text in moves:
        c = rep["interventi"][i]["contributi"][j]
        rep["interventi"][i]["contributi"][j] = None
        target = next((p for p in rep["interventi"] if _norm(p["persona"]) == _norm(who)), None)
        if target is None and any(_norm(p["nome"]) == _norm(who) for p in rep["partecipanti"]):
            target = {"persona": who, "contributi": []}
            rep["interventi"].append(target)
        if target is not None:
            target["contributi"].append({**c, "testo": text})
    for p in rep["interventi"]:
        p["contributi"] = [c for c in p["contributi"] if c]
    rep["interventi"] = [p for p in rep["interventi"] if p["contributi"]]
