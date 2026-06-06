"""Job domain logic: per-job directory layout, settings.toml generation, enqueue.

A job owns ``webui_data/jobs/<id>/`` containing the generated ``settings.toml``
(with ``[general].log_file`` / ``output_dir`` forced to job-local paths), an
optional copy of ``output_modes.toml``, ``job.log`` (the event store the worker
tails), and ``out/`` (the encoder's output dir).
"""

from __future__ import annotations

import copy
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import config_form, db, settings


@dataclass
class JobPaths:
    root: Path
    settings_toml: Path
    log: Path
    out_dir: Path


def job_dir(job_id: int) -> Path:
    return settings.jobs_dir() / str(job_id)


def paths_for(job_id: int) -> JobPaths:
    root = job_dir(job_id)
    return JobPaths(
        root=root,
        settings_toml=root / "settings.toml",
        log=root / "job.log",
        out_dir=root / "out",
    )


def _materialise(job_id: int, config: dict[str, Any]) -> tuple[JobPaths, dict[str, Any]]:
    """Create the job dir and write settings.toml; return paths + final config.

    The encoder hoists ``[general].input``/``output_dir`` to top-level itself
    (config.py:78-84), so we only write the ``[general]`` keys and invoke
    ``av1-encode -c settings.toml`` with no ``-i``.
    """
    paths = paths_for(job_id)
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.out_dir.mkdir(parents=True, exist_ok=True)

    final = copy.deepcopy(config)
    general = final.setdefault("general", {})
    # Force job-local output + log so each job is isolated and the worker knows
    # exactly which file to tail. Unique out/ also avoids confusing instant
    # status=skip results (main.py:63).
    general["output_dir"] = str(paths.out_dir)
    general["log_file"] = str(paths.log)

    paths.settings_toml.write_text(config_form.to_toml(final), encoding="utf-8")

    # output_modes.toml resolves beside the -c file (config.py:51) and is
    # optional (config.py:52 only merges if it exists). Copy one in if the seed
    # has a sibling, so 'web'/'archive' modes keep working.
    seed_modes = settings.seed_toml().parent / "output_modes.toml"
    if seed_modes.exists():
        shutil.copyfile(seed_modes, paths.root / "output_modes.toml")

    return paths, final


def create_job(name: str | None, config: dict[str, Any]) -> int:
    """Insert a queued job and write its on-disk artifacts. Returns the job id."""
    input_path = config.get("general", {}).get("input")
    # Provisional insert to obtain the autoincrement id, then build the dir.
    job_id = db.insert_job(
        name=name,
        settings_path=Path(""),
        config_json=config,
        log_path=Path(""),
        input_path=input_path,
        output_dir=None,
    )
    paths, final = _materialise(job_id, config)
    db.update_job_files(
        job_id,
        settings_path=paths.settings_toml,
        log_path=paths.log,
        config_json=final,
        input_path=input_path,
        output_dir=str(paths.out_dir),
    )
    return job_id


def rerun_job(job_id: int) -> int | None:
    """Clone a job's config into a fresh queued row. Returns the new id."""
    import json

    row = db.get_job(job_id)
    if row is None:
        return None
    config = json.loads(row["config_json"])
    # Strip job-local overrides; _materialise re-applies fresh ones.
    config.get("general", {}).pop("output_dir", None)
    config.get("general", {}).pop("log_file", None)
    name = row["name"] or f"job {job_id}"
    return create_job(f"{name} (rerun)", config)
