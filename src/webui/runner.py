"""Subprocess lifecycle for ``av1-encode``.

The encoder is run as a subprocess (not imported): its logger is a module-level
singleton whose handlers are cleared on every ``configure_logging``, and its
``cli()`` calls ``sys.exit()`` via ``@exception_handler``. A subprocess isolates
logging/crashes and is cleanly cancellable.

Progress comes from the per-job ``job.log`` (the encoder's ``[general].log_file``
FileHandler). The subprocess's own stdout/stderr is captured separately to
``console.log`` so early crashes (before logging is configured) are not lost.
"""

from __future__ import annotations

import os
import shlex
import signal
import subprocess
from pathlib import Path

from . import settings

IS_WINDOWS = os.name == "nt"


def build_argv(settings_toml: Path) -> list[str]:
    """``av1-encode -c <settings.toml>`` (no ``-i``; the encoder hoists paths)."""
    base = shlex.split(settings.encode_cmd(), posix=not IS_WINDOWS)
    return [*base, "-c", str(settings_toml)]


def start(settings_toml: Path, console_log: Path) -> subprocess.Popen:
    """Launch the encoder in its own process group with combined output captured."""
    argv = build_argv(settings_toml)
    console_log.parent.mkdir(parents=True, exist_ok=True)
    out = open(console_log, "w", encoding="utf-8", errors="replace")
    kwargs: dict = {}
    if IS_WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    else:
        kwargs["start_new_session"] = True  # setsid: child leads its own process group
    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            cwd=str(settings_toml.parent),
            **kwargs,
        )
    finally:
        out.close()  # child inherited its own dup; release the parent handle
    return proc


def terminate_tree(proc: subprocess.Popen, timeout: float = 8.0) -> None:
    """Kill the process and any grandchildren (Av1an spawns ffmpeg/SvtAv1EncApp)."""
    if proc.poll() is not None:
        return
    if IS_WINDOWS:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
        )
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            pass
        return
    try:
        pgid = os.getpgid(proc.pid)
    except ProcessLookupError:
        return
    try:
        os.killpg(pgid, signal.SIGTERM)
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    except ProcessLookupError:
        pass


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    if IS_WINDOWS:
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True
        )
        return str(pid) in out.stdout
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True
