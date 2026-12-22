"""Data e ora di una registrazione, dal nome del file o dai suoi dati, dicendo se sono certe.

Un file scaricato da Teams o Meet ha come data di modifica quella dello scaricamento, e anche per un file
mai spostato quella è l'ora in cui la registrazione è **finita**: la data di modifica è l'ultima risorsa, si
dichiara incerta e non dà mai l'ora."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

SALVATO = "da verificare: il file non dice quando è stata registrata, è la data in cui è stato salvato"
WHATSAPP = "da verificare: è la data in cui WhatsApp ha inviato o salvato il file"
ORA = "ora da verificare"

D = r"(?<!\d)(20\d\d)[-_./ ]?(0[1-9]|1[0-2])[-_./ ]?(0[1-9]|[12]\d|3[01])"       # 2026-06-18, 20260618, 2026_06_18
T = r"([01]\d|2[0-3])[-_.: ]?([0-5]\d)(?:[-_.: ]?([0-5]\d))?(?!\d)"                # 14-35-18, 143518, 14_35
SEP = r"(?:[-_ T.,]{1,3}|\s+(?:at|alle(?: ore)?|ore)\s+)"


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


def dal_nome(stem: str, created: datetime | None = None) -> Quando | None:
    """`created`: `creation_time` del file in ora locale, se c'è: serve a riconoscere i nomi in UTC."""
    if re.search(r"WhatsApp|-WA\d+", stem, re.I):
        m = re.search(D, stem)
        t = _local(*m.groups()) if m else None
        return Quando(t, False, WHATSAPP) if t else None
    # fuso scritto nel nome: Zoom «GMT20260618-123518», Teams «20260618_123518UTC», Pixel «PXL_20260618_123518123»
    for rx in (r"GMT(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)", r"(\d{4})(\d\d)(\d\d)_(\d\d)(\d\d)(\d\d)UTC",
               r"PXL_(\d{4})(\d\d)(\d\d)_(\d\d)(\d\d)(\d\d)\d*"):
        m = re.search(rx, stem)
        t = _local(*m.groups(), tz=timezone.utc) if m else None
        if t:
            return Quando(t, True)
    m = re.search(D + SEP + T, stem)
    if m:
        t = _local(*m.groups())
        if t:
            tail = stem[m.end():m.end() + 12]
            z = re.match(r"\s*(?:UTC|GMT)\s*(?:([+-])(\d{1,2})(?:[:_]?(\d\d))?)?", tail)
            if z:       # Meet «(2026-06-18 at 14_35 GMT+2)»
                off = timedelta(hours=int(z[2] or 0), minutes=int(z[3] or 0)) * (-1 if z[1] == "-" else 1)
                t = _local(*m.groups(), tz=timezone(off)) or t
            elif re.match(r"\s*(?!CES?T\b)[A-Z]{3,4}\b", tail):     # sigla di un altro fuso (EST, PST…)
                return Quando(t, False, ORA)
            elif created:
                # nome in UTC senza dirlo (Teams di qualche anno fa): coincide con l'ora di creazione in UTC
                utc = _local(*m.groups(), tz=timezone.utc)
                if utc and abs(utc - created) < timedelta(minutes=2) <= abs(t - created):
                    t = utc
            return Quando(t, True)
    m = re.search(D + r"(?!\d)", stem)
    t = _local(*m.groups()) if m else None
    return Quando(t, False) if t else None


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
    return t, Quando(t, False, ORA)


def quando(path: Path) -> Quando:
    path = Path(path)
    created, from_file = _dal_file(path)
    # Zoom salva sul PC «2026-06-18 14.35.18 Titolo\video1234.mp4»: la data è nella cartella
    parent = dal_nome(path.parent.name, created) if re.search(r"^(video|audio|zoom)", path.stem, re.I) else None
    found = dal_nome(path.stem, created) or (parent if parent and parent.ora else None) or from_file
    if found:
        return found
    return Quando(datetime.fromtimestamp(path.stat().st_mtime), False, SALVATO)
