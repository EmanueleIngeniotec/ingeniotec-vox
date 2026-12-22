"""Nomi dei partecipanti letti più volte dai riquadri: un cognome in un riquadro piccolo si può leggere con
una lettera sbagliata, e nel report uscirebbe come certo. Vale la grafia letta almeno due volte."""

import re
import unicodedata
from difflib import SequenceMatcher


def _norm(name: str) -> str:
    t = unicodedata.normalize("NFKD", name.casefold())
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in t if not unicodedata.combining(c))))


def _cut(name: str) -> bool:
    return name.rstrip().endswith(("…", "..."))


def simili(a: str, b: str) -> bool:
    """Due letture della stessa persona: uguali, una troncata («Rossi Ma…») o con poche lettere diverse."""
    x, y = _norm(a), _norm(b)
    if not x or not y:
        return False
    if x == y or sorted(x.split()) == sorted(y.split()):
        return True
    if (_cut(a) and y.startswith(x)) or (_cut(b) and x.startswith(y)):
        return True
    if len(x.split()) == 1 or len(y.split()) == 1:         # «Carlo» e «Carlo Rossi»
        return x.split()[0] == y.split()[0]
    return SequenceMatcher(None, x, y).ratio() >= 0.75


def pulita(people: list[dict]) -> list[dict]:
    """Senza le sole iniziali di chi ha la camera spenta («GB»): non sono un nome."""
    return [p for p in people if p["nome"].strip() and not re.fullmatch(r"[A-ZÀ-Ý]{1,3}", p["nome"].strip())]


def unisci(letture: list[list[dict]]) -> tuple[list[dict], list[str]]:
    """(partecipanti, nomi dubbi): una persona per gruppo di letture simili, con la grafia più votata. È
    dubbio il nome che nessuna seconda lettura conferma. Le letture vuote (a volte Claude descrive i riquadri
    ma lascia vuoto l'elenco) non contano."""
    letture = [x for x in map(pulita, letture) if x]
    groups: list[list[tuple[int, dict]]] = []
    for k, people in enumerate(letture):
        for p in people:
            free = [g for g in groups if all(i != k for i, _ in g)]
            home = next((g for g in free if any(_norm(q["nome"]) == _norm(p["nome"]) for _, q in g)), None) or \
                next((g for g in free if any(simili(q["nome"], p["nome"]) for _, q in g)), None)
            if home is None:
                groups.append([(k, p)])
            else:
                home.append((k, p))
    out, doubt = [], []
    for g in groups:
        votes: dict[str, list[dict]] = {}
        for _, p in g:
            votes.setdefault(" ".join(sorted(_norm(p["nome"]).split())), []).append(p)
        # a parità di voti la forma più completa («Carlo Rossi» invece di «Carlo» o «Rossi Ca…»)
        best = max(votes.values(), key=lambda v: (len(v), not _cut(v[0]["nome"]), len(_norm(v[0]["nome"]).split())))
        note = max((p.get("note", "") for p in best), key=len)
        out.append({**best[0], "note": note})
        if len(best) < 2:
            doubt.append(best[0]["nome"])
    return out, doubt
