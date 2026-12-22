"""Rubrica facoltativa di un progetto: nomi completi, aziende, ruoli e sigle.

Un file JSON per progetto in `%LOCALAPPDATA%\\Ingeniotec Vox\\rubriche\\`: contiene nomi veri, quindi
resta sul PC e non va mai nel repository. Nel lavoro se ne salva una copia (`rubrica.json`):
serve se la rubrica non c'è più, e per accorgersi che è cambiata e rifare nomi e report.
"""

import json
import os
import re
import unicodedata
from pathlib import Path

VUOTA = {"persone": [], "sigle": []}
PERSONA = ("visto", "nome", "azienda", "ruolo")     # «visto»: nome come appare in Teams o Meet
SIGLA = ("sigla", "significato")
NOISE = re.compile(r"\((?:guest|ospite|external|esterno|unverified|non verificato)\)|\bEXT\b|[\[\]]", re.I)


def cartella() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Ingeniotec Vox" / "rubriche"


def nome_valido(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name).strip(" .")[:80]


def elenco() -> list[str]:
    d = cartella()
    return sorted((p.stem for p in d.glob("*.json")), key=str.casefold) if d.is_dir() else []


def pulita(data: dict) -> dict:
    """Solo i campi noti, senza righe vuote."""
    def rows(items, keys, need):
        out = []
        for x in items or []:
            r = {k: " ".join(str(x.get(k) or "").split()) for k in keys}
            if any(r[k] for k in need):
                out.append(r)
        return out
    persone = rows(data.get("persone"), PERSONA, ("visto", "nome"))
    for p in persone:
        p["nome"] = p["nome"] or p["visto"]
    return {"persone": persone, "sigle": rows(data.get("sigle"), SIGLA, ("sigla",))}


def leggi(path: Path) -> dict:
    return pulita(json.loads(Path(path).read_text("utf-8")))


def carica(name: str) -> dict:
    """Rubrica salvata con quel nome; vuota se non c'è o non si legge."""
    p = cartella() / f"{nome_valido(name)}.json"
    try:
        return leggi(p) if name and p.is_file() else dict(VUOTA)
    except (OSError, ValueError, AttributeError, TypeError):
        return dict(VUOTA)


def rotta(name: str) -> bool:
    """Il file della rubrica c'è ma non si legge: aprirla vuota e salvarla la cancellerebbe."""
    p = cartella() / f"{nome_valido(name)}.json"
    try:
        if name and p.is_file():
            leggi(p)
        return False
    except (OSError, ValueError, AttributeError, TypeError):
        return True


def salva(name: str, data: dict) -> Path:
    p = cartella() / f"{nome_valido(name)}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(pulita(data), ensure_ascii=False, indent=2), "utf-8")
    os.replace(tmp, p)
    return p


def _tokens(name: str) -> tuple[str, ...]:
    """Parole del nome, senza accenti, segni di Teams («(Guest)», «[EXT]», «(Tu)») né ciò che segue un
    trattino o una barra («Mario Rossi - ACME»)."""
    t = NOISE.sub(" ", re.sub(r"\(.*?\)|\[.*?\]", " ", name))
    t = re.split(r"\s[-–—]\s|[|/@]", t)[0]
    t = unicodedata.normalize("NFKD", t.casefold())
    return tuple(re.findall(r"[^\W_]+", "".join(c for c in t if not unicodedata.combining(c))))


def _visti(p: dict) -> list[tuple[str, ...]]:
    return [tuple(sorted(_tokens(v))) for v in p["visto"].split(";") if _tokens(v)]


def _certi(name: str, rub: dict) -> list[dict]:
    """Persone con nome **e** cognome tutti e due nell'etichetta, senza parole in più (salvo che
    l'etichetta sia scritta uguale nella rubrica)."""
    want = set(_tokens(name))
    out = []
    for p in rub["persone"]:
        full = _tokens(p["nome"])
        if full and full[0] in want and full[-1] in want and (
                want <= set(full) or tuple(sorted(_tokens(name))) in _visti(p)):
            out.append(p)
    return out


def trova(name: str, rub: dict, altri: list[str] = ()) -> dict | None:
    """La persona della rubrica che corrisponde **con certezza** a un nome letto nella call.

    Nome e cognome devono essersi visti tutti e due: da «Marco» non si ricava mai «Marco Verdi», anche se
    in rubrica c'è un solo Marco, perché in call può esserci un altro Marco. `altri`: gli altri nomi della
    call; se due etichette diverse portano alla stessa persona non si sceglie."""
    found = _certi(name, rub)
    if len({_tokens(p["nome"]) for p in found}) != 1:
        return None
    p, want = found[0], _tokens(name)
    if sorted(want) != sorted(_tokens(p["nome"])):
        for o in altri:
            if sorted(_tokens(o)) != sorted(want) and any(q["nome"] == p["nome"] for q in _certi(o, rub)):
                return None
    return p


def _simile(name: str, p: dict) -> bool:
    """L'etichetta può essere questa persona: solo il nome, solo il cognome, iniziali puntate."""
    want, full = _tokens(name), _tokens(p["nome"])
    if tuple(sorted(want)) in _visti(p):
        return True
    if not want or not any(len(w) > 1 for w in want):
        return False
    left = list(full)
    for w in want:
        hit = next((f for f in left if f == w or (len(w) == 1 and f.startswith(w))), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


def proposta(name: str, rub: dict, altri: list[str] = ()) -> str:
    """Nome completo **possibile** per un'etichetta incompleta, da confermare a mano in «Correggi nomi»;
    vuoto se i candidati sono più d'uno o se un altro nella call ha lo stesso nome o cognome."""
    if not name or trova(name, rub, altri):
        return ""
    maybe = {p["nome"] for p in rub["persone"] if _simile(name, p) and _tokens(p["nome"]) != _tokens(name)}
    want = set(_tokens(name))
    if len(maybe) != 1 or any(want & set(_tokens(o)) for o in altri if sorted(_tokens(o)) != sorted(want)):
        return ""
    return maybe.pop()


def completo(name: str, rub: dict, altri: list[str] = ()) -> str:
    p = trova(name, rub, altri) if name else None
    return p["nome"] if p else name


def cautela(rep: dict, rub: dict, visti: list[str], trascrizione: str) -> list[str]:
    """Rete di sicurezza sul report scritto: se di una persona della rubrica si è visto o sentito solo il
    nome (o solo il cognome), nel testo resta quella parte. Restituisce i nomi accorciati."""
    from difflib import SequenceMatcher

    shown = {t for v in visti for t in _tokens(v)}
    # un nome proprio Whisper lo scrive maiuscolo: «vedi», «verso», «rossi» in minuscolo non sono cognomi
    said_any = {t for w in re.findall(r"\b[A-ZÀ-Ý][\wÀ-ÿ'’]+", trascrizione) for t in _tokens(w)}
    said = {t for w in re.findall(r"(?<=[\wÀ-ÿ,;] )[A-ZÀ-Ý][\wÀ-ÿ'’]+", trascrizione) for t in _tokens(w)}

    def seen(tok: str, last: bool) -> bool:
        return tok in shown or tok in (said if last else said_any) or any(
            w[0] == tok[0] and SequenceMatcher(None, w, tok).ratio() >= 0.8 for w in said)
    short = {}
    for p in rub["persone"]:
        full = _tokens(p["nome"])
        if len(full) < 2 or p["nome"] in visti:
            continue
        first, last = seen(full[0], False), seen(full[-1], True)
        if first != last:
            parts = p["nome"].split()
            short[p["nome"]] = (parts[0] if first else parts[-1], ruolo(p))

    def walk(x):
        if isinstance(x, str):
            for full, (part, _) in short.items():
                x = re.sub(rf"(?<!\w){re.escape(full)}(?!\w)", part, x)
            return x
        if isinstance(x, list):
            return [walk(v) for v in x]
        return {k: walk(v) for k, v in x.items()} if isinstance(x, dict) else x
    whole = json.dumps(rep, ensure_ascii=False)
    hit = [n for n in short if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", whole)]
    if hit:
        for p in rep["partecipanti"]:
            if p["nome"] in short and p["ruolo"] == short[p["nome"]][1]:
                p["ruolo"] = ""
        new = walk(rep)
        rep.clear()
        rep.update(new)
    return hit


def ruolo(p: dict) -> str:
    return ", ".join(x for x in (p["ruolo"], p["azienda"]) if x)


def testo(rub: dict) -> str:
    """Rubrica per i prompt («» se è vuota)."""
    if not rub["persone"] and not rub["sigle"]:
        return ""
    out = ["", "**Rubrica del progetto** (scritta da chi registra: vale più di ciò che capisce la "
           "trascrizione). Usala per scrivere giusti nomi, aziende e sigle, anche di persone solo citate. "
           "**Non aggiungere mai un cognome che non compare tra i partecipanti e non è stato detto**: se si "
           "sente solo «Marco» scrivi «Marco», anche se in rubrica c'è un solo Marco. Essere in rubrica non "
           "vuol dire essere presenti."]
    for p in rub["persone"]:
        seen = f" (nella riunione appare come «{p['visto']}»)" if p["visto"] and p["visto"] != p["nome"] else ""
        extra = ruolo(p)
        out.append(f"- {p['nome']}{seen}" + (f": {extra}" if extra else ""))
    if rub["sigle"]:
        out.append("Sigle: " + "; ".join(f"{s['sigla']} = {s['significato'] or 'nome del progetto'}"
                                         for s in rub["sigle"]))
    return "\n".join(out) + "\n"


def elimina(name: str) -> None:
    (cartella() / f"{nome_valido(name)}.json").unlink(missing_ok=True)
