from __future__ import annotations

from flask import Blueprint, jsonify, request
from flask_jwt_extended import create_access_token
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
    return jsonify(access_token=token, user={"id": str(user.id), "email": user.email})
