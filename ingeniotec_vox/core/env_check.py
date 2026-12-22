"""Controllo dell'ambiente al primo avvio: GPU, Claude Code, Word, disco.

Ogni controllo restituisce un `Check` con esito e messaggio in italiano
pensato per un utente non tecnico.
"""

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import cuda_dll

MIN_FREE_GB = 10
CLAUDE_MAX_DAYS = 45        # Claude Code installato da più tempo: si propone di aggiornarlo
CLAUDE_RETRY_DAYS = 7       # … o da questi, se all'ultimo tentativo WinGet non aveva ancora la versione nuova
UPDATE_CHECK = "Aggiornamento di Claude"
CREATE_NO_WINDOW = 0x08000000


@dataclass
class Check:
    name: str
    ok: bool
    message: str
    blocking: bool = True


def _run(args: list[str], timeout: int = 30, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        args, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, creationflags=CREATE_NO_WINDOW, env=env,
    )


def clean_env(names) -> dict:
    """Ambiente del processo senza le variabili indicate."""
    return {k: v for k, v in os.environ.items() if k.upper() not in names}


def check_gpu() -> Check:
    cuda_dll.register()
    try:
        import ctranslate2
        count = ctranslate2.get_cuda_device_count()
    except Exception as exc:  # DLL mancanti, driver assente
        return Check("GPU", False, f"Impossibile usare la GPU NVIDIA ({exc}). "
                     "Verificare che il driver NVIDIA sia installato e aggiornato.")
    if count == 0:
        return Check("GPU", False, "Nessuna GPU NVIDIA rilevata. "
                     "Il programma richiede una scheda NVIDIA con driver aggiornato.")
    name = gpu_name()
    return Check("GPU", True, f"GPU NVIDIA disponibile{': ' + name if name else ''}.")


def gpu_name() -> str:
    """Nome e memoria della GPU NVIDIA secondo nvidia-smi («» se non si legge)."""
    if not shutil.which("nvidia-smi"):
        return ""
    try:
        r = _run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"])
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else ""


SETUP_SCRIPT = Path(__file__).with_name("claude_setup.ps1")


def claude_exe() -> str | None:
    """`claude` dal PATH; altrimenti dove lo mette l'installer ufficiale (il PATH
    aggiornato dall'installer non arriva ai processi già aperti)."""
    exe = shutil.which("claude")
    p = Path(os.environ.get("USERPROFILE", Path.home())) / ".local" / "bin" / "claude.exe"
    if exe and p.exists() and Path(exe) != p and not _answers(exe):
        return str(p)       # copia rovinata nel PATH, reinstallata da «Installa e collega Claude»
    return _native(exe) if exe else (str(p) if p.exists() else None)


def _native(exe: str) -> str:
    """Installazione da npm: `claude.cmd` passa da cmd.exe, che tronca gli argomenti e non si riesce a
    fermare. Si usa il programma vero che sta nel pacchetto."""
    p = Path(exe)
    if p.suffix.lower() in (".cmd", ".ps1", ""):
        real = p.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if real.is_file():
            return str(real)
    return exe


@lru_cache(maxsize=4)
def _answers(exe: str) -> bool:
    try:
        return _run([exe, "--version"]).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def claude_version() -> str:
    """Versione di Claude Code installata («» se non si legge)."""
    exe = claude_exe()
    if not exe:
        return ""
    try:
        r = _run([exe, "--version"])
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip().split()[0] if r.returncode == 0 and r.stdout.strip() else ""


def _update_stamp() -> Path:
    """Scritto da `claude_setup.ps1 -Aggiorna` quando Claude è all'ultima versione disponibile."""
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Ingeniotec Vox" / "claude_aggiornato.txt"


def claude_age_days(exe: str | None = None) -> float | None:
    """Giorni dall'ultima installazione o dall'ultimo aggiornamento di Claude Code. Conta l'età e non
    un numero di versione minimo, che scritto qui diventerebbe vecchio a sua volta."""
    exe = exe or claude_exe()
    if not exe:
        return None
    times = []
    for p in (Path(exe), _update_stamp()):
        try:
            times.append(p.stat().st_mtime)
        except OSError:
            pass
    return max(0.0, (time.time() - max(times)) / 86400) if times else None


def _behind() -> bool:
    """All'ultimo «Aggiorna Claude» era uscita una versione più nuova di quella che si è potuta installare:
    nel file, seconda riga, la versione pubblicata."""
    try:
        have, *latest = _update_stamp().read_text("utf-8-sig").split()
    except (OSError, ValueError):
        return False

    def num(v):
        return tuple(int(x) for x in re.findall(r"\d+", v)[:3])
    return bool(latest) and num(latest[0]) > num(have)


def check_claude_update() -> Check | None:
    """Avviso non bloccante, per utenti non tecnici, se Claude Code non si aggiorna da molto."""
    age = claude_age_days()
    if age is None or age <= (CLAUDE_RETRY_DAYS if _behind() else CLAUDE_MAX_DAYS):
        return None
    return Check(UPDATE_CHECK, False,
                 "<b>Claude va aggiornato.</b> Vox scrive i report con Claude, un programma a parte che "
                 "va aggiornato ogni tanto: con una versione vecchia i report possono essere meno "
                 "precisi. Premi «Aggiorna Claude»: ci pensa Vox, servono un paio di minuti e internet. "
                 "I tuoi lavori e il tuo account restano come sono.", blocking=False)


def check_claude() -> Check:
    exe = claude_exe()
    if not exe:
        return Check("Claude Code", False,
                     "Claude Code non è installato. Premere «Installa e collega Claude» "
                     "(serve internet).")
    version = claude_version() or "?"
    from .claude import OVERRIDES
    try:
        status = json.loads(_run([exe, "auth", "status"], env=clean_env(OVERRIDES)).stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return Check("Claude Code", False,
                     "Claude Code è installato ma non risponde. Riavvia il PC e premi «Ricontrolla»; se non "
                     "cambia premi «Installa e collega Claude», oppure chiedi all'IT.")
    if not status.get("loggedIn"):
        return Check("Claude Code", False,
                     f"Claude Code {version} non è collegato a un account. Premere «Installa e collega Claude» "
                     "e accedere con l'account Claude aziendale.")
    who = status.get("email", "?")
    org = status.get("orgName") or "nessuna organizzazione"
    plan = status.get("subscriptionType", "?")
    return Check("Claude Code", True,
                 f"Claude Code {version}, collegato come {who} ({org}, piano {plan}).")


def check_word() -> Check:
    import winreg
    try:
        winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID").Close()
    except OSError:
        return Check("Word", False, "Microsoft Word non risulta installato: serve per creare i PDF.")
    return Check("Word", True, "Microsoft Word installato.")


def check_disk(path: Path) -> Check:
    path = path if path.exists() else Path(path.anchor or ".")
    free_gb = shutil.disk_usage(path).free / 1024**3
    if free_gb < MIN_FREE_GB:
        return Check("Disco", False, f"Spazio libero insufficiente su {path.anchor}: "
                     f"{free_gb:.1f} GB (servono almeno {MIN_FREE_GB} GB).", blocking=False)
    return Check("Disco", True, f"Spazio libero su {path.anchor}: {free_gb:.0f} GB.")


def run_all(output_dir: Path) -> list[Check]:
    checks = [check_gpu(), check_claude(), check_claude_update(), check_word(), check_disk(output_dir)]
    return [c for c in checks if c]
