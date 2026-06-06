"""Server-Sent Events: live progress fragment + byte-offset log tail.

Both endpoints poll the DB / log file on the worker's cadence. The log stream
replays from offset 0 on every (re)connection, so reloading the page re-renders
the full log.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from .. import db, presenters, settings
from .. import jobs as jobs_mod
from ..templating import templates

router = APIRouter()


def _sse(event: str, data: str) -> str:
    # Multi-line payloads are split across data: lines; the browser rejoins with \n.
    body = "".join(f"data: {line}\n" for line in data.split("\n"))
    return f"event: {event}\n{body}\n"


@router.get("/jobs/{job_id}/stream/progress")
async def progress_stream(request: Request, job_id: int):
    template = templates.get_template("_progress.html")

    async def gen():
        while True:
            if await request.is_disconnected():
                break
            row = db.get_job(job_id)
            if row is None:
                break
            fragment = template.render(job=presenters.job_view(row)).strip()
            yield _sse("progress", fragment)
            if row["status"] in db.TERMINAL:
                yield _sse("done", row["status"])
                break
            await asyncio.sleep(settings.poll_interval())

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.get("/jobs/{job_id}/stream/log")
async def log_stream(request: Request, job_id: int):
    log_path = jobs_mod.paths_for(job_id).log

    async def gen():
        offset = 0
        buf = ""
        while True:
            if await request.is_disconnected():
                break
            if log_path.exists():
                with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
                    fh.seek(offset)
                    buf += fh.read()
                    offset = fh.tell()
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    yield _sse("logline", line)

            row = db.get_job(job_id)
            if row is None or row["status"] in db.TERMINAL:
                if buf.strip():
                    yield _sse("logline", buf)
                    buf = ""
                yield _sse("end", "1")
                break
            await asyncio.sleep(settings.poll_interval())

    return StreamingResponse(gen(), media_type="text/event-stream")
