"""Dashboard, job detail, and cancel/rerun actions."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import db, doctor, presenters
from .. import jobs as jobs_mod
from ..auth import get_current_user
from ..templating import templates

router = APIRouter()


def _views():
    return [presenters.job_view(row) for row in db.list_jobs()]


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, _user=Depends(get_current_user)):
    views = _views()
    ready = doctor.summary(doctor.run_checks())["ready"]
    return templates.TemplateResponse(
        request, "dashboard.html", {"jobs": views, "ready": ready, "has_jobs": bool(views)}
    )


@router.get("/jobs/rows", response_class=HTMLResponse)
def job_rows(request: Request, _user=Depends(get_current_user)):
    """Server-rendered tbody, polled by the dashboard."""
    return templates.TemplateResponse(request, "_job_rows.html", {"jobs": _views()})


@router.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_detail(request: Request, job_id: int, _user=Depends(get_current_user)):
    row = db.get_job(job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="job not found")
    return templates.TemplateResponse(request, "job_detail.html", {"job": presenters.job_view(row)})


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: int, _user=Depends(get_current_user)):
    db.request_cancel(job_id)
    return RedirectResponse(url=f"/jobs/{job_id}", status_code=303)


@router.post("/jobs/{job_id}/rerun")
def rerun_job(job_id: int, _user=Depends(get_current_user)):
    new_id = jobs_mod.rerun_job(job_id)
    return RedirectResponse(url=f"/jobs/{new_id or job_id}", status_code=303)
