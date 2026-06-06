"""The /setup 'doctor' page: red/green readiness with OS-aware fixes."""

from __future__ import annotations

import platform

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from .. import doctor
from ..auth import get_current_user
from ..templating import templates

router = APIRouter()


def _rows_and_summary():
    checks = doctor.run_checks()
    system = platform.system()
    rows = []
    for check in checks:
        fix = doctor.remediation(check.fix_key, system) if not check.ok else {"text": "", "url": None}
        rows.append(
            {
                "name": check.name,
                "ok": check.ok,
                "detail": check.detail,
                "category": check.category,
                "critical": check.critical,
                "fix": fix,
            }
        )
    info = doctor.summary(checks)
    return rows, info


@router.get("/help", response_class=HTMLResponse)
def help_page(request: Request, _user=Depends(get_current_user)):
    return templates.TemplateResponse(request, "help.html", {})


@router.get("/setup", response_class=HTMLResponse)
def setup_page(request: Request, _user=Depends(get_current_user)):
    rows, info = _rows_and_summary()
    return templates.TemplateResponse(
        request,
        "setup.html",
        {"rows": rows, "ready": info["ready"], "passed": info["passed"], "total": info["total"]},
    )
