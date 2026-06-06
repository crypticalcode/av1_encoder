"""The guided 'create your first encode' wizard.

A deliberately tiny form (file, quality, optional test run) that hides the
80-field advanced config. It builds a minimal config dict and reuses the normal
validate + enqueue path; the encoder's defaults fill in everything else.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config_form
from .. import jobs as jobs_mod
from ..auth import get_current_user
from ..templating import templates

router = APIRouter()

# Plain-language quality presets -> (crf, output_mode).
QUALITY_PRESETS = {
    "draft": {"crf": 35, "output_mode": "web", "label": "Draft — smallest file, fastest"},
    "balanced": {"crf": 28, "output_mode": "web", "label": "Balanced — good quality, reasonable size"},
    "archive": {"crf": 20, "output_mode": "archive", "label": "Archive — best quality, largest file"},
}


def _render(request: Request, *, form: dict, error: str | None = None):
    return templates.TemplateResponse(
        request,
        "wizard.html",
        {"presets": QUALITY_PRESETS, "form": form, "error": error},
    )


@router.get("/start", response_class=HTMLResponse)
def wizard(request: Request, _user=Depends(get_current_user)):
    return _render(request, form={"quality": "balanced", "test_run": "on"})


@router.post("/start")
async def submit(request: Request, _user=Depends(get_current_user)):
    form = dict(await request.form())
    name = (form.get("__name", "") or "").strip() or None
    input_path = (form.get("input", "") or "").strip()
    quality = form.get("quality", "balanced")
    test_run = form.get("test_run") is not None

    if not input_path:
        return _render(request, form=form, error="Please choose a video file to encode.")

    preset = QUALITY_PRESETS.get(quality, QUALITY_PRESETS["balanced"])
    config: dict = {
        "general": {"input": input_path, "output_mode": preset["output_mode"]},
        "video": {"params": {"crf": preset["crf"]}},
    }
    if test_run:
        config["general"]["test_range"] = "0:2"

    result = config_form.validate_config(config)
    if not result.ok:
        return _render(request, form=form, error=result.message)

    job_id = jobs_mod.create_job(name, config)
    return RedirectResponse(url=f"/jobs/{job_id}", status_code=303)
