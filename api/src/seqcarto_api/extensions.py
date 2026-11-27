from flask import jsonify
from flask_jwt_extended import JWTManager

jwt = JWTManager()


@jwt.invalid_token_loader
def _invalid_token(reason: str):
    # flask-jwt-extended answers a token it cannot read (e.g. signed with an
    # old key) with 422; the web app only logs out on 401, so it would keep
    # the dead token and show nothing. A bad token is "not logged in".
    return jsonify(msg=reason), 401
