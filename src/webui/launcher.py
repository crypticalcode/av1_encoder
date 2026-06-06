"""``av1-start``: bring the whole app up with one command.

For a non-technical user this replaces the two-terminal + environment-variable
dance: it makes sure dependencies are installed, starts the background worker,
launches the web server, and opens the browser. Ctrl-C stops everything.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from . import settings

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _ensure_installed() -> None:
    """Install the app + its Python dependencies on first run."""
    try:
        import fastapi  # noqa: F401
        import scenedetect  # noqa: F401

        return
    except ImportError:
        pass
    print("First-time setup: installing the app and its Python dependencies…", flush=True)
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-e", f"{_REPO_ROOT}[web]"],
        check=True,
    )


def _browser_url() -> str:
    host = settings.host()
    shown = "127.0.0.1" if host in ("0.0.0.0", "") else host
    return f"http://{shown}:{settings.port()}"


def main() -> None:
    _ensure_installed()

    env = os.environ.copy()
    # Ensure the worker subprocess can import the package when run from source.
    src = str(_REPO_ROOT / "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")

    url = _browser_url()
    worker = subprocess.Popen([sys.executable, "-m", "webui.worker"], env=env)
    threading.Timer(2.0, lambda: webbrowser.open(url)).start()

    print(f"\n  AV1 Encoder is starting at {url}")
    print("  Your browser should open automatically. Press Ctrl-C here to stop.\n", flush=True)

    try:
        import uvicorn

        uvicorn.run(
            "webui.server:create_app",
            factory=True,
            host=settings.host(),
            port=settings.port(),
            log_level="warning",
        )
    finally:
        worker.terminate()
        try:
            worker.wait(timeout=5)
        except subprocess.TimeoutExpired:
            worker.kill()


if __name__ == "__main__":
    main()
