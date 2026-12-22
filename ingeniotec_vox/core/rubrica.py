"""Rubrica facoltativa di un progetto: nomi completi, aziende, ruoli e sigle.

Un file JSON per progetto in `%LOCALAPPDATA%\\Ingeniotec Vox\\rubriche\\`: contiene nomi veri, quindi
resta sul PC e non va mai nel repository. Nel lavoro se ne salva una copia (`rubrica.json`), così
«Rifai» dà lo stesso risultato anche se nel frattempo la rubrica è cambiata.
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
    except (OSError, ValueError, AttributeError):
        return dict(VUOTA)


def salva(name: str, data: dict) -> Path:
    p = cartella() / f"{nome_valido(name)}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(pulita(data), ensure_ascii=False, indent=2), "utf-8")
    os.replace(tmp, p)
    return p


def _tokens(name: str) -> tuple[str, ...]:
    t = unicodedata.normalize("NFKD", NOISE.sub(" ", name).casefold())
    return tuple(re.findall(r"[^\W_]+", "".join(c for c in t if not unicodedata.combining(c))))


def trova(name: str, rub: dict, altri: list[str] = ()) -> dict | None:
    """La persona della rubrica che corrisponde a `name`, solo se è una sola.

    Prima il nome esatto (come appare o completo, in qualsiasi ordine), poi il solo nome o cognome.
    `altri`: gli altri nomi della call; se un altro ha lo stesso nome di battesimo non si sceglie."""
    want = _tokens(name)
    if not want:
        return None
    exact = [p for p in rub["persone"]
             if any(sorted(want) == sorted(_tokens(v)) for v in [p["nome"], *re.split(r"[;,]", p["visto"])])]
    if exact:
        return exact[0] if len({_tokens(p["nome"]) for p in exact}) == 1 else None
    part = [p for p in rub["persone"] if set(want) <= set(_tokens(p["nome"]))]
    if len({_tokens(p["nome"]) for p in part}) != 1:
        return None
    full = set(_tokens(part[0]["nome"]))
    for o in altri:
        t = _tokens(o)
        if t != want and set(want) & set(t) and set(t) != full:
            return None
    return part[0]


def completo(name: str, rub: dict, altri: list[str] = ()) -> str:
    p = trova(name, rub, altri) if name else None
    return p["nome"] if p else name


def ruolo(p: dict) -> str:
    return ", ".join(x for x in (p["ruolo"], p["azienda"]) if x)


def testo(rub: dict) -> str:
    """Rubrica per i prompt («» se è vuota)."""
    if not rub["persone"] and not rub["sigle"]:
        return ""
    out = ["", "**Rubrica del progetto** (scritta da chi registra: vale più di ciò che capisce la "
           "trascrizione). Usala per scrivere giusti nomi, aziende e sigle, anche di persone solo citate. "
           "Abbina un nome solo se è uno solo a poter corrispondere: con due persone dallo stesso nome e "
           "senza altri indizi lascia il nome com'è. Essere in rubrica non vuol dire essere presenti."]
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
