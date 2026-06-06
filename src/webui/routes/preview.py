"""Output preview: outputs table, thumbnails, and range-served playback."""

from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse

from .. import db, media_preview, presenters
from .. import jobs as jobs_mod
from ..auth import get_current_user
from ..templating import templates

router = APIRouter()


def _require_job(job_id: int):
    row = db.get_job(job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="job not found")
    return row


def _safe_under(directory: Path, name: str) -> Path:
    """Resolve ``name`` strictly inside ``directory`` (no path traversal)."""
    target = (directory / Path(name).name).resolve()
    if directory.resolve() not in target.parents and target.parent != directory.resolve():
        raise HTTPException(status_code=400, detail="invalid path")
    return target


@router.get("/jobs/{job_id}/outputs", response_class=HTMLResponse)
def outputs(request: Request, job_id: int, _user=Depends(get_current_user)):
    row = _require_job(job_id)
    view = presenters.job_view(row)
    paths = jobs_mod.paths_for(job_id)
    thumbs_dir = paths.root / "thumbs"

    infos = media_preview.list_outputs(view["outputs"], view["input"])
    items = []
    for info in infos:
        thumb = media_preview.make_thumbnail(info.path, thumbs_dir / f"{info.name}.jpg")
        hdr = media_preview.hdr_params(info.path)
        items.append(
            {
                "name": info.name,
                "size_bytes": info.size_bytes,
                "ratio": info.ratio,
                "has_thumb": thumb is not None,
                "hdr": ", ".join(f"{k}={v}" for k, v in hdr.items()) if hdr else None,
            }
        )

    source = view["input"]
    source_size = Path(source).stat().st_size if source and Path(source).exists() else None
    return templates.TemplateResponse(
        request,
        "outputs.html",
        {"job": view, "outputs": items, "source_size": source_size},
    )


@router.get("/jobs/{job_id}/thumb/{file}")
def thumb(job_id: int, file: str, _user=Depends(get_current_user)):
    _require_job(job_id)
    thumbs_dir = jobs_mod.paths_for(job_id).root / "thumbs"
    target = _safe_under(thumbs_dir, f"{Path(file).name}.jpg")
    if not target.exists():
        raise HTTPException(status_code=404, detail="thumbnail not found")
    return FileResponse(target, media_type="image/jpeg")


@router.get("/jobs/{job_id}/play/{file}")
def play(request: Request, job_id: int, file: str, _user=Depends(get_current_user)):
    out_dir = jobs_mod.paths_for(job_id).out_dir
    target = _safe_under(out_dir, file)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="output not found")

    file_size = target.stat().st_size
    media_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    slice_ = media_preview.parse_range(request.headers.get("range"), file_size)

    if slice_ is None:
        return FileResponse(
            target, media_type=media_type, headers={"Accept-Ranges": "bytes"}
        )

    headers = {
        "Content-Range": f"bytes {slice_.start}-{slice_.end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(slice_.length),
    }
    return StreamingResponse(
        media_preview.iter_file_range(target, slice_),
        status_code=206,
        media_type=media_type,
        headers=headers,
    )
