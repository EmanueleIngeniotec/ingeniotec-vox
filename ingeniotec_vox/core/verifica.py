"""Verifica del report sulla trascrizione: ogni affermazione riceve un codice, Claude le rilegge tutte
sulle parole dette e indica solo quelle da cambiare; qui si applicano, con un controllo sulla citazione
(deve esserci davvero, numeri compresi) e sui numeri del testo nuovo."""

import copy
import re
import unicodedata

DA_VERIFICARE = " (da verificare)"
FIELDS = {"D": ("decisioni", "testo"), "Z": ("azioni", "cosa"), "P": ("punti_aperti", "testo")}


def elenco(rep: dict) -> dict[str, str]:
    """Codice → affermazione, per tutto ciò che nel report può essere sbagliato."""
    out = {"N0": rep["titolo"], "O1": rep["oggetto"]}
    for i, s in enumerate(rep["sintesi"], 1):
        out[f"S{i}"] = s
    for k, (key, field) in FIELDS.items():
        for i, x in enumerate(rep[key], 1):
            who = f"{x['chi']}: " if key == "azioni" else ""
            when = f" [entro: {x['quando']}]" if x.get("quando") else ""
            out[f"{k}{i}"] = f"{who}{x[field]}{when} (min. {x['min']})"
    for i, a in enumerate(rep["argomenti"], 1):
        out[f"N{i}"] = f"{a['titolo']} (titolo dell'argomento, min. {a['inizio']}–{a['fine']})"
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


# ---------------------------------------------------------------- parole e numeri

def _plain(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.casefold())
    return "".join(c for c in t if not unicodedata.combining(c))


def _norm(t: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _plain(t))


_UNITS = {w: n for n, w in enumerate(
    "zero uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici quindici "
    "sedici diciassette diciotto diciannove".split())}
_TENS = {w: 10 * n for n, w in enumerate(
    "venti trenta quaranta cinquanta sessanta settanta ottanta novanta".split(), 2)}
_ENG = {w: n for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}
_ENG_TENS = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
# articoli e verbo: come numeri darebbero falsi allarmi
_SKIP = {"un", "uno", "una", "sei", "one"}


def _italian(w: str) -> int | None:
    """«venticinque» → 25, «duemilatrentuno» → 2031; None se non è un numero."""
    if w in _UNITS:
        return _UNITS[w]
    if w in ("mille", "mila"):
        return 1000
    m = re.fullmatch(r"(.*?)(?:mila|mille)(.*)", w)
    if m:
        a = _italian(m.group(1)) if m.group(1) else 1
        b = _italian(m.group(2)) if m.group(2) else 0
        return None if a is None or b is None else a * 1000 + b
    m = re.fullmatch(r"(.*?)cento?(.*)", w)
    if m and ("cento" in w or w.startswith("cent")):
        a = _UNITS.get(m.group(1), 1 if not m.group(1) else None)
        b = _italian(m.group(2)) if m.group(2) else 0
        return None if a is None or b is None or not 1 <= a <= 9 else a * 100 + b
    for t, v in _TENS.items():
        for stem in (t, t[:-1]):        # «ventuno», «ventotto» perdono la vocale
            if w.startswith(stem):
                rest = w[len(stem):]
                if not rest:
                    return v if stem == t else None
                u = _UNITS.get(rest, 3 if rest == "tre" else None)
                if u is not None and 1 <= u <= 9:
                    return v + u
    return None


def codici(text: str) -> set[str]:
    """Sigle con cifre («AB123», «ABCD 7», «G16»), senza spazi né trattini. Con lo spazio solo se in
    maiuscolo: «minimo 12» o «circa 40» sono una parola e un numero. Le unità («m2», «kg/m2») non sono sigle."""
    text = re.sub(r"[²³]", "", text)
    found = re.findall(r"(?<![A-Za-z0-9])(?:[A-Z]{1,6}[ _-]?\d[\dA-Za-z]*|[A-Za-z]{1,6}\d[\dA-Za-z]*)", text)
    # «I 4 ventilatori», «DA 12 m»: una parola a inizio frase o in maiuscolo, non una sigla
    first = re.match(r"\W*(?:[AEIO]|D[AI]|AL|IL|IN|LA|LE|SU|UN|CON|PER|NON|ORE) \d\w*", text)
    opening = re.sub(r"\W", "", first[0]) if first else None
    return {re.sub(r"[\s_-]", "", _plain(c)) for c in found if not re.fullmatch(r"[mck]?m[23]", c)
            and re.sub(r"\W", "", c) != opening}


def numeri(text: str) -> set[float]:
    """Numeri detti o scritti, in cifre o in lettere (italiano e inglese), minuti h:mm:ss esclusi. Delle
    date («3.5.2026») e delle ore («14:30») contano le parti; «0:25» è un minuto del video, non un'ora."""
    t = re.sub(r"\b\d+:\d\d:\d\d\b|\bper cento\b", " ", _plain(text))
    out: set[float] = set()

    def digits(m):
        s = m.group(0)
        if s.count(".") + s.count(",") > 1 and not re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", s):
            out.update(float(x) for x in re.split(r"[.,]", s) if x)
            return " # "
        if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", s):       # migliaia: 48.000
            out.add(float(re.sub(r"[.,]", "", s)))
        else:
            out.add(float(s.replace(",", ".")))
        return " # "
    for h, m in re.findall(r"\b(\d{1,2}):(\d\d)\b", t):
        if int(h) >= 7:
            out.update({float(h)} | ({float(m)} if int(m) else set()))
    t = re.sub(r"\b\d{1,2}:\d\d\b", " ", t)
    t = re.sub(r"(?<![a-z0-9])\d+(?:[.,]\d+)*", digits, t)
    words = re.findall(r"[a-z#]+", t)
    i = 0
    while i < len(words):
        w = words[i]
        v = _italian(w)
        if v is None:
            v = _ENG.get(w)
        if v is None and w in _ENG_TENS:
            v = _ENG_TENS[w]
            if i + 1 < len(words) and 1 <= _ENG.get(words[i + 1], 0) <= 9:
                v += _ENG[words[i + 1]]
                i += 1
        if v is not None:
            tail = words[i + 1:i + 3]
            if tail == ["e", "mezzo"] or tail == ["e", "mezza"]:
                v, i = v + 0.5, i + 2
            elif len(tail) == 2 and tail[0] in ("virgola", "point", "punto") and _italian(tail[1]) is not None:
                v, i = float(f"{int(v)}.{_italian(tail[1])}"), i + 2
            if w not in _SKIP or v != int(v):
                out.add(float(v))
        i += 1
    # «2 e mezzo» in cifre
    for m in re.finditer(r"\b(\d+) e mezz[oa]\b", _plain(text)):
        out.add(int(m.group(1)) + 0.5)
        out.discard(float(m.group(1)))
    return out


def citata(quote: str, words: list[str], index: dict[str, list[int]]) -> bool:
    """La citazione c'è davvero nella trascrizione? Almeno il 75 % delle sue parole, vicine tra loro, e
    **tutti** i suoi numeri nello stesso punto: basta un numero cambiato per rovesciare un'affermazione."""
    q = _norm(quote)
    if len(q) < 3:
        return False
    need, wanted = 0.75 * len(q), numeri(quote)
    for w in sorted(set(q), key=lambda w: len(index.get(w, [])))[:4]:
        for pos in index.get(w, []):
            near = words[max(0, pos - 2 * len(q)):pos + 2 * len(q)]
            have = set(near)
            if sum(x in have for x in q) >= need and (not wanted or wanted <= numeri(_join(near))):
                return True
    return False


def _join(words: list[str]) -> str:
    """Parole normalizzate → testo, ricomponendo i decimali divisi da `_norm` («2», «5» da «2,5»)."""
    text = " ".join(words)
    pairs = " ".join(f"{a}.{b}" for a, b in zip(words, words[1:]) if a.isdigit() and b.isdigit())
    return f"{text} {pairs}"


# ---------------------------------------------------------------- indizi per chi rilegge

# parole che un riassunto tende ad aggiungere: se nessuno le ha dette lì vicino, vanno controllate
STATO = re.compile(
    r"\b(esistent[ei]|nuov[oaie]|rimuover[ei]|rimoss[oaie]|demolir[ei]|central[ei]|lateral[ei]|perimetral[ei]|"
    r"nord|sud|est|ovest|destr[oaie]|sinistr[oaie]|verd[ei]|ross[oaie]|gialli?|gialla|blu|arancion[ei]|marroni?|"
    r"definitiv[oaie]|obbligatori[oaie]|approvat[oaie]|confermat[oaie])\b", re.I)
PRIMA, DOPO = 90.0, 120.0


def _secs(hms: str) -> float | None:
    m = re.fullmatch(r"(\d+):([0-5]\d):([0-5]\d)", hms.strip())
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) if m else None


def non_dette(text: str, segments: list[dict]) -> list[str]:
    """Parole di stato, posizione e colore dell'affermazione che non compaiono nella trascrizione attorno
    al minuto indicato. È solo un indizio per chi rilegge: possono essere state dette in altro modo."""
    times = [t for t in map(_secs, re.findall(r"\d+:\d\d:\d\d", text)) if t is not None]
    if not times:
        return []
    said = _plain(" ".join(s["text"] for s in segments
                           if s["end"] >= times[0] - PRIMA and s["start"] <= times[-1] + DOPO))
    out = []
    for m in STATO.finditer(text):
        w = _plain(m.group(0))
        root = w[:-1] if len(w) > 4 else w
        if not re.search(rf"\b{root}", said) and w not in out:
            out.append(w)
    return out


# «lì in mezzo», «qui al centro»: chi parla indica lo schermo, e un riassunto lo attacca all'area nominata prima
POSTI = [r"in mezzo|nel mezzo|al centro|in centro|central[ei]", r"a lato|di lato|lateral[ei]", r"in fondo", r"dietro",
         r"davanti"]


def indicato(text: str, segments: list[dict]) -> str:
    """Le parole dette indicando lo schermo («lì in mezzo») dietro una posizione scritta nell'affermazione;
    vuoto se la posizione non viene da lì. Senza minuto si guarda tutta la call (al massimo due casi)."""
    kinds = [p for p in POSTI if re.search(rf"\b(?:{p})\b", text, re.I)]
    if not kinds:
        return ""
    points = re.compile(r"\b(?:lì|là|li|qui|qua|questa parte|quella parte)\s+(?:" + "|".join(kinds) + r")\b")
    times = [t for t in map(_secs, re.findall(r"\d+:\d\d:\d\d", text)) if t is not None]
    out = []
    for k, s in enumerate(segments):
        if times and not (s["end"] >= times[0] - PRIMA and s["start"] <= times[-1] + DOPO):
            continue
        own = s["text"].casefold()      # con gli accenti: «la centrale» non è «là centrale»
        m = points.search(own + " " + (segments[k + 1]["text"].casefold() if k + 1 < len(segments) else ""))
        if m and m.start() < len(own):
            t = int(s["start"])
            out.append(f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d} «{re.sub('^li ', 'lì ', m.group(0))}»")
    return " e ".join(out[:2])


# ---------------------------------------------------------------- applicazione

def _mark(text: str) -> str:
    return text if DA_VERIFICARE.strip() in text else text.rstrip().rstrip(".") + DA_VERIFICARE


def stessa_persona(name: str, people: list[str]) -> str | None:
    """La persona di `people` indicata da `name` («Rossi», «ROSSI Mario [EXT]», «Mario Rossi (Azienda)»),
    solo se è una sola."""
    want = set(_norm(re.sub(r"\(.*?\)|\[.*?\]", " ", name)))
    if not want:
        return None
    sets = {p: set(_norm(re.sub(r"\(.*?\)|\[.*?\]", " ", p))) for p in dict.fromkeys(people)}
    same = [p for p, s in sets.items() if s == want]
    if not same:
        same = [p for p, s in sets.items() if s and (want <= s or s <= want)]
    return same[0] if len(same) == 1 else None


def applica(rep: dict, answer: dict, transcript: str, durata: float | None = None) -> tuple[dict, list[dict]]:
    """Nuovo report ed elenco delle modifiche fatte. Una correzione vale solo se la citazione che la
    giustifica si trova nella trascrizione e se non porta numeri mai detti; altrimenti l'affermazione
    resta, segnata «da verificare»."""
    rep = copy.deepcopy(rep)
    known = elenco(rep)
    transcript = re.sub(r"\[\d+:\d\d:\d\d\]", " ", transcript)      # i minuti di riga non sono numeri detti
    words, spoken_codes = _norm(transcript), re.sub(r"[\s_-]", "", _plain(transcript))
    index: dict[str, list[int]] = {}
    for i, w in enumerate(words):
        index.setdefault(w, []).append(i)
    spoken = numeri(transcript)
    done, moves, seen = [], [], set()

    def minute(text: str) -> str:
        t = _secs(text or "")
        return text.strip() if t is not None and (not durata or t <= durata + 1) else ""

    for ch in answer.get("modifiche", []):
        code, action = re.sub(r"[^A-Z0-9.]", "", ch["codice"].upper()), ch["esito"]
        if code not in known or code in seen:
            done.append({"codice": ch["codice"], "esito": "ignorata", "prima": "", "dopo": "",
                         "motivo": "codice doppio" if code in seen else "codice sconosciuto", "citazione": ""})
            continue
        seen.add(code)
        new = ch.get("testo", "").strip()
        quote = re.sub(r"\[?\b\d+:\d\d:\d\d\]?", " ", ch.get("citazione", ""))     # può avere il minuto di riga
        if action == "correggere":
            invented = (numeri(new) - numeri(known[code]) - spoken
                        or {c for c in codici(new) - codici(known[code]) if c not in spoken_codes}
                        or {c for c in codici(quote) if c not in spoken_codes})
            if not new or invented or not citata(quote, words, index):
                action = "da_verificare"
        kind, rest = code[0], code[1:]
        i, _, j = rest.partition(".")
        i, j = int(i) - 1, int(j) - 1 if j else None
        fix = action == "correggere"

        def put(box, key):
            box[key] = new if fix else _mark(box[key])
        if kind == "N":
            # nel titolo (che è anche il nome del file) non si scrive «da verificare»
            if fix and i < 0:
                rep["titolo"] = new
            elif fix:
                rep["argomenti"][i]["titolo"] = new
        elif kind == "O":
            put(rep, "oggetto")
        elif kind == "S":
            put(rep["sintesi"], i)
        elif kind in FIELDS:
            key, field = FIELDS[kind]
            put(rep[key][i], field)
            if fix:
                who, when = ch.get("chi", "").strip(), ch.get("quando", "").strip()
                if key == "azioni" and who and who != "-":
                    rep[key][i]["chi"] = who
                if key == "azioni" and when:
                    rep[key][i]["quando"] = "" if when == "-" else when
                rep[key][i]["min"] = minute(ch.get("min", "")) or rep[key][i]["min"]
        elif kind == "A" and j is None:
            put(rep["argomenti"][i], "sintesi")
        elif kind == "A":
            put(rep["argomenti"][i]["punti"], j)
        elif kind == "I":
            box, person = rep["interventi"][i]["contributi"][j], rep["interventi"][i]["persona"]
            who = ch.get("chi", "").strip()
            if fix:
                box["min"] = minute(ch.get("min", "")) or box["min"]
            if fix and who and who != "-" and stessa_persona(who, [person]) is None:
                people = [p["nome"] for p in rep["partecipanti"]] + [p["persona"] for p in rep["interventi"]]
                target = stessa_persona(who, people)
                moves.append((i, j, target, new))
                if target is None:      # detto da qualcuno che non si riconosce: non resta sotto il nome sbagliato
                    action = "tolto"
            else:
                put(box, "testo")
        elif kind == "R":
            # il ruolo o l'azienda non confermati si tolgono: meglio vuoto che sbagliato
            rep["partecipanti"][i]["ruolo"] = new if fix else ""
        elif kind == "T":
            rep["termini"][i]["significato"] = new if fix else "non spiegata nella call"
        done.append({"codice": code, "esito": action, "prima": known[code], "dopo": new if fix else "",
                     "motivo": ch.get("motivo", ""), "citazione": quote})
    _move(rep, moves)
    return rep, done


def _move(rep: dict, moves: list[tuple]) -> None:
    """Interventi attribuiti alla persona sbagliata: passano a quella giusta (o si tolgono)."""
    for i, j, who, text in moves:
        c = rep["interventi"][i]["contributi"][j]
        rep["interventi"][i]["contributi"][j] = None
        if who is None:
            continue
        target = next((p for p in rep["interventi"] if p["persona"] == who), None)
        if target is None:
            same = stessa_persona(who, [p["persona"] for p in rep["interventi"]])
            target = next((p for p in rep["interventi"] if p["persona"] == same), None)
        if target is None:
            target = {"persona": who, "contributi": []}
            rep["interventi"].append(target)
        target["contributi"].append({**c, "testo": text})
    for p in rep["interventi"]:
        p["contributi"] = [c for c in p["contributi"] if c]
    rep["interventi"] = [p for p in rep["interventi"] if p["contributi"]]


def da_verificare(rep: dict) -> tuple[int, int]:
    """Quante affermazioni portano un dubbio dichiarato («da verificare» in qualsiasi forma): nel report
    (le prime pagine) e nell'allegato."""
    marked = [k for k, v in elenco(rep).items() if k[0] != "N" and "da verificare" in v.casefold()]
    front = sum(k[0] in "OSDZPR" for k in marked)
    return front, len(marked) - front
