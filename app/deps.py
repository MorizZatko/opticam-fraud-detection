"""Shared FastAPI helpers for the Jinja2 pages (plan section 8.1).

Provides the template engine plus a context helper that injects the
current user, role and active nav item. ``get_current_user_optional``
is re-exported so the page router has one import site for auth.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app.auth import get_current_user_optional  # noqa: F401 (re-export)
from app.models import User

#: Template directory; created in the pages step (section 11).
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def template_context(
    request: Request,
    user: User | None = None,
    active_page: str = "",
) -> dict:
    """Build the common Jinja2 context for a page render."""
    return {
        "request": request,
        "current_user": user,
        "role": getattr(user, "role", None),
        "active_page": active_page,
    }
