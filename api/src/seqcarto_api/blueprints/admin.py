"""Accounts, for administrators: who may use the app at all. Who may
see or change a project is its owners' business (projects.py)."""

from __future__ import annotations

import uuid
from functools import wraps

from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy import func, select

from ..database import get_session
from ..models import Project, ProjectMember, ProjectRole, User
from .auth import current_user, user_dict

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


def admin_required(view):
    @wraps(view)
    @jwt_required()
    def wrapped(*args, **kwargs):
        user = current_user(get_session())
        if user is None or not user.is_admin:
            return jsonify(error="forbidden"), 403
        return view(*args, **kwargs)

    return wrapped


def _account(session, user: User) -> dict:
    owned = session.scalars(
        select(Project.name)
        .join(ProjectMember, ProjectMember.project_id == Project.id)
        .where(ProjectMember.user_id == user.id, ProjectMember.role == ProjectRole.OWNER)
        .order_by(func.lower(Project.name))
    ).all()
    projects = session.scalar(select(func.count()).select_from(ProjectMember).where(ProjectMember.user_id == user.id))
    return {**user_dict(user), "created_at": user.created_at.isoformat(), "projects": projects, "owns": list(owned)}


def _target(session, user_id: str) -> User | None:
    try:
        return session.get(User, uuid.UUID(user_id))
    except ValueError:
        return None


def _other_admins(session, user: User) -> int:
    return session.scalar(select(func.count()).select_from(User).where(User.is_admin.is_(True), User.id != user.id))


@bp.get("/users")
@admin_required
def list_users():
    session = get_session()
    users = session.scalars(select(User).order_by(func.lower(User.email))).all()
    return jsonify([_account(session, u) for u in users])


@bp.post("/users")
@admin_required
def create_user():
    body = request.get_json(force=True, silent=True) or {}
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""
    if not email or "@" not in email:
        return jsonify(error="a valid email is required"), 400
    if not isinstance(password, str) or len(password) < 8:
        return jsonify(error="password must be at least 8 characters"), 400
    session = get_session()
    if session.scalar(select(User).where(User.email == email)) is not None:
        return jsonify(error="an account with this email already exists"), 409
    user = User(email=email, is_admin=bool(body.get("is_admin", False)))
    user.set_password(password)
    session.add(user)
    session.commit()
    return jsonify(_account(session, user)), 201


@bp.patch("/users/<user_id>")
@admin_required
def update_user(user_id: str):
    """`is_admin` and/or a new `password`."""
    body = request.get_json(force=True, silent=True) or {}
    session = get_session()
    user = _target(session, user_id)
    if user is None:
        return jsonify(error="not found"), 404
    if "is_admin" in body:
        if not isinstance(body["is_admin"], bool):
            return jsonify(error="is_admin must be true or false"), 400
        if not body["is_admin"] and user.is_admin and _other_admins(session, user) == 0:
            return jsonify(error="the last administrator stays one"), 409
        user.is_admin = body["is_admin"]
    if "password" in body:
        if not isinstance(body["password"], str) or len(body["password"]) < 8:
            return jsonify(error="password must be at least 8 characters"), 400
        user.set_password(body["password"])
    session.commit()
    return jsonify(_account(session, user))


@bp.delete("/users/<user_id>")
@admin_required
def delete_user(user_id: str):
    """Not oneself, and not the only owner of a project: someone else
    must own it first (or it is deleted)."""
    session = get_session()
    user = _target(session, user_id)
    if user is None:
        return jsonify(error="not found"), 404
    if user.id == current_user(session).id:
        return jsonify(error="you cannot remove your own account"), 409
    alone = []
    for m in session.scalars(select(ProjectMember).where(ProjectMember.user_id == user.id, ProjectMember.role == ProjectRole.OWNER)):
        others = session.scalar(
            select(func.count()).select_from(ProjectMember).where(
                ProjectMember.project_id == m.project_id, ProjectMember.role == ProjectRole.OWNER, ProjectMember.user_id != user.id
            )
        )
        if not others:
            alone.append(m.project.name)
    if alone:
        return jsonify(error="the only owner of projects", projects=sorted(alone, key=str.lower)), 409
    for m in session.scalars(select(ProjectMember).where(ProjectMember.user_id == user.id)).all():
        session.delete(m)
    session.delete(user)
    session.commit()
    return "", 204
