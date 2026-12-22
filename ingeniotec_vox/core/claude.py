"""Unico punto di contatto con Claude Code CLI in modalità headless (`claude -p`).

Il prompt passa da stdin (niente limiti di lunghezza della riga di comando);
con `schema` l'output è JSON validato da Claude Code (`structured_output`).

Limiti del piano: Claude Code comunica a ogni richiesta quanto è stato usato del limite
di 5 ore e di quello settimanale (`rate_limit_event`). Arrivati a `THRESHOLD` Vox non
manda altre richieste, così non si consumano i crediti a pagamento («uso extra»)
dell'account, a meno che l'utente lo consenta (`allow_credits`).
"""

import json
import os
import re
import subprocess
import tempfile
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .env_check import CREATE_NO_WINDOW, claude_exe, claude_version, clean_env


class ClaudeError(RuntimeError):
    pass


class ClaudeLimitError(ClaudeError):
    """Limite d'uso del piano raggiunto o quasi: inutile riprovare subito.
    `credits`: l'account ha i crediti a pagamento, con cui si può continuare."""

    def __init__(self, msg: str, credits: bool = False):
        super().__init__(msg)
        self.credits = credits


@dataclass
class ClaudeResult:
    text: str
    data: dict | None
    cost_usd: float | None
    duration_ms: int | None
    raw: dict
    model: str = ""         # modello che ha davvero risposto (es. «claude-opus-5-6»)


# Fissati qui, non presi dalle impostazioni di Claude Code del PC: stessi risultati per tutti.
# "opus" è un nome generico: Claude Code lo traduce nell'Opus più recente che conosce, quindi non va
# mai scritto qui un numero di versione. Se Claude Code è vecchio, è vecchio anche l'Opus: il
# modello che risponde finisce nel log (`log_model`) e `env_check` propone di aggiornare.
MODEL = "opus"
EFFORT = "high"
# variabili tolte dall'ambiente di Claude Code: prevalgono su --model e --effort, oppure fanno pagare a
# consumo (chiave API, altri fornitori) invece di usare l'abbonamento
OVERRIDES = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "ANTHROPIC_FEDERATION_RULE_ID",
    "ANTHROPIC_ORGANIZATION_ID", "ANTHROPIC_BASE_URL", "ANTHROPIC_CUSTOM_HEADERS", "ANTHROPIC_BETAS",
    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_USE_MANTLE",
    "CLAUDE_CODE_USE_ANTHROPIC_AWS", "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD",
    "ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_SMALL_FAST_MODEL", "CLAUDE_CODE_EFFORT_LEVEL",
    "CLAUDE_CODE_DISABLE_THINKING", "CLAUDE_CODE_DISABLE_ADAPTIVE_THINKING", "MAX_THINKING_TOKENS",
    "CLAUDE_CODE_MAX_OUTPUT_TOKENS", "CLAUDE_CODE_DISABLE_1M_CONTEXT", "CLAUDE_CODE_SIMPLE", "CLAUDE_CODE_SAFE_MODE")
# rete aziendale scritta solo nelle impostazioni di Claude Code, che Vox non carica: queste servono
NETWORK = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "NODE_EXTRA_CA_CERTS", "CLAUDE_CODE_CERT_STORE",
           "CLAUDE_CODE_CLIENT_CERT", "CLAUDE_CODE_CLIENT_KEY", "CLAUDE_CODE_CLIENT_KEY_PASSPHRASE")
# niente impostazioni, CLAUDE.md, skill e server MCP dell'utente: con il report non c'entrano, ne
# cambierebbero lo stile da un PC all'altro e pesano (78.000 token a richiesta invece di 3.400)
ISOLATED = ["--setting-sources", "", "--strict-mcp-config"]


def _env() -> dict:
    env = clean_env(OVERRIDES)
    folder = Path(env.get("CLAUDE_CONFIG_DIR") or Path(env.get("USERPROFILE", Path.home())) / ".claude")
    try:
        saved = json.loads((folder / "settings.json").read_text("utf-8")).get("env", {})
        have = {k.upper() for k in env}
        env.update({k: str(v) for k, v in saved.items() if k.upper() in NETWORK and k.upper() not in have})
    except (OSError, ValueError, AttributeError):
        pass
    return env


def _call(args: list[str], prompt: str, timeout: int, cwd: Path | None) -> subprocess.CompletedProcess:
    """Come `subprocess.run`, ma allo scadere del tempo chiude tutto l'albero dei processi: con Claude
    installato da npm il primo è solo `cmd.exe`, e quello vero resterebbe appeso."""
    try:
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", cwd=cwd, env=_env(),
                                creationflags=CREATE_NO_WINDOW)
    except OSError as exc:
        raise ClaudeError(f"Claude Code non si avvia ({exc.strerror or exc}).") from exc
    try:
        out, err = proc.communicate(prompt, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                       creationflags=CREATE_NO_WINDOW)
        try:
            proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        raise ClaudeError(f"Claude non ha risposto entro {timeout} s.") from exc
    return subprocess.CompletedProcess(args, proc.returncode, out, err)


def answering_model(raw: dict) -> str:
    """Modello che ha scritto la risposta: quello con il costo più alto in `modelUsage` (Claude Code
    può usarne anche uno piccolo per compiti di servizio)."""
    usage = raw.get("modelUsage") or {}
    if not usage:
        return ""
    return max(usage, key=lambda m: ((usage[m] or {}).get("costUSD") or 0,
                                     (usage[m] or {}).get("outputTokens") or 0))


def log_model(job, res: "ClaudeResult") -> None:
    """Modello, effort e versione di Claude Code nel log e in `lavoro.json`, una volta per modello."""
    if not res.model:
        return
    with _lock:
        seen = job.__dict__.setdefault("claude_models", [])
        if res.model in seen:
            return
        seen.append(res.model)
    version = claude_version()
    job.log(f"  Claude: modello {res.model}, effort {EFFORT}, Claude Code {version or '?'}")
    if MODEL not in res.model:
        job.log(f"  ATTENZIONE: ha risposto {res.model} invece di un modello {MODEL}: il report può "
                "essere meno preciso. Aggiorna Claude dal «Controllo del PC» di Vox.")
    job.record(modello=", ".join(seen), effort=EFFORT, claude_code=version)


THRESHOLD = 0.90            # quota del limite oltre la quale non partono altre richieste
allow_credits = False       # True: si continua oltre il limite con i crediti a pagamento (--crediti)
WINDOWS = {"five_hour": "delle 5 ore"}      # gli altri (seven_day, seven_day_opus, …) sono settimanali
_lock = threading.Lock()


def _state_file() -> Path:
    """Ultimo stato dei limiti: vale anche per il lavoro successivo e per «Riprendi»."""
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Ingeniotec Vox" / "limiti.json"


def _load_state() -> dict:
    try:
        return json.loads(_state_file().read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _when(ts: float) -> str:
    d = datetime.fromtimestamp(ts)
    if d.date() == datetime.now().date():
        return f"alle {d:%H:%M}"
    return f"il {d:%d/%m} alle {d:%H:%M}"


def _note_limits(info: dict) -> None:
    """Registra lo stato dei limiti letto da un `rate_limit_event`."""
    windows = dict(info.get("unifiedWindows") or {})
    kind = info.get("rateLimitType")
    if kind and kind not in windows:
        windows[kind] = {k: info.get(k) for k in ("utilization", "resetsAt", "status")}
    with _lock:
        state = _load_state()
        # senza crediti (uso extra non attivo) non c'è nulla da proteggere; nel dubbio, sì
        state["crediti"] = info.get("overageStatus") != "rejected"
        state["in_crediti"] = bool(info.get("isUsingOverage"))
        state["letto"] = time.time()
        fin = state.setdefault("finestre", {})
        for name, w in windows.items():
            used = w.get("utilization")
            if used is None and w.get("status") == "rejected":
                used = 1.0
            if used is not None and w.get("resetsAt"):
                fin[name] = {"uso": float(used), "azzera": float(w["resetsAt"])}
        try:
            _state_file().parent.mkdir(parents=True, exist_ok=True)
            _state_file().write_text(json.dumps(state), "utf-8")
        except OSError:
            pass


_one_at_a_time = threading.Lock()
NEAR = 0.75


def near_limit() -> bool:
    now = time.time()
    with _lock:
        state = _load_state()
    return any(w["uso"] >= NEAR and w["azzera"] > now for w in state.get("finestre", {}).values())


def limit_reached() -> ClaudeLimitError | None:
    """L'errore da sollevare se un limite è a `THRESHOLD` o oltre e non è ancora azzerato."""
    with _lock:
        state = _load_state()
    now = time.time()
    credits = state.get("crediti", True)
    limit = THRESHOLD if credits else 1.0     # senza crediti si usa il piano fino in fondo
    full = [(w["azzera"], name, w["uso"]) for name, w in state.get("finestre", {}).items()
            if w["uso"] >= limit and w["azzera"] > now]
    if not full:
        # in crediti senza sapere fino a quando: lo stato vale per poco
        if state.get("in_crediti") and now - state.get("letto", 0) < 300:
            return ClaudeLimitError("Il limite d'uso di Claude è esaurito e l'account sta consumando "
                                    "crediti a pagamento: Vox si è fermato.", credits=True)
        return None
    reset, name, used = max(full)     # si riparte quando si azzera l'ultimo
    label = WINDOWS.get(name, "settimanale")
    if used >= 1:
        msg = f"Limite d'uso {label} di Claude raggiunto: si azzera {_when(reset)}."
    else:
        msg = (f"Uso di Claude al {int(used * 100)}% del limite {label} (si azzera {_when(reset)}): "
               "Vox si è fermato prima di consumare crediti a pagamento.")
    return ClaudeLimitError(msg + " Le fasi già concluse non verranno rifatte.",
                            credits=credits)


def run(prompt: str, *, schema: dict | None = None, system_prompt: str | None = None,
        tools: list[str] | None = None, add_dirs: list[Path] | None = None,
        cwd: Path | None = None, model: str = MODEL, effort: str = EFFORT,
        timeout: int = 600) -> ClaudeResult:
    exe = claude_exe()
    if not exe:
        raise ClaudeError("Claude Code non è installato.")
    if not allow_credits:
        exc = limit_reached()
        if exc:
            raise exc
    # vicino al limite una richiesta alla volta: tre insieme lo supererebbero prima di accorgersene
    with (_one_at_a_time if not allow_credits and near_limit() else nullcontext()):
        exc = None if allow_credits else limit_reached()        # le richieste in coda prima di questa
        if exc:
            raise exc
        return _run(exe, prompt, schema, system_prompt, tools, add_dirs, cwd, model, effort, timeout)


def _run(exe, prompt, schema, system_prompt, tools, add_dirs, cwd, model, effort, timeout) -> ClaudeResult:
    # stream-json: oltre al risultato arrivano gli eventi sui limiti del piano
    args = [exe, "-p", "--output-format", "stream-json", "--verbose", "--no-session-persistence",
            *ISOLATED,
            "--model", model, "--effort", effort,
            "--tools", ",".join(tools or [])]
    if tools:       # Read solo dentro la cartella del lavoro: il testo di una call non deve far aprire altro
        args += ["--allowedTools", ",".join("Read(./**)" if t == "Read" else t for t in tools)]
    if schema:
        args += ["--json-schema", json.dumps(schema)]
    for d in add_dirs or []:
        args += ["--add-dir", str(d)]
    with tempfile.TemporaryDirectory(prefix="vox_") as tmp:
        if system_prompt:       # da file: sulla riga di comando un testo di più righe può essere troncato
            rules = Path(tmp) / "istruzioni.md"
            rules.write_text(system_prompt, "utf-8", newline="\n")
            args += ["--append-system-prompt-file", str(rules)]
        proc = _call(args, prompt, timeout, cwd)

    raw = None
    for line in proc.stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        if ev.get("type") == "rate_limit_event":
            _note_limits(ev.get("rate_limit_info") or {})
        elif ev.get("type") == "result":
            raw = ev
    if raw is None:
        raise ClaudeError(f"Risposta non valida da Claude Code (codice {proc.returncode}): "
                          f"{(proc.stderr or proc.stdout).strip()[:500]}")
    if raw.get("is_error"):
        msg = str(raw.get("result") or raw.get("subtype"))
        # es. "You've hit your 5-hour limit · resets 8:30pm (Europe/Rome)"
        if raw.get("api_error") == "usage_limit_reached" or re.search(
                r"usage limit|limit reached|hit your [\w-]*\s*limit|rate limit|session limit|weekly limit",
                msg, re.I):
            exc = limit_reached()
            if exc:
                exc.credits = False     # rifiutata anche con i crediti: non resta che aspettare
                raise exc
            raise ClaudeLimitError("Limite d'uso di Claude raggiunto. Riprendere il lavoro più tardi: "
                                   f"le fasi già concluse non verranno rifatte. ({msg})")
        raise ClaudeError(f"Errore da Claude: {msg}")
    return ClaudeResult(
        text=raw.get("result", ""),
        data=raw.get("structured_output"),
        cost_usd=raw.get("total_cost_usd"),
        duration_ms=raw.get("duration_ms"),
        raw=raw,
        model=answering_model(raw),
    )
