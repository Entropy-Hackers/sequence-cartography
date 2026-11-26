"""The kinds of sequence (seqcarto_core.kinds): the one list the web reads."""

from __future__ import annotations

from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required
from seqcarto_core.kinds import as_json

bp = Blueprint("kinds", __name__, url_prefix="/api/kinds")


@bp.get("")
@jwt_required()
def list_kinds():
    return jsonify(as_json())
