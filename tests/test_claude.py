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
    def run(args, **kw):
        seen["args"], seen["env"] = args, kw.get("env")
        ev = {"type": "result", "result": "", "structured_output": {"ok": True}, "modelUsage": model_usage}
        return subprocess.CompletedProcess(args, 0, json.dumps(ev), "")
    return run


def with_fake(model_usage, fn):
    seen: dict = {}
    old = (claude.subprocess.run, claude.claude_exe, claude.limit_reached, claude.claude_version)
    claude.subprocess.run = fake_run(model_usage, seen)
    claude.claude_exe, claude.limit_reached = (lambda: "claude"), (lambda: None)
    claude.claude_version = lambda: "9.9.9"
    try:
        fn(seen)
    finally:
        claude.subprocess.run, claude.claude_exe, claude.limit_reached, claude.claude_version = old


def test_modello_ed_effort() -> None:
    os.environ["ANTHROPIC_DEFAULT_OPUS_MODEL"] = "claude-opus-4-1"
    os.environ["CLAUDE_CODE_EFFORT_LEVEL"] = "low"

    def check(seen):
        res = claude.run("ciao", schema={"type": "object"})
        a = seen["args"]
        assert a[a.index("--model") + 1] == "opus" and a[a.index("--effort") + 1] == "high"
        assert a[a.index("--setting-sources") + 1] == "" and "--strict-mcp-config" in a
        assert not set(claude.OVERRIDES) & {k.upper() for k in seen["env"]}, "variabili che prevalgono"
        assert "PATH" in {k.upper() for k in seen["env"]}
        assert res.model == "claude-opus-9-1"
    try:
        with_fake({"claude-haiku-9": {"costUSD": 0.001, "outputTokens": 900},
                   "claude-opus-9-1": {"costUSD": 0.4, "outputTokens": 500}}, check)
    finally:
        for k in claude.OVERRIDES:
            os.environ.pop(k)
    # nel codice nessun numero di versione: resterebbe indietro al prossimo Opus
    assert not any(ch.isdigit() for ch in claude.MODEL)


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
