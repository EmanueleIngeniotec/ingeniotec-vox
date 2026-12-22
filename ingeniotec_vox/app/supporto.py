"""Segnalazione dei problemi (issue su GitHub già compilata) e controllo delle nuove versioni."""

import json
import platform
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .. import REPO_URL, __version__

API_LATEST = REPO_URL.replace("https://github.com/", "https://api.github.com/repos/") + "/releases/latest"
MAX_URL = 7000          # GitHub rifiuta indirizzi troppo lunghi: il log si accorcia per starci
LOG_LINES = 40


# errori il cui messaggio aiuta a capire e, ripulito, non porta contenuti; degli altri si dà solo il tipo
# (un «KeyError: 'Mario Rossi'» o un «ValueError» possono citare qualunque testo)
KNOWN = {"ClaudeError", "ClaudeLimitError", "PdfError", "RegistrazioneError", "RuntimeError", "OSError",
         "FileNotFoundError", "PermissionError", "FileExistsError", "ConnectionError", "TimeoutError",
         "TimeoutExpired", "JSONDecodeError", "com_error", "MemoryError", "ImportError", "ModuleNotFoundError"}
STAMP = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d  ")
FINAL = re.compile(r"^((?:[A-Za-z_]\w*\.)*([A-Za-z_]\w*(?:Error|Exception|Interrupt|Exit|Expired|error)))(?::\s*(.*))?$")
FRAME = re.compile(r'^\s*File "([^"]+)", line (\d+)(?:, in (.+))?$')


def pulisci(msg: str) -> str:
    """Messaggio d'errore senza ciò che può essere riservato: testi tra virgolette, percorsi, indirizzi."""
    msg = msg.splitlines()[0] if msg else ""
    # ciò che dice Claude Code è testo libero: resta il codice numerico, se c'è
    m = re.match(r"(Errore da Claude|Risposta non valida da Claude Code)\b(.*)", msg)
    if m:
        code = re.search(r"\b(?:codice )?(\d{1,3})\b", m[2])
        return m[1] + (f" ({code[1]})" if code else "")
    msg = re.sub(r"«[^»]*(»|$)|“[^”]*(”|$)|\"[^\"]*(\"|$)|(?<![A-Za-zÀ-ÿ])'(?:[^']|(?<=[A-Za-zÀ-ÿ])'(?=[A-Za-zÀ-ÿ]))*('|$)",
                 "<…>", msg)
    msg = re.sub(r"(?i)(?:\b[a-z]:[\\/]|\\\\|//|\bfile:).*$", "<percorso>", msg)
    msg = re.sub(r"\S+@\S+", "<mail>", msg)
    return msg[:200]


def errori(text: str, n: int) -> str:
    """Solo gli errori di un log: la segnalazione è pubblica, il resto del log contiene nomi e frasi del
    report. Restano il tipo di errore, il messaggio ripulito e i punti del programma (file e riga)."""
    out, inside = [], False
    for line in text.splitlines():
        body = STAMP.sub("", line)
        if body != line:
            inside = False
            m = FINAL.match(body.removeprefix("ERRORE: ")) if body.startswith("ERRORE: ") else None
            if m:
                out.append("ERRORE: " + _final(m))
            continue
        if line.startswith("Traceback (most recent call last)"):
            inside = True
            out.append(line)
            continue
        if not inside:
            continue
        m = FRAME.match(line)
        if m:
            p = m[1].replace("\\", "/")
            p = p[p.rindex("ingeniotec_vox/"):] if "ingeniotec_vox/" in p else p.rsplit("/", 1)[-1]
            out.append(f'  File "{p}", line {m[2]}, in {m[3] or "?"}')
            continue
        m = FINAL.match(line)
        if m:
            out.append(_final(m))
            inside = False
    return "\n".join(out[-n:])


def _final(m) -> str:
    return m[1] + (f": {pulisci(m[3])}" if m[3] and m[2] in KNOWN else "")


def _read(path: Path | None) -> str:
    try:
        return path.read_text("utf-8", errors="replace") if path and path.is_file() else ""
    except OSError:
        return ""


def issue_url(job_log: Path | None, gui_log: Path | None, context: str = "") -> str:
    title = f"[{__version__}] "
    def body(n: int) -> str:
        parts = [
            "**Cosa stavi facendo e cosa è successo?**\n\n(scrivi qui)\n",
            f"**Versione:** {__version__} · Windows {platform.release()} ({platform.version()}) · "
            f"Python {sys.version.split()[0]}",
        ]
        if context:
            parts.append(f"**Situazione:** {context}")
        job = errori(_read(job_log), n)
        if job:
            parts.append(f"**Errori nel log del lavoro:**\n```\n{job}\n```")
        gui = errori(_read(gui_log), max(n // 2, 1))
        if gui:
            parts.append(f"**Errori della finestra:**\n```\n{gui}\n```")
        parts.append("_Prima di inviare controlla che il log non contenga dati riservati._")
        return "\n\n".join(parts)
    n = LOG_LINES
    while True:
        url = f"{REPO_URL}/issues/new?" + urllib.parse.urlencode({"title": title, "body": body(n)})
        if len(url) <= MAX_URL or n <= 2:
            return url
        n //= 2


def _version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


def latest_release(timeout: float = 5.0) -> dict | None:
    """Ultima release pubblicata su GitHub se più nuova di questa, altrimenti None (anche se
    non ci sono release). Senza rete solleva un'eccezione: chi chiama decide se tacere."""
    req = urllib.request.Request(API_LATEST, headers={"Accept": "application/vnd.github+json",
                                                       "User-Agent": "Ingeniotec-Vox"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:      # nessuna release pubblicata
            return None
        raise
    tag = data.get("tag_name", "")
    if _version_tuple(tag) > _version_tuple(__version__):
        return {"versione": tag.lstrip("vV"), "url": data.get("html_url") or f"{REPO_URL}/releases"}
    return None
