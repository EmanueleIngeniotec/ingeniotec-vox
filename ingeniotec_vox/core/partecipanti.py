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


def chiave(name: str) -> str:
    """Stesso nome a meno di maiuscole, accenti e ordine («ROSSI Carlo» e «Carlo Rossi»)."""
    return " ".join(sorted(_norm(name).split()))


def presente(name: str, people: list[str]) -> bool:
    """`name` è uno dei nomi letti nella riunione? Vale anche più corto, più lungo o troncato."""
    want = _norm(name).split()
    for p in people:
        have = _norm(p).split()
        if not want or not have:
            continue
        if set(want) <= set(have) or set(have) <= set(want):
            return True
        if _cut(p):         # «Carlo Ros…», «Rossi Ca…»: parole intere più l'inizio di un'altra
            rest = [w for w in want if w not in have[:-1]]
            if set(have[:-1]) <= set(want) and any(w.startswith(have[-1]) for w in rest):
                return True
        if len(want) > 1 and len(have) > 1 and SequenceMatcher(None, " ".join(sorted(want)), " ".join(sorted(have))).ratio() >= 0.9:
            return True
    return False


def pulita(people: list[dict]) -> list[dict]:
    """Senza le sole iniziali di chi ha la camera spenta («GB»): non sono un nome."""
    return [p for p in people if p["nome"].strip() and not re.fullmatch(r"[A-ZÀ-Ý]{1,3}", p["nome"].strip())]


def unisci(letture: list[list[dict]]) -> tuple[list[dict], list[str]]:
    """(partecipanti, nomi dubbi): una persona per gruppo di letture simili, con la grafia più votata. È
    dubbio il nome che nessuna seconda lettura conferma. Le letture vuote (a volte Claude descrive i riquadri
    ma lascia vuoto l'elenco) non contano."""
    letture = [x for x in map(pulita, letture) if x]
    # due grafie viste insieme in una stessa lettura sono due persone («Marco Neri» e «Marco Verdi»)
    apart = {frozenset((chiave(p["nome"]), chiave(q["nome"]))) for x in letture for p in x for q in x if p is not q}
    groups: list[list[tuple[int, dict]]] = []

    def names(g) -> list[str]:
        return [chiave(q["nome"]) for _, q in g]
    for k, people in enumerate(letture):
        left = []
        for p in people:            # prima i nomi identici …
            free = [g for g in groups if chiave(p["nome"]) in names(g) and all(i != k for i, _ in g)]
            if free:
                max(free, key=lambda g: names(g).count(chiave(p["nome"]))).append((k, p))
            else:
                left.append(p)
        for p in left:              # … poi quelli letti in modo un po' diverso
            home = next((g for g in groups if all(i != k for i, _ in g)
                         and any(simili(q["nome"], p["nome"]) for _, q in g)
                         and not any(frozenset((n, chiave(p["nome"]))) in apart for n in names(g))), None)
            if home is None:
                groups.append([(k, p)])
            else:
                home.append((k, p))
    out, doubt = [], []
    for g in groups:
        votes: dict[str, list[dict]] = {}
        for _, p in g:
            votes.setdefault(chiave(p["nome"]), []).append(p)
        # a parità di voti la forma più completa («Carlo Rossi» invece di «Carlo» o «Rossi Ca…»)
        best = max(votes.values(), key=lambda v: (len(v), not _cut(v[0]["nome"]), len(_norm(v[0]["nome"]).split())))
        note = max((p.get("note", "") for p in best), key=len)
        out.append({**best[0], "note": note})
        if len(best) < 2:
            doubt.append(best[0]["nome"])
    return out, doubt
