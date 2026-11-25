"""Headings of workshop pieces, set by hand."""

import pytest
from flask_jwt_extended import create_access_token
from sqlalchemy import select

from seqcarto_api.models import User, WorkshopForm

HEADINGS = [
    {"start": 0, "style": "Exposition", "title": ""},
    {"start": 0, "style": "Thema A", "title": "Hauptthema"},
    {"start": 12.5, "style": "Überleitung", "title": ""},
    {"start": 20, "style": "Thema B", "title": "gesanglich"},
]
FORM = {"headings": HEADINGS}


@pytest.fixture
def people(app):
    """Two logged-in users: name -> call(method, **request)."""
    client = app.test_client()
    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        users = {n: User(email=f"{n}@example.com", password_hash="-") for n in ("anna", "ben")}
        session.add_all(users.values())
        session.flush()
        tokens = {n: create_access_token(identity=str(u.id)) for n, u in users.items()}
        session.commit()
        session.close()

    def of(name):
        return lambda method, **kw: client.open("/api/workshop/form", method=method, headers={"Authorization": f"Bearer {tokens[name]}"}, **kw)

    return {n: of(n) for n in tokens}


def read(call, work="rondo"):
    return call("GET", query_string={"work": work}).get_json()["form"]


def test_nothing_corrected_yet(people):
    assert read(people["anna"]) is None


def test_kept_replaced_and_taken_back(app, people):
    anna = people["anna"]
    assert anna("PUT", json={"work": "rondo", "form": FORM}).get_json()["form"] == FORM
    assert read(anna) == FORM
    other = {"headings": HEADINGS[:1]}
    assert anna("PUT", json={"work": "rondo", "form": other}).status_code == 200
    assert read(anna) == other
    with app.app_context():
        session = app.extensions["db_sessionmaker"]()
        assert len(session.scalars(select(WorkshopForm)).all()) == 1
        session.close()
    assert anna("DELETE", query_string={"work": "rondo"}).status_code == 204
    assert read(anna) is None
    assert anna("DELETE", query_string={"work": "rondo"}).status_code == 204


def test_everybody_has_their_own_and_every_piece(people):
    people["anna"]("PUT", json={"work": "rondo", "form": FORM})
    assert read(people["ben"]) is None
    assert read(people["anna"], "moldau") is None
    people["ben"]("DELETE", query_string={"work": "rondo"})
    assert read(people["anna"]) == FORM


def test_only_what_belongs_to_a_form_is_kept(people):
    people["anna"]("PUT", json={"work": "rondo", "form": {"headings": [{**HEADINGS[0], "title": "  Anfang ", "color": "red"}], "more": 1}})
    assert read(people["anna"]) == {"headings": [{**HEADINGS[0], "title": "Anfang"}]}


def test_all_headings_taken_away_is_a_form_too(people):
    people["anna"]("PUT", json={"work": "rondo", "form": {"headings": []}})
    assert read(people["anna"]) == {"headings": []}


def test_a_heading_without_a_title(people):
    people["anna"]("PUT", json={"work": "rondo", "form": {"headings": [{"start": 3, "style": "Coda"}]}})
    assert read(people["anna"]) == {"headings": [{"start": 3, "style": "Coda", "title": ""}]}


def changed(**over):
    return {"headings": [{**HEADINGS[1], **over}]}


@pytest.mark.parametrize(
    "body",
    [
        None, [], "x", {}, {"work": "rondo"}, {"form": FORM},
        {"work": "../rondo", "form": FORM}, {"work": "", "form": FORM}, {"work": "a" * 65, "form": FORM}, {"work": 5, "form": FORM},
        {"work": "rondo", "form": []}, {"work": "rondo", "form": {}}, {"work": "rondo", "form": {"headings": None}}, {"work": "rondo", "form": {"headings": [1]}},
        {"work": "rondo", "form": {"headings": [{"start": i, "style": "Coda"} for i in range(2001)]}},
        {"work": "rondo", "form": {"headings": [HEADINGS[2], HEADINGS[0]]}},
        {"work": "rondo", "form": {"headings": [HEADINGS[0], HEADINGS[0]]}},
        *({"work": "rondo", "form": changed(**over)} for over in (
            {"start": "0"}, {"start": True}, {"start": float("nan")}, {"start": float("inf")}, {"start": -1}, {"start": None},
            {"style": "Thema Z"}, {"style": ""}, {"style": None}, {"style": ["Coda"]}, {"title": 1}, {"title": None}, {"title": "x" * 81},
        )),
    ],
)
def test_anything_else_is_refused_and_changes_nothing(people, body):
    people["anna"]("PUT", json={"work": "rondo", "form": FORM})
    assert people["anna"]("PUT", json=body).status_code == 400
    assert read(people["anna"]) == FORM


@pytest.mark.parametrize("work", [None, "", "../x", "ÄÖ"])
def test_an_odd_name_has_no_form(people, work):
    query = {} if work is None else {"work": work}
    assert people["anna"]("GET", query_string=query).get_json() == {"form": None}
    assert people["anna"]("DELETE", query_string=query).status_code == 204
