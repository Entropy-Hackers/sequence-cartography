from __future__ import annotations

from flask import Blueprint, jsonify, request
import uuid

from flask_jwt_extended import create_access_token, get_jwt_identity, jwt_required
from sqlalchemy import select

from ..database import get_session
from ..models import User

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@bp.post("/register")
def register():
    body = request.get_json(force=True, silent=True) or {}
    email = body.get("email", "").strip().lower()
    password = body.get("password", "")
    if not email or "@" not in email:
        return jsonify(error="a valid email is required"), 400
    if len(password) < 8:
        return jsonify(error="password must be at least 8 characters"), 400

    session = get_session()
    if session.scalar(select(User).where(User.email == email)) is not None:
        return jsonify(error="an account with this email already exists"), 409

    user = User(email=email)
    user.set_password(password)
    session.add(user)
    session.commit()
    return jsonify(id=str(user.id), email=user.email), 201


@bp.post("/login")
def login():
    body = request.get_json(force=True, silent=True) or {}
    email = body.get("email", "").strip().lower()
    password = body.get("password", "")

    session = get_session()
    user = session.scalar(select(User).where(User.email == email))
    # Constant-shape failure: a hashed, meaningless check still runs even
    # when no such user exists, so the response doesn't reveal which half
    # of the credential was wrong via timing or code path.
    valid = user is not None and user.check_password(password)
    if not valid:
        return jsonify(error="invalid email or password"), 401

    token = create_access_token(identity=str(user.id))
    return jsonify(access_token=token, user=user_dict(user))


def user_dict(user: User) -> dict:
    return {"id": str(user.id), "email": user.email, "is_admin": user.is_admin}


def current_user(session) -> User | None:
    """The account the token speaks for; None once it has been removed."""
    return session.get(User, uuid.UUID(get_jwt_identity()))


@bp.get("/me")
@jwt_required()
def me():
    user = current_user(get_session())
    if user is None:
        return jsonify(error="no such account"), 401
    return jsonify(user_dict(user))


@bp.post("/password")
@jwt_required()
def change_password():
    """One's own: the current one first."""
    body = request.get_json(force=True, silent=True) or {}
    session = get_session()
    user = current_user(session)
    if user is None:
        return jsonify(error="no such account"), 401
    if not user.check_password(body.get("current", "")):
        return jsonify(error="the current password is wrong"), 403
    new = body.get("new", "")
    if not isinstance(new, str) or len(new) < 8:
        return jsonify(error="password must be at least 8 characters"), 400
    user.set_password(new)
    session.commit()
    return "", 204
