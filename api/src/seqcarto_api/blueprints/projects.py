from __future__ import annotations

import uuid

from flask import Blueprint, g, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import func, select

from ..database import get_session
from ..models import DerivativeKind, Project, ProjectMember, ProjectRole, Sequence, SourceAsset, SourceDerivative, User
from ..models.project import KINDS
from ..rbac import NotFound, require_project_role

bp = Blueprint("projects", __name__, url_prefix="/api/projects")


MOST_PREVIEWS = 4


def _project_dict(project: Project, role: ProjectRole, contents: tuple[int, int] = (0, 0), previews: list[dict] = (), owners: list[str] = ()) -> dict:
    """`contents`: how many documents and raw sequences are in it;
    `previews`: spirals of some of them; `owners`: their e-mails."""
    return {
        "id": str(project.id),
        "name": project.name,
        "kind": project.kind,
        "archived": project.archived,
        "role": role.value,
        "documents": contents[0],
        "raw_sequences": contents[1],
        "previews": list(previews),
        "owners": list(owners),
    }


def _owners(session, project_ids) -> dict[uuid.UUID, list[str]]:
    found: dict[uuid.UUID, list[str]] = {}
    rows = session.execute(
        select(ProjectMember.project_id, User.email)
        .join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id.in_(project_ids), ProjectMember.role == ProjectRole.OWNER)
        .order_by(User.email)
    ).all()
    for project_id, email in rows:
        found.setdefault(project_id, []).append(email)
    return found


def _contents(session, project_ids) -> dict[uuid.UUID, tuple[int, int]]:
    counts = [
        dict(session.execute(select(m.project_id, func.count()).where(m.project_id.in_(project_ids)).group_by(m.project_id)).all())
        for m in (Sequence, SourceAsset)
    ]
    return {i: (counts[0].get(i, 0), counts[1].get(i, 0)) for i in project_ids}


def _previews(session, project_ids) -> dict[uuid.UUID, list[dict]]:
    """The spiral pictures of each project's newest raw sequences."""
    found: dict[uuid.UUID, list[dict]] = {}
    rows = session.execute(
        select(SourceAsset.project_id, SourceDerivative)
        .join(SourceDerivative, SourceDerivative.source_id == SourceAsset.id)
        .where(SourceAsset.project_id.in_(project_ids), SourceDerivative.kind == DerivativeKind.ICON)
        .order_by(SourceAsset.created_at.desc(), SourceDerivative.created_at.desc())
    ).all()
    by_length = lambda extra: bool(((extra or {}).get("geometry") or {}).get("by_length"))  # noqa: E731
    for project_id, d in rows:
        mine = found.setdefault(project_id, [])
        entry = {"id": str(d.id), "source_id": str(d.source_id), "kind": d.kind.value, "url": "", "extra": d.extra}
        there = next((i for i, m in enumerate(mine) if m["source_id"] == entry["source_id"]), None)
        if there is None:
            if len(mine) < MOST_PREVIEWS:
                mine.append(entry)
        elif by_length(d.extra) and not by_length(mine[there]["extra"]):  # the spiral by length, made with the other
            mine[there] = entry
    return found


def _current_project_dict() -> dict:
    project = g.current_project
    session = get_session()
    return _project_dict(
        project,
        g.current_membership.role,
        _contents(session, [project.id])[project.id],
        _previews(session, [project.id]).get(project.id, []),
        _owners(session, [project.id]).get(project.id, []),
    )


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


def _is_last_owner(session, member: ProjectMember) -> bool:
    if member.role != ProjectRole.OWNER:
        return False
    other = session.scalar(
        select(ProjectMember.id).where(
            ProjectMember.project_id == member.project_id,
            ProjectMember.role == ProjectRole.OWNER,
            ProjectMember.user_id != member.user_id,
        )
    )
    return other is None


@bp.post("")
@jwt_required()
def create_project():
    body = request.get_json(force=True, silent=True) or {}
    name = (body.get("name") or "").strip()
    if not name:
        return jsonify(error="name is required"), 400

    kind = body.get("kind", "movie")
    if not isinstance(kind, str) or kind not in KINDS:
        return jsonify(error=f"kind must be one of {', '.join(KINDS)}"), 400

    session = get_session()
    user_id = uuid.UUID(get_jwt_identity())

    project = Project(name=name, kind=kind)
    session.add(project)
    session.flush()  # assigns project.id for the membership row below
    session.add(ProjectMember(project_id=project.id, user_id=user_id, role=ProjectRole.OWNER))
    session.commit()
    return jsonify(_project_dict(project, ProjectRole.OWNER, owners=[session.get(User, user_id).email])), 201


@bp.get("")
@jwt_required()
def list_projects():
    session = get_session()
    user_id = uuid.UUID(get_jwt_identity())
    memberships = session.scalars(select(ProjectMember).where(ProjectMember.user_id == user_id)).all()
    ids = [m.project_id for m in memberships]
    contents, previews, owners = _contents(session, ids), _previews(session, ids), _owners(session, ids)
    found = [_project_dict(m.project, m.role, contents[m.project_id], previews.get(m.project_id, []), owners.get(m.project_id, [])) for m in memberships]
    return jsonify(sorted(found, key=lambda p: p["name"].lower()))


@bp.get("/<project_id>")
@require_project_role(ProjectRole.READER)
def get_project(project_id: str):
    return jsonify(_current_project_dict())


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
    return jsonify(_current_project_dict())


@bp.delete("/<project_id>")
@require_project_role(ProjectRole.OWNER)
def delete_project(project_id: str):
    """Only an empty one: documents and raw sequences are deleted one by
    one before, so nothing disappears along with a project's name."""
    session = get_session()
    documents, raw = _contents(session, [g.current_project.id])[g.current_project.id]
    if documents or raw:
        return jsonify(error="project is not empty", documents=documents, raw_sequences=raw), 409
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

    if role != ProjectRole.OWNER and _is_last_owner(session, member):
        return jsonify(error="cannot demote the last owner"), 409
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
    if _is_last_owner(session, member):
        return jsonify(error="cannot remove the last owner"), 409

    session.delete(member)
    session.commit()
    return "", 204

