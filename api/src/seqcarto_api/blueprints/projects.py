from __future__ import annotations

import uuid

from flask import Blueprint, g, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import select

from ..database import get_session
from ..models import Project, ProjectMember, ProjectRole, User
from ..rbac import NotFound, require_project_role

bp = Blueprint("projects", __name__, url_prefix="/api/projects")


def _project_dict(project: Project) -> dict:
    return {"id": str(project.id), "name": project.name, "archived": project.archived}


def _member_dict(member: ProjectMember) -> dict:
    return {"user_id": str(member.user_id), "email": member.user.email, "role": member.role.value}


def _resolve_member_project(session, **kwargs) -> uuid.UUID:
    raw = kwargs.get("project_id")
    if raw is None:
        raise NotFound()
    try:
        return uuid.UUID(raw)
    except (ValueError, TypeError) as exc:
        raise NotFound() from exc


@bp.post("")
@jwt_required()
def create_project():
    body = request.get_json(force=True, silent=True) or {}
    name = (body.get("name") or "").strip()
    if not name:
        return jsonify(error="name is required"), 400

    session = get_session()
    user_id = uuid.UUID(get_jwt_identity())

    project = Project(name=name)
    session.add(project)
    session.flush()  # assigns project.id for the membership row below
    session.add(ProjectMember(project_id=project.id, user_id=user_id, role=ProjectRole.OWNER))
    session.commit()
    return jsonify(_project_dict(project)), 201


@bp.get("")
@jwt_required()
def list_projects():
    session = get_session()
    user_id = uuid.UUID(get_jwt_identity())
    memberships = session.scalars(select(ProjectMember).where(ProjectMember.user_id == user_id)).all()
    return jsonify([_project_dict(m.project) for m in memberships])


@bp.get("/<project_id>")
@require_project_role(ProjectRole.READER)
def get_project(project_id: str):
    return jsonify(_project_dict(g.current_project))


@bp.patch("/<project_id>")
@require_project_role(ProjectRole.EDITOR)
def update_project(project_id: str):
    body = request.get_json(force=True, silent=True) or {}
    session = get_session()
    project = g.current_project

    if "name" in body:
        name = (body["name"] or "").strip()
        if not name:
            return jsonify(error="name must not be empty"), 400
        project.name = name
    if "archived" in body:
        project.archived = bool(body["archived"])

    session.commit()
    return jsonify(_project_dict(project))


@bp.delete("/<project_id>")
@require_project_role(ProjectRole.OWNER)
def delete_project(project_id: str):
    session = get_session()
    session.delete(g.current_project)
    session.commit()
    return "", 204


@bp.get("/<project_id>/members")
@require_project_role(ProjectRole.READER)
def list_members(project_id: str):
    return jsonify([_member_dict(m) for m in g.current_project.members])


@bp.post("/<project_id>/members")
@require_project_role(ProjectRole.OWNER)
def add_member(project_id: str):
    body = request.get_json(force=True, silent=True) or {}
    email = (body.get("email") or "").strip().lower()
    role_raw = body.get("role", ProjectRole.READER.value)
    try:
        role = ProjectRole(role_raw)
    except ValueError:
        return jsonify(error=f"invalid role {role_raw!r}"), 400

    session = get_session()
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        return jsonify(error="no account with this email exists"), 404

    existing = session.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == g.current_project.id, ProjectMember.user_id == user.id
        )
    )
    if existing is not None:
        return jsonify(error="user is already a member of this project"), 409

    member = ProjectMember(project_id=g.current_project.id, user_id=user.id, role=role)
    session.add(member)
    session.commit()
    return jsonify(_member_dict(member)), 201


@bp.patch("/<project_id>/members/<member_user_id>")
@require_project_role(ProjectRole.OWNER)
def update_member_role(project_id: str, member_user_id: str):
    body = request.get_json(force=True, silent=True) or {}
    role_raw = body.get("role")
    try:
        role = ProjectRole(role_raw)
    except ValueError:
        return jsonify(error=f"invalid role {role_raw!r}"), 400

    session = get_session()
    try:
        target_user_id = uuid.UUID(member_user_id)
    except ValueError:
        return jsonify(error="invalid user id"), 404

    member = session.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == g.current_project.id, ProjectMember.user_id == target_user_id
        )
    )
    if member is None:
        return jsonify(error="not a member of this project"), 404

    member.role = role
    session.commit()
    return jsonify(_member_dict(member))


@bp.delete("/<project_id>/members/<member_user_id>")
@require_project_role(ProjectRole.OWNER)
def remove_member(project_id: str, member_user_id: str):
    session = get_session()
    try:
        target_user_id = uuid.UUID(member_user_id)
    except ValueError:
        return jsonify(error="invalid user id"), 404

    member = session.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == g.current_project.id, ProjectMember.user_id == target_user_id
        )
    )
    if member is None:
        return jsonify(error="not a member of this project"), 404
    if member.role == ProjectRole.OWNER:
        remaining_owners = session.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == g.current_project.id,
                ProjectMember.role == ProjectRole.OWNER,
                ProjectMember.user_id != target_user_id,
            )
        )
        if remaining_owners is None:
            return jsonify(error="cannot remove the last owner"), 409

    session.delete(member)
    session.commit()
    return "", 204
