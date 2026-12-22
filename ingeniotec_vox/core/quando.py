"""Data e ora di una registrazione, dal nome del file o dai suoi dati, dicendo se sono certe.

Sono **certe** solo le marche che scrivono i programmi (data con ore, minuti e secondi, oppure con il fuso
orario: OBS, Teams, Meet, Zoom, telefoni). Un nome scritto a mano può contenere qualunque cosa («SAL del
17-09-2026», «ore 14-16», «1700 kVA»): se ne propone la data, e ciò che non è chiaro si dichiara «da
verificare» invece di indovinare.

Un file scaricato ha come data di modifica quella dello scaricamento, e anche per un file mai spostato quella
è l'ora in cui la registrazione è **finita**: è l'ultima risorsa, e non dà mai l'ora."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

SALVATO = "da verificare: il file non dice quando è stata registrata, è la data in cui è stato salvato"
WHATSAPP = "da verificare: è la data in cui WhatsApp ha inviato o salvato il file"
ORA = "ora da verificare"
PIU_DATE = "da verificare: nel nome del file ci sono più date"
NOME = "da verificare: è la data scritta nel nome del file"
FILE = "da verificare: sono la data e l'ora scritte nel file da chi l'ha creato o convertito"

ISO = r"(?<!\d)(?P<a>20\d\d)(?P<s>[-_./]?)(?P<m>0[1-9]|1[0-2])(?P=s)(?P<g>0[1-9]|[12]\d|3[01])"      # 2026-06-18
ITA = r"(?<!\d)(?P<g>0?[1-9]|[12]\d|3[01])(?P<s>[-_./ ])(?P<m>0?[1-9]|1[0-2])(?P=s)(?P<a>20\d\d)"      # 18.06.2026
FRA = r"(?:[ _T,-]{1,3}|\s*\(?\s*(?:at|alle(?: ore)?|ore)\s+)"
# 14-35-18, 143518; sei cifre attaccate seguite da una parola minuscola sono una quantità («100000 euro»)
COMPLETA = (r"(?:(?P<h>\d{1,2})(?P<t>[-_.:])(?P<n>[0-5]\d)(?P=t)(?P<x>[0-5]\d)|"
            r"(?P<h2>\d\d)(?P<n2>[0-5]\d)(?P<x2>[0-5]\d)(?! ?(?-i:[a-zà-ù%€])))(?!\d)(?:[._]\d{3})?(?P<zulu>Z\b)?")
MEZZA = r"(?:\s*(?P<ap>[ap])\.?\s?m\b)?"
FUSO = (r"\s*(?P<z>UTC|GMT|CES?T|E[SD]T|C[SD]T|M[SD]T|P[SD]T|AK[SD]T|HST|BST|WES?T|EES?T|MSK|IST|JST|KST|SGT|"
        r"AE[SD]T|BRT|SAST|GST|CAT|EAT|WAT)\b(?:\s*(?P<o>[+-]\d{1,2})(?:[:_]?(?P<om>\d\d))?)?")
A_MANO = r"(?P<h>[01]?\d|2[0-3])[.:_-](?P<n>[0-5]\d)(?!\d)"


@dataclass
class Quando:
    giorno: datetime
    ora: bool                   # l'ora è nota
    nota: str = ""              # ciò che va detto al lettore («» = tutto certo)


def _local(y, mo, d, h=0, mi=0, s=0, tz=None) -> datetime | None:
    try:
        t = datetime(int(y), int(mo), int(d), int(h), int(mi), int(s or 0), tzinfo=tz)
    except ValueError:
        return None
    t = t.astimezone().replace(tzinfo=None) if tz else t
    return t if 2000 <= t.year and t < datetime.now() + timedelta(days=1) else None


def _marca(stem: str, created: datetime | None) -> Quando | None:
    """L'ultima marca scritta da un programma, se c'è: di solito sta in fondo, dopo il titolo."""
    # fuso scritto attaccato: Zoom «GMT20260618-123518», Teams «20260618_123518UTC», Pixel «PXL_20260618_123518123»
    for rx in (r"GMT(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)", r"(\d{4})(\d\d)(\d\d)_(\d\d)(\d\d)(\d\d)UTC",
               r"PXL_(\d{4})(\d\d)(\d\d)_(\d\d)(\d\d)(\d\d)\d*"):
        m = re.search(rx, stem)
        t = _local(*m.groups(), tz=timezone.utc) if m else None
        if t:
            return Quando(t, True)
    out = None
    for m in [*re.finditer(ISO + r"(?:T|" + FRA + ")" + COMPLETA + MEZZA + rf"(?:{FUSO})?", stem, re.I),
              *re.finditer(ISO + FRA + r"(?P<h>\d\d)[:_ ](?P<n>[0-5]\d)" + FUSO, stem)]:
        g = m.groupdict()
        if g.get("h2"):
            g.update(h=g["h2"], n=g["n2"], x=g["x2"])
        if g.get("zulu"):
            g.update(z="UTC", o=None, om=None)
        h = int(g["h"])
        if g.get("ap"):                         # orologio a 12 ore
            if not 1 <= h <= 12:
                continue
            h = h % 12 + (12 if g["ap"].lower() == "p" else 0)
        parts = (g["a"], g["m"], g["g"], h, g["n"], g.get("x"))
        t = _local(*parts)
        if not t:
            continue
        zone = (g.get("z") or "").upper()
        if zone in ("UTC", "GMT"):              # Meet «(2026-06-18 at 14_35 GMT+2)»
            off = int(g["o"] or 0)
            mins = int(g["om"] or 0) * (-1 if off < 0 else 1)
            t = _local(*parts, tz=timezone(timedelta(hours=off, minutes=mins))) or t
        elif zone and not zone.startswith(("CET", "CEST")):
            out = Quando(t, False, ORA)
            continue
        elif created and not zone:
            # nome in UTC senza dirlo (Teams di qualche anno fa): coincide con l'ora di creazione in UTC
            utc = _local(*parts, tz=timezone.utc)
            if utc and abs(utc - created) < timedelta(minutes=2) <= abs(t - created):
                t = utc
        out = Quando(t, True)
    return out


def dal_nome(stem: str, created: datetime | None = None) -> Quando | None:
    """`created`: `creation_time` del file in ora locale, se c'è: serve a riconoscere i nomi in UTC."""
    if not re.search(r"WhatsApp|-WA\d+", stem, re.I):
        found = _marca(stem, created)
        if found:
            return found
    days = []           # (posizione, fine, giorno)
    for m in [*re.finditer(ISO + r"(?!\d)", stem), *re.finditer(ITA + r"(?!\d)", stem)]:
        t = _local(m["a"], m["m"], m["g"])
        if t:
            days.append((m.start(), m.end(), t))
    if not days:
        return None
    _, end, day = min(days)
    if re.search(r"WhatsApp|-WA\d+", stem, re.I):
        return Quando(day, False, WHATSAPP)
    if len({t for *_, t in days}) > 1:
        return Quando(day, False, PIU_DATE)
    start = min(days)[0]
    if re.match(r"\d{8}", stem[start:]) and start and stem[start - 1] not in "-_":
        return Quando(day, False, NOME)         # «Commessa 20231105 call»: otto cifre possono essere altro
    m = re.match(FRA + A_MANO, stem[end:], re.I)
    if m:               # scritta a mano: può essere un intervallo, una quantità, una versione
        return Quando(day.replace(hour=int(m["h"]), minute=int(m["n"])), True, ORA)
    return Quando(day, False)


def _dal_file(path: Path) -> tuple[datetime | None, Quando | None]:
    """(`creation_time` in ora locale, data e ora che se ne ricavano)."""
    import av

    try:
        with av.open(str(path)) as c:
            tags = {k.lower(): v for k, v in c.metadata.items()}
            length = timedelta(microseconds=c.duration or 0)
    except (av.error.FFmpegError, OSError, ValueError):
        return None, None
    raw = tags.get("creation_time", "")
    try:
        t = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None, None
    t = _local(t.year, t.month, t.day, t.hour, t.minute, t.second, tz=t.tzinfo or timezone.utc)
    if not t:
        return None, None
    if "com.android.version" in tags:       # i telefoni scrivono la fine della ripresa
        return t, Quando(t - length, True)
    if "obs" in tags.get("encoder", "").lower() or "obs" in tags.get("encoding_tool", "").lower():
        return t, Quando(t, True)
    return t, Quando(t, False, FILE)


def quando(path: Path) -> Quando:
    path = Path(path)
    created, from_file = _dal_file(path)
    # Zoom salva sul PC «2026-06-18 14.35.18 Titolo\video1234.mp4»: la data è nella cartella
    parent = _marca(path.parent.name, created) if re.search(r"^(video|audio|zoom)", path.stem, re.I) else None
    found = dal_nome(path.stem, created)
    if found and found.nota == WHATSAPP:
        return found
    if from_file and from_file.ora and not _marca(path.stem, created):
        return from_file        # OBS o telefono, file rinominato: i dati nel file valgono più di «SAL del 15-10»
    if created and found and (found.nota == ORA or not found.nota and not found.ora) and created.date() != found.giorno.date():
        found.nota = NOME       # il file dice un altro giorno
    found = found or parent or from_file
    if found:
        return found
    return Quando(datetime.fromtimestamp(path.stat().st_mtime), False, SALVATO)
