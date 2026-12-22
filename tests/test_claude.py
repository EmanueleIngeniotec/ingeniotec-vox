"""Modello, ambiente e avviso di aggiornamento di Claude (0.1.5).

    .venv\\Scripts\\python tests\\test_claude.py

Nessuna richiesta vera a Claude: il processo è simulato.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingeniotec_vox.core import claude, env_check  # noqa: E402
from ingeniotec_vox.core.jobs import Job  # noqa: E402


def fake_run(model_usage: dict, seen: dict):
    def run(args, prompt, timeout, cwd):
        seen["args"], seen["env"] = args, claude._env()
        if "--append-system-prompt-file" in args:
            seen["rules"] = Path(args[args.index("--append-system-prompt-file") + 1]).read_text("utf-8")
        ev = {"type": "result", "result": "", "structured_output": {"ok": True}, "modelUsage": model_usage}
        return subprocess.CompletedProcess(args, 0, json.dumps(ev), "")
    return run


def with_fake(model_usage, fn):
    seen: dict = {}
    old = (claude._call, claude.claude_exe, claude.limit_reached, claude.claude_version)
    claude._call = fake_run(model_usage, seen)
    claude.claude_exe, claude.limit_reached = (lambda: "claude"), (lambda: None)
    claude.claude_version = lambda: "9.9.9"
    try:
        fn(seen)
    finally:
        claude._call, claude.claude_exe, claude.limit_reached, claude.claude_version = old


def test_modello_ed_effort() -> None:
    os.environ["ANTHROPIC_DEFAULT_OPUS_MODEL"] = "claude-opus-4-1"
    os.environ["CLAUDE_CODE_EFFORT_LEVEL"] = "low"
    os.environ["ANTHROPIC_API_KEY"] = "sk-finta"

    def check(seen):
        res = claude.run("ciao", schema={"type": "object"}, system_prompt="Regola 1\nRegola 2", tools=["Read", "WebSearch"])
        assert seen["rules"] == "Regola 1\nRegola 2" and not any("\n" in x for x in seen["args"]), "niente a capo"
        a = seen["args"]
        assert a[a.index("--model") + 1] == "opus" and a[a.index("--effort") + 1] == "high"
        assert a[a.index("--setting-sources") + 1] == "" and "--strict-mcp-config" in a
        assert not set(claude.OVERRIDES) & {k.upper() for k in seen["env"]}, "variabili che prevalgono"
        assert a[a.index("--allowedTools") + 1] == "Read(./**),WebSearch" and a[a.index("--tools") + 1] == "Read,WebSearch"
        assert "PATH" in {k.upper() for k in seen["env"]}
        assert res.model == "claude-opus-9-1"
    try:
        with_fake({"claude-haiku-9": {"costUSD": 0.001, "outputTokens": 900},
                   "claude-opus-9-1": {"costUSD": 0.4, "outputTokens": 500}}, check)
    finally:
        for k in claude.OVERRIDES:
            os.environ.pop(k, None)
    # nel codice nessun numero di versione: resterebbe indietro al prossimo Opus
    assert not any(ch.isdigit() for ch in claude.MODEL)


def test_claude_rovinato_o_bloccato() -> None:
    with tempfile.TemporaryDirectory() as d:
        bad = Path(d) / "claude.exe"
        bad.write_bytes(b"non un programma")
        old = env_check.claude_exe
        env_check.claude_exe = lambda: str(bad)
        try:
            ch = env_check.check_claude()
            assert ch.name == "Claude Code" and not ch.ok and "Installa e collega" in ch.message
        finally:
            env_check.claude_exe = old
        try:
            claude._call([str(bad)], "", 5, None)
            raise AssertionError("nessun errore")
        except claude.ClaudeError as exc:
            assert "non si avvia" in str(exc)
        # tempo scaduto con un processo figlio, come nello shim di npm: si chiude tutto e subito
        shim = Path(d) / "lento.cmd"
        shim.write_text(f'@"{sys.executable}" -c "import time; time.sleep(30)"\n')
        t0 = time.time()
        try:
            claude._call([str(shim)], "", 2, None)
            raise AssertionError("nessun errore")
        except claude.ClaudeError as exc:
            assert "entro 2 s" in str(exc) and time.time() - t0 < 12, time.time() - t0


def test_npm_e_rete_aziendale() -> None:
    with tempfile.TemporaryDirectory() as d:
        shim = Path(d) / "claude.cmd"
        shim.write_text("x")
        assert env_check._native(str(shim)) == str(shim), "senza il programma vero resta lo shim"
        real = Path(d) / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        real.parent.mkdir(parents=True)
        real.write_text("x")
        assert env_check._native(str(shim)) == str(real)
        (Path(d) / "settings.json").write_text(json.dumps({"env": {
            "HTTPS_PROXY": "http://proxy:8080", "ANTHROPIC_API_KEY": "sk-finta"}}))
        os.environ["CLAUDE_CONFIG_DIR"] = d
        old = os.environ.pop("HTTPS_PROXY", None)
        try:
            env = claude._env()
            assert env["HTTPS_PROXY"] == "http://proxy:8080" and "ANTHROPIC_API_KEY" not in env
        finally:
            os.environ.pop("CLAUDE_CONFIG_DIR")
            if old:
                os.environ["HTTPS_PROXY"] = old


def test_modello_nel_log() -> None:
    with tempfile.TemporaryDirectory() as d:
        job = Job(Path(d), echo=lambda *_: None)

        def check(_seen):
            for _ in range(3):
                claude.log_model(job, claude.run("ciao"))
        with_fake({"claude-sonnet-9": {"costUSD": 1}}, check)
        log = job.path("vox.log").read_text("utf-8")
        assert log.count("modello claude-sonnet-9, effort high, Claude Code 9.9.9") == 1, log
        assert "ATTENZIONE: ha risposto claude-sonnet-9" in log
        assert job.load("lavoro.json")["modello"] == "claude-sonnet-9"


def test_avviso_di_aggiornamento() -> None:
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / "claude.exe"
        exe.write_text("x")
        old, env = env_check.claude_exe, os.environ.get("LOCALAPPDATA", "")
        env_check.claude_exe = lambda: str(exe)
        os.environ["LOCALAPPDATA"] = d
        try:
            assert env_check.check_claude_update() is None, "appena installato"
            t = time.time() - 60 * 86400
            os.utime(exe, (t, t))
            ch = env_check.check_claude_update()
            assert ch and not ch.ok and not ch.blocking, "vecchio: avvisa ma non blocca"
            stamp = env_check._update_stamp()
            stamp.parent.mkdir()
            stamp.write_text("9.9.9")
            assert env_check.check_claude_update() is None, "già all'ultima versione disponibile"
            stamp.write_text("9.9.9\n10.0.0\n")
            assert env_check.check_claude_update() is None, "WinGet indietro: si riprova dopo una settimana"
            week = time.time() - 8 * 86400
            os.utime(stamp, (week, week))
            assert env_check.check_claude_update()
            stamp.write_text("10.0.0\n10.0.0\n")
            os.utime(stamp, (week, week))
            assert env_check.check_claude_update() is None, "aggiornato: se ne riparla tra 45 giorni"
            env_check.claude_exe = lambda: None
            assert env_check.check_claude_update() is None, "non installato: c'è già l'altro avviso"
        finally:
            env_check.claude_exe = old
            os.environ["LOCALAPPDATA"] = env


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
