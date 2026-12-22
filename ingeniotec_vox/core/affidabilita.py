"""Affidabilità del report: quanto ci si può fidare, e perché. La calcola Vox dai dati di ogni fase,
non Claude, che tende a dirsi sicuro. Finisce nella tabella iniziale del report."""

from .ingresso import NO_VIDEO, audio_warnings

ALTA, MEDIA, BASSA = "Alta", "Media", "Bassa"
INCERTO_MEDIA, INCERTO_BASSA = 0.05, 0.15       # quota del parlato trascritta con poca sicurezza
LINGUE = {"en": "inglese", "it": "italiano", "de": "tedesco", "fr": "francese", "es": "spagnolo",
          "pt": "portoghese", "nl": "olandese", "sv": "svedese"}
NOMI_MEDIA, NOMI_BASSA = 0.90, 0.60             # quota del parlato con un nome sicuro


def _share(segments: list[dict], test) -> float:
    total = sum(s["end"] - s["start"] for s in segments) or 1.0
    return sum(s["end"] - s["start"] for s in segments if test(s)) / total


def valuta(entry: dict, tr: dict, copertura: float | None, non_separata: str = "",
           nomi_dubbi: list[str] = (), chi_registra: str = "") -> dict:
    """{"livello", "motivi", …} da: controllo del file, trascrizione (con `persona`), quota attribuita."""
    segs = tr["segments"]
    motivi, livello = [], ALTA

    def lower(level: str, why: str) -> None:
        nonlocal livello
        motivi.append(why)
        if level == BASSA or livello == ALTA:
            livello = level

    if segs and "logprob" not in segs[0]:       # lavoro della 0.1.4 o precedente
        lower(MEDIA, "trascrizione fatta con una versione precedente di Vox, che non segnalava le frasi "
                     "poco chiare («Rifai da capo» le controlla)")
    unclear = _share(segs, lambda s: s.get("incerto"))
    if unclear >= INCERTO_MEDIA:
        lower(BASSA if unclear >= INCERTO_BASSA else MEDIA,
              f"circa il {unclear:.0%} del parlato si capisce male".replace("%", " %"))
    for w in audio_warnings(tr.get("audio") or {}):
        lower(MEDIA, w)
    for w in entry.get("avvisi", []):
        lower(MEDIA, w)

    if nomi_dubbi:
        lower(MEDIA, "nomi letti con poca sicurezza nel video, da controllare: " + ", ".join(nomi_dubbi))
    if chi_registra:
        lower(MEDIA, chi_registra + " (controlla con «Correggi nomi»)")
    if non_separata:
        lower(MEDIA, non_separata + ": ciò che ha detto chi registra può comparire sotto il nome di un altro")
    sure = None
    if copertura is None:
        lower(MEDIA, "voci non separate su questo PC: chi ha detto cosa è dedotto dal contenuto")
    else:
        sure = _share(segs, lambda s: s.get("persona") and not s.get("persona_incerta"))
        if sure < NOMI_MEDIA:
            lower(BASSA if sure < NOMI_BASSA else MEDIA,
                  f"il nome di chi parla è sicuro solo per il {sure:.0%} del parlato".replace("%", " %")
                  + ("" if NO_VIDEO in entry.get("avvisi", []) else
                     ": nel resto non si vede con certezza chi è evidenziato nella finestra della riunione"))
    end, declared = tr.get("duration") or 0, entry.get("durata") or 0
    if declared - end > max(60, 0.05 * declared):
        lower(MEDIA, "l'audio finisce prima del video: la registrazione può essere incompleta")
    return {"livello": livello, "motivi": motivi, "parlato_incerto": round(unclear, 3),
            "nomi_sicuri": None if sure is None else round(sure, 3),
            "altre_lingue": [LINGUE.get(k, k) for k, v in (tr.get("lingue") or {}).items()
                             if k != tr.get("language") and v >= 0.05]}


def testo(a: dict) -> str:
    """«Alta» riguarda l'audio e i nomi: che cosa del contenuto resta incerto lo dicono i segni «(da
    verificare)», contati qui dopo la rilettura."""
    out = f"{a['livello']}: " + ("; ".join(a["motivi"]) if a["motivi"] else "audio chiaro e persone riconosciute")
    if a.get("altre_lingue"):
        out += f". Parte della call è in {' e '.join(a['altre_lingue'])}"
    front, annex = a.get("da_verificare") or (0, 0)
    if front or annex:
        out += (f". Punti segnati «da verificare»: {front or 'nessuno'} in questo report, "
                f"{annex or 'nessuno'} nell'allegato")
    return out
