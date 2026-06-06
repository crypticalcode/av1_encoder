"""Preflight checks: does this machine have everything an encode needs?

Pure detection (``shutil.which`` / import / file existence) plus an OS-aware
remediation table. Used by the ``/setup`` page, by the ``av1-doctor`` CLI, and
by the launcher so a novice gets one screen that says exactly what to install.
"""

from __future__ import annotations

import importlib.util
import platform
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import settings

# --- check model ----------------------------------------------------------


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    category: str  # "ui" | "tool" | "resource" | "data"
    critical: bool
    fix_key: str | None = None


def _has_module(mod: str) -> bool:
    try:
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


def _which(name: str) -> str | None:
    return shutil.which(name)


def _encoder_resource(filename: str) -> Path:
    # Located next to the encoder package without importing it (cheap + safe).
    return Path(__file__).resolve().parents[1] / "encoder" / filename


def run_checks() -> list[Check]:
    checks: list[Check] = []

    # 1. Web UI Python dependencies (needed for the app itself).
    for mod, label in [
        ("fastapi", "FastAPI"),
        ("uvicorn", "Uvicorn"),
        ("jinja2", "Jinja2"),
        ("tomli_w", "tomli-w"),
        ("multipart", "python-multipart"),
    ]:
        ok = _has_module(mod)
        checks.append(
            Check(
                name=f"Python package: {label}",
                ok=ok,
                detail="installed" if ok else "missing",
                category="ui",
                critical=True,
                fix_key="web_deps",
            )
        )

    # 2. Encoder resources that the encoder cannot run without.
    for filename in ("defaults.toml", "template.vpy"):
        path = _encoder_resource(filename)
        ok = path.exists()
        checks.append(
            Check(
                name=f"Encoder resource: {filename}",
                ok=ok,
                detail=str(path) if ok else "not found — run: av1-doctor --init",
                category="resource",
                critical=True,
                fix_key="resources",
            )
        )

    # 3. External command-line tools the encode shells out to.
    for binary, fix_key in [
        ("ffmpeg", "ffmpeg"),
        ("ffprobe", "ffmpeg"),
        ("av1an", "av1an"),
        ("vspipe", "vapoursynth"),
        ("SvtAv1EncApp", "svtav1"),
    ]:
        found = _which(binary)
        checks.append(
            Check(
                name=f"Tool: {binary}",
                ok=found is not None,
                detail=found or "not found on PATH",
                category="tool",
                critical=True,
                fix_key=fix_key,
            )
        )

    # 4. VapourSynth (Python module) + source plugins (best-effort, non-fatal).
    vs_ok = _has_module("vapoursynth")
    checks.append(
        Check(
            name="VapourSynth (Python module)",
            ok=vs_ok,
            detail="importable" if vs_ok else "not importable",
            category="tool",
            critical=True,
            fix_key="vapoursynth",
        )
    )

    # 5. Writable data directory for the queue + per-job files.
    data_ok, data_detail = _data_dir_writable()
    checks.append(
        Check(
            name="Writable data directory",
            ok=data_ok,
            detail=data_detail,
            category="data",
            critical=True,
            fix_key="data_dir",
        )
    )

    return checks


def _data_dir_writable() -> tuple[bool, str]:
    path = settings.data_dir()
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True, str(path)
    except OSError as exc:
        return False, f"{path} ({exc})"


# --- summary + remediation -------------------------------------------------


def summary(checks: list[Check]) -> dict:
    critical = [c for c in checks if c.critical]
    return {
        "total": len(checks),
        "passed": sum(1 for c in checks if c.ok),
        "ready": all(c.ok for c in critical),
        "critical_failures": [c for c in critical if not c.ok],
    }


_REMEDIATION = {
    "web_deps": {
        "all": "Install the web extras: pip install -e .[web]",
    },
    "resources": {
        "all": "Generate the packaged defaults: av1-doctor --init",
    },
    "ffmpeg": {
        "Windows": "winget install Gyan.FFmpeg   (or: choco install ffmpeg-full)",
        "Darwin": "brew install ffmpeg",
        "Linux": "sudo apt install ffmpeg",
        "url": "https://ffmpeg.org/download.html",
    },
    "av1an": {
        "Windows": "scoop install av1an   (or grab the release exe and add it to PATH)",
        "Darwin": "brew install av1an",
        "Linux": "cargo install av1an   (or use your distro package)",
        "url": "https://github.com/master-of-zen/Av1an#installation",
    },
    "svtav1": {
        "Windows": "Install SVT-AV1 and put SvtAv1EncApp.exe on PATH",
        "Darwin": "brew install svt-av1",
        "Linux": "sudo apt install svt-av1   (or build from source)",
        "url": "https://gitlab.com/AOMediaCodec/SVT-AV1",
    },
    "vapoursynth": {
        "Windows": "Install VapourSynth (installer) + source plugins (BestSource/FFMS2/L-SMASH)",
        "Darwin": "brew install vapoursynth",
        "Linux": "sudo apt install vapoursynth   (plus a source plugin)",
        "url": "https://www.vapoursynth.com/doc/installation.html",
    },
    "data_dir": {
        "all": "Set AV1WEB_DATA to a folder you can write to.",
    },
}


def remediation(fix_key: str | None, system: str | None = None) -> dict:
    """Return ``{"text": ..., "url": ...}`` remediation for a check."""
    if not fix_key or fix_key not in _REMEDIATION:
        return {"text": "", "url": None}
    entry = _REMEDIATION[fix_key]
    system = system or platform.system()
    text = entry.get(system) or entry.get("all") or ""
    return {"text": text, "url": entry.get("url")}


# --- defaults initialisation ----------------------------------------------


def init_resources() -> list[str]:
    """Ensure ``defaults.toml`` / ``template.vpy`` exist; return what was created.

    They ship with the package, so this only acts on a broken/partial install
    where the resources went missing.
    """
    created: list[str] = []
    for filename in ("defaults.toml", "template.vpy"):
        path = _encoder_resource(filename)
        if not path.exists():
            created.append(str(path))
    return created


# --- CLI -------------------------------------------------------------------


def main() -> None:
    import sys

    if "--init" in sys.argv[1:]:
        missing = init_resources()
        if missing:
            print("Missing packaged resources (reinstall av1-encoder):")
            for path in missing:
                print(f"  - {path}")
            sys.exit(1)
        print("Encoder resources present.")
        return

    checks = run_checks()
    system = platform.system()
    width = max(len(c.name) for c in checks)
    for check in checks:
        mark = "OK " if check.ok else "XX "
        print(f"[{mark}] {check.name.ljust(width)}  {check.detail}")
        if not check.ok:
            fix = remediation(check.fix_key, system)
            if fix["text"]:
                print(f"        fix: {fix['text']}")
            if fix["url"]:
                print(f"        see: {fix['url']}")

    info = summary(checks)
    print(f"\n{info['passed']}/{info['total']} checks passed.")
    if info["ready"]:
        print("Ready to encode.")
        sys.exit(0)
    print("Not ready: resolve the items marked XX above, then re-run av1-doctor.")
    sys.exit(1)


if __name__ == "__main__":
    main()
