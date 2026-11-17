"""Project-role authorization: every project/source/sequence/analysis
route is wrapped with this from the moment it is written, not bolted
on later -- the legacy app (server/app/routes/*.py) has no auth or
tenancy check anywhere, and that gap is exactly what we are not
repeating here."""

from __future__ import annotations

import uuid
from functools import wraps
from typing import Callable

from flask import g, jsonify
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import select

from .database import get_session
from .models import Project, ProjectMember, ProjectRole

_ROLE_RANK = {ProjectRole.READER: 0, ProjectRole.EDITOR: 1, ProjectRole.OWNER: 2}


class NotFound(Exception):
    """Raised by a resolve_project_id callable to signal the underlying
    resource (not the project) doesn't exist -- kept distinct from "no
    membership" so a 404 doesn't leak into a 403 or vice versa."""


def _default_resolve(session, **view_kwargs) -> uuid.UUID:
    raw = view_kwargs.get("project_id")
    if raw is None:
        raise NotFound()
    try:
        return uuid.UUID(raw)
    except (ValueError, AttributeError, TypeError) as exc:
        raise NotFound() from exc


def require_project_role(min_role: ProjectRole, *, resolve_project_id: Callable[..., uuid.UUID] | None = None):
    """Wrap a Flask view so it 404s on a missing project/resource, 403s
    if the current user's membership role is below min_role, and
    otherwise stashes (project, membership) on flask.g before calling
    the view.

    resolve_project_id(session, **view_kwargs) -> uuid.UUID lets a route
    keyed by a resource id (e.g. /sources/<source_id>) look up the
    owning project instead of taking project_id directly from the URL.
    """

    resolver = resolve_project_id or _default_resolve

    def decorator(view: Callable) -> Callable:
        @wraps(view)
        @jwt_required()
        def wrapped(*args, **kwargs):
            session = get_session()
            try:
                project_id = resolver(session, **kwargs)
            except NotFound:
                return jsonify(error="not found"), 404

            project = session.get(Project, project_id)
            if project is None:
                return jsonify(error="not found"), 404

            user_id = uuid.UUID(get_jwt_identity())
            membership = session.scalar(
                select(ProjectMember).where(
                    ProjectMember.project_id == project_id,
                    ProjectMember.user_id == user_id,
                )
            )
            if membership is None or _ROLE_RANK[membership.role] < _ROLE_RANK[min_role]:
                # Same response whether the project exists but the user
                # isn't a member, or the role is too low: membership in
                # someone else's project is not something to confirm.
                return jsonify(error="forbidden"), 403

            g.current_project = project
            g.current_membership = membership
            return view(*args, **kwargs)

        return wrapped

    return decorator
