"""Config-form routes: render the form (from the seed TOML) and enqueue a job."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config_form
from .. import jobs as jobs_mod
from ..auth import get_current_user
from ..templating import templates

router = APIRouter()

# Sections shown up front; everything else collapses under "Advanced".
PRIMARY_SECTIONS = ["general", "video", "video.params", "audio", "mux"]


def _split_groups(groups: dict[str, list]) -> tuple[list, list]:
    primary = [(s, groups[s]) for s in PRIMARY_SECTIONS if s in groups]
    advanced = [(s, f) for s, f in groups.items() if s not in PRIMARY_SECTIONS]
    return primary, advanced


def _render_form(request: Request, *, form: dict, submitted: bool, error: str | None):
    groups = config_form.build_groups()
    primary, advanced = _split_groups(groups)
    return templates.TemplateResponse(
        request,
        "new_job.html",
        {
            "primary_groups": primary,
            "advanced_groups": advanced,
            "form": form,
            "submitted": submitted,
            "error": error,
        },
    )


@router.get("/jobs/new", response_class=HTMLResponse)
def new_job_form(request: Request, _user=Depends(get_current_user)):
    return _render_form(request, form={}, submitted=False, error=None)


@router.post("/jobs")
async def create_job(request: Request, _user=Depends(get_current_user)):
    raw = dict(await request.form())
    name = (raw.pop("__name", "") or "").strip() or None

    fields = config_form.build_fields()
    try:
        config = config_form.coerce_form(raw, fields)
    except config_form.FormError as exc:
        return _render_form(request, form=raw, submitted=True, error=str(exc))

    # Validate the merged config before queueing (best-effort: skipped when the
    # encoder's defaults.toml is not installed).
    with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False, encoding="utf-8") as tmp:
        tmp.write(config_form.to_toml(config))
        tmp_path = Path(tmp.name)
    try:
        result = config_form.validate(tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    if not result.ok:
        return _render_form(request, form=raw, submitted=True, error=result.message)

    job_id = jobs_mod.create_job(name, config)
    return RedirectResponse(url=f"/jobs/{job_id}", status_code=303)
