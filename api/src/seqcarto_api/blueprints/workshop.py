"""Headings set by hand on the workshop page (/werkstatt): the form of a
piece of music. Everybody has their own. The pieces themselves are files the
dev server serves; the API knows only their names."""

from __future__ import annotations

import math
import re
import uuid

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import select

from ..database import get_session
from ..models import User, WorkshopForm

bp = Blueprint("workshop", __name__, url_prefix="/api/workshop")

WORK = re.compile(r"[a-z0-9-]{1,64}")
# web/src/app/pages/werkstatt/form.ts has the same list
STYLES = {f"Thema {c}" for c in "ABCDEFGH"} | {
    "Exposition", "Durchführung", "Reprise", "Trio", "Coda",
    "Einleitung", "Überleitung", "Ritornell", "Episode", "Variation", "Zwischenspiel", "Schlussgruppe",
}
MOST_HEADINGS, LONGEST_TITLE = 2000, 80


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def clean_form(raw) -> dict | None:
    """The form with nothing else in it, or None if it is none: headings in
    order, each with its place, style and (maybe empty) title. None of them
    is a form too: somebody took them all away."""
    if not isinstance(raw, dict) or not isinstance(raw.get("headings"), list) or len(raw["headings"]) > MOST_HEADINGS:
        return None
    headings, last = [], (0.0, "")
    for h in raw["headings"]:
        if not isinstance(h, dict) or not _number(h.get("start")) or h["start"] < last[0]:
            return None
        style, title = h.get("style"), h.get("title", "")
        if not isinstance(style, str) or style not in STYLES or (h["start"], style) == last:
            return None
        if not isinstance(title, str) or len(title) > LONGEST_TITLE:
            return None
        last = (h["start"], style)
        headings.append({"start": h["start"], "style": style, "title": title.strip()})
    return {"headings": headings}


def _mine(session, work: str) -> WorkshopForm | None:
    return session.scalar(
        select(WorkshopForm).where(WorkshopForm.user_id == uuid.UUID(get_jwt_identity()), WorkshopForm.work == work)
    )


def _work(raw) -> str | None:
    return raw if isinstance(raw, str) and WORK.fullmatch(raw) else None


@bp.get("/form")
@jwt_required()
def read_form():
    work = _work(request.args.get("work"))
    found = _mine(get_session(), work) if work else None
    return jsonify(form=found.form if found else None)


@bp.put("/form")
@jwt_required()
def write_form():
    body = request.get_json(force=True, silent=True)
    body = body if isinstance(body, dict) else {}
    work, form = _work(body.get("work")), clean_form(body.get("form"))
    if work is None or form is None:
        return jsonify(error="invalid work or form"), 400
    session = get_session()
    if session.get(User, uuid.UUID(get_jwt_identity())) is None:
        return jsonify(error="no such user"), 401
    found = _mine(session, work)
    if found:
        found.form = form
    else:
        session.add(WorkshopForm(user_id=uuid.UUID(get_jwt_identity()), work=work, form=form))
    session.commit()
    return jsonify(form=form)


@bp.delete("/form")
@jwt_required()
def delete_form():
    """Back to the headings the piece brings."""
    work = _work(request.args.get("work"))
    session = get_session()
    found = _mine(session, work) if work else None
    if found:
        session.delete(found)
        session.commit()
    return "", 204
