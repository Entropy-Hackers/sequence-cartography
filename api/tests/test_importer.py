"""Another kind than film comes in as a raw sequence with a first document
(importer.py): here a tiny genome of two words."""

import json
import uuid

from PIL import Image
from sqlalchemy.orm import Session

from seqcarto_api.importer import import_work
from seqcarto_api.models import DerivativeKind, Project, Sequence, SourceStatus, StructureTag, Suggestion


def _work(tmp_path):
    folder = tmp_path / "klein"
    folder.mkdir()
    words = []
    for i, (start, end) in enumerate(((0, 90), (90, 150))):
        files = {}
        for band, h in (("key", 6), ("strip", 4)):
            name = f"w{i}-{band}-bild.webp"
            Image.new("RGB", (end - start, h), (i * 100, 0, 0)).save(folder / name)
            files[f"{band}-bild"] = name
        words.append({"start": start, "end": end, "width": end - start, "breaks": [0, end - start], "files": files, "paragraph": i, "label": f"g{i}", "info": "", "stretch": 1})
    Image.new("RGBA", (64, 64)).save(folder / "spirale-folge.webp")
    manifest = {
        "id": "klein", "kind": "genetics", "version": 1, "title": "Ein kleines Genom", "unit": "Base", "length": 150, "audio": [],
        "bands": [{"id": "key", "name": "Schlüsselbild", "height": 6, "options": [{"id": "bild", "label": "Bild"}]}, {"id": "strip", "name": "Streifen", "height": 4, "options": [{"id": "bild", "label": "Bild"}]}],
        "chapters": [{"title": "Anfang", "start": 0, "end": 90}, {"title": "Ende", "start": 90, "end": 150}],
        "paragraphs": [{"start": 0, "label": ""}, {"start": 90, "label": "zweites Gen"}],
        "words": words, "spirals": [{"id": "folge", "label": "x", "kind": "equal", "file": "spirale-folge.webp"}],
    }
    (folder / "manifest.json").write_text(json.dumps(manifest))
    data = tmp_path / "klein.gb"
    data.write_text("LOCUS klein")
    return folder, data


def test_a_genome_becomes_a_raw_sequence_and_a_document(app, tmp_path, monkeypatch):
    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path / "storage"))
    folder, data = _work(tmp_path)
    with Session(app.extensions["db_engine"]) as session:
        project = Project(name="Genetics", kind="genetics")
        session.add(project)
        session.flush()
        source = import_work(session, project, folder, [data])
        session.commit()
        assert (source.kind, source.profile.value, source.length, source.status) == ("genetics", "data", 150, SourceStatus.READY)
        assert [(p.original_filename, p.start, p.end) for p in source.parts] == [("klein.gb", 0, 150)]
        tiles = sorted((d for d in source.derivatives if d.kind == DerivativeKind.OM_TILE), key=lambda d: d.extra["start_ms"])
        assert [(t.extra["start_ms"], t.extra["end_ms"], t.extra["breaks"], t.extra["height"]) for t in tiles] == [(0, 90, [0, 90], 10), (90, 150, [0, 60], 10)]
        assert Image.open(tmp_path / "storage" / tiles[0].storage_key).size == (90, 10)
        assert any(d.kind == DerivativeKind.ICON for d in source.derivatives)
        assert [s.position for s in session.query(Suggestion)] == [90]
        sequence = session.query(Sequence).one()
        tags = sorted(session.query(StructureTag).filter_by(revision_id=sequence.current_revision_id), key=lambda t: (t.at, t.ordinal))
        assert [(t.at, t.title) for t in tags] == [(0, "Ein kleines Genom"), (0, "Anfang"), (0, ""), (90, "Ende"), (90, "zweites Gen")]
        from seqcarto_api.models import Placement

        placement = session.query(Placement).filter_by(revision_id=sequence.current_revision_id).one()
        assert (placement.source_start, placement.source_end, placement.cuts) == (0, 150, [90])


def test_a_work_goes_only_into_a_project_of_its_kind(app, tmp_path, monkeypatch):
    import pytest

    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path / "storage"))
    folder, data = _work(tmp_path)
    with Session(app.extensions["db_engine"]) as session:
        project = Project(name="Music", kind="music")
        session.add(project)
        session.flush()
        with pytest.raises(ValueError):
            import_work(session, project, folder, [data])


def test_a_genome_is_cut_down_to_a_codon(app, client, tmp_path, monkeypatch):
    """The shortest clip is its kind's: three bases, not a fifth of a second."""
    from .conftest import auth_headers, register_and_login

    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path / "storage"))
    token, user_id = register_and_login(client)
    project_id = client.post("/api/projects", json={"name": "Genetics", "kind": "genetics"}, headers=auth_headers(token)).get_json()["id"]
    folder, data = _work(tmp_path)
    with Session(app.extensions["db_engine"]) as session:
        import_work(session, session.get(Project, uuid.UUID(project_id)), folder, [data])
        session.commit()
        sequence = session.query(Sequence).one()
        sequence_id, revision = str(sequence.id), str(sequence.current_revision_id)
    split = lambda at, rev: client.post(f"/api/sequences/{sequence_id}/clips/split", json={"at": at, "expected_revision_id": rev}, headers=auth_headers(token))  # noqa: E731
    assert split(2, revision).status_code == 400
    answer = split(3, revision)
    assert answer.status_code == 200
    assert answer.get_json()["current_revision"]["placements"][0]["cuts"] == [3, 90]


def test_a_clip_with_other_choices_gets_its_picture_ordered(app, client, tmp_path, monkeypatch, queue):
    """Pictures of a clip drawn with other choices than the first are
    ordered for ranges the document shows, once."""
    from .conftest import auth_headers, register_and_login

    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path / "storage"))
    token, _ = register_and_login(client)
    project_id = client.post("/api/projects", json={"name": "Genetics", "kind": "genetics"}, headers=auth_headers(token)).get_json()["id"]
    folder, data = _work(tmp_path)
    with Session(app.extensions["db_engine"]) as session:
        import_work(session, session.get(Project, uuid.UUID(project_id)), folder, [data])
        session.commit()
        sequence_id = str(session.query(Sequence).one().id)
    order = lambda body: client.post(f"/api/sequences/{sequence_id}/clips/pictures", json=body, headers=auth_headers(token))  # noqa: E731
    from seqcarto_api.models import AnalysisRun

    assert order({"variants": [[0, 90, "key=x", str(uuid.uuid4())]]}).status_code == 200  # another raw sequence's range
    with Session(app.extensions["db_engine"]) as session:
        assert session.query(AnalysisRun).filter_by(kind="clip_render").count() == 0
    assert order({"variants": [[0, 90, "key=x"], [0, 90, "key=x"], [5, 50, "key=x"], [90, 150, ""]]}).status_code == 200

    with Session(app.extensions["db_engine"]) as session:
        runs = session.query(AnalysisRun).filter_by(kind="clip_render").all()
        assert [r.params for r in runs] == [{"ranges": [], "variants": [[0, 90, "key=x"]]}]
    assert order({"variants": [[0, 90, True]]}).status_code == 400
    assert order({"variants": [[0, 90, "key=x", "not an id"]]}).status_code == 400
    assert order({"variants": "x"}).status_code == 400


def test_a_raw_sequence_of_another_kind_goes_into_a_document(app, client, tmp_path, monkeypatch, queue):
    """A document mixes raw sequences: a genome of one project is put into a
    film's document of another, at a clip boundary, as a paragraph of its
    own; what came after moves on; another member of the film's project may
    then see the genome's pictures, a stranger may not."""
    from .conftest import auth_headers, register_and_login

    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path / "storage"))
    token, _ = register_and_login(client, email="a@example.com")
    other, _ = register_and_login(client, email="b@example.com")
    stranger, _ = register_and_login(client, email="c@example.com")
    genetics = client.post("/api/projects", json={"name": "Genetics", "kind": "genetics"}, headers=auth_headers(token)).get_json()["id"]
    music = client.post("/api/projects", json={"name": "Music", "kind": "genetics"}, headers=auth_headers(token)).get_json()["id"]
    client.post(f"/api/projects/{music}/members", json={"email": "b@example.com", "role": "reader"}, headers=auth_headers(token))
    folder, data = _work(tmp_path)
    with Session(app.extensions["db_engine"]) as session:
        genome = import_work(session, session.get(Project, uuid.UUID(genetics)), folder, [data])
        host = import_work(session, session.get(Project, uuid.UUID(music)), folder, [data])
        session.commit()
        genome_id, host_id = str(genome.id), str(host.id)
        document = session.query(Sequence).filter_by(project_id=uuid.UUID(music)).one()
        document_id, revision = str(document.id), str(document.current_revision_id)
    put = lambda body: client.post(f"/api/sequences/{document_id}/placements", json=body, headers=auth_headers(token))  # noqa: E731
    assert put({"at": 90, "source_id": genome_id, "expected_revision_id": "x"}).status_code == 409
    assert put({"at": 999, "source_id": genome_id, "expected_revision_id": revision}).status_code == 400
    assert put({"at": 90, "source_id": str(uuid.uuid4()), "expected_revision_id": revision}).status_code == 404
    answer = put({"at": 90, "source_id": genome_id, "expected_revision_id": revision})
    assert answer.status_code == 200
    body = answer.get_json()
    placements = body["current_revision"]["placements"]
    assert [(p["source_id"], p["source_start"], p["source_end"], p["cuts"]) for p in placements] == [
        (host_id, 0, 90, []), (genome_id, 0, 150, [90]), (host_id, 90, 150, []),
    ]
    tags = sorted((t["at"], t["ordinal"], t["title"]) for t in body["current_revision"]["tags"])
    assert [(a, t) for a, _, t in tags if a == 90] == [(90, "Ein kleines Genom"), (90, "")]
    assert [(a, t) for a, _, t in tags if a == 240] == [(240, "Ende"), (240, "zweites Gen")]  # what began at 90 moved on by 150
    # the other member of the film's project sees the genome; a stranger does not
    assert client.get(f"/api/sources/{genome_id}", headers=auth_headers(other)).status_code == 200
    assert client.get(f"/api/sources/{genome_id}", headers=auth_headers(stranger)).status_code == 403
    assert client.delete(f"/api/sources/{genome_id}", headers=auth_headers(other)).status_code == 403
    # and may wait for the pictures drawn for it there
    from seqcarto_api.models import AnalysisRun

    with Session(app.extensions["db_engine"]) as session:
        run = session.query(AnalysisRun).filter_by(source_id=uuid.UUID(genome_id)).first()
        run_id = str(run.id)
    assert client.get(f"/api/analysis-runs/{run_id}", headers=auth_headers(other)).status_code == 200
    assert client.get(f"/api/analysis-runs/{run_id}", headers=auth_headers(stranger)).status_code == 403
