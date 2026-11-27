from seqcarto_core.kinds import BY_ID, IDS, KINDS, as_json


def test_every_kind_once_and_films_first():
    assert len(set(IDS)) == len(IDS) == len(KINDS)
    assert len({k.name for k in KINDS}) == len(KINDS)
    assert IDS[0] == "movie"


def test_every_kind_can_be_shown_and_wound():
    for k in KINDS:
        assert k.playback in ("video", "audio", "none")
        assert k.unit.show in ("time", "count", "fraction")
        assert 0 < k.shortest < k.longest
        assert 6 <= k.clip_size <= 144  # what the editor lets one set
        assert k.min_clip >= 1
        assert all(a.id and a.label for a in k.attributes)


def test_as_json_is_plain():
    import json

    data = json.loads(json.dumps(as_json()))
    assert data[0]["unit"] == {"base": "ms", "show": "time", "name": ""}
    assert data[0]["attributes"][0]["options"][0] == ["om", "OM-Image"]
    assert BY_ID["music"].shortest == 60_000


def test_music_offers_what_its_pictures_have():
    music = BY_ID["music"]
    assert [(a.id, [o for o, _ in a.options]) for a in music.attributes] == [("noten", ["noten", "stimmen", "klang"]), ("harmonie", ["kreis", "uhr"])]


def test_a_spiral_has_five_to_twenty_windings_by_length():
    from seqcarto_core.kinds import spiral_turns

    music = BY_ID["music"]
    assert spiral_turns(music, music.shortest) == 5
    assert spiral_turns(music, music.shortest // 2) == 2.5  # shorter: it ends early, the middle stays empty
    assert spiral_turns(music, 1) == 0.05
    assert spiral_turns(music, music.longest) == spiral_turns(music, 10 * music.longest) == 20
    middle = (music.shortest + music.longest) // 2
    assert abs(spiral_turns(music, middle) - 12.5) < 0.01


def test_an_arrow_step_is_a_frame_of_film_else_the_shortest_clip():
    from seqcarto_core.kinds import as_json

    steps = {k["id"]: k["step"] for k in as_json()}
    assert steps["movie"] == 40 and steps["genetics"] == 3 and steps["music"] == 200


# ---- plugins (docs/konzept-sequenzarten.md, section 2) ----

import logging  # noqa: E402

import pytest  # noqa: E402

from seqcarto_core import kinds as registry  # noqa: E402

SEISMOGRAM = """
id = "seismogram"
order = 35
name = "Seismology"
one = "Seismogramm"
many = "Seismogramme"
playback = "audio"
shortest = 60000
longest = 86400000
clip_size = 90
min_clip = 100

[unit]
base = "ms"
show = "time"

[[attributes]]
id = "component"
label = "Komponente"
options = [["z", "vertikal"], ["n", "Nord"], ["e", "Ost"]]
"""


def test_a_kind_comes_as_a_file_in_a_folder_named(tmp_path, monkeypatch):
    (tmp_path / "seismogram.toml").write_text(SEISMOGRAM)
    monkeypatch.setenv("SEQCARTO_KIND_DIRS", str(tmp_path))
    found = registry.load_kinds()
    assert [k.id for k in found][:4] == ["movie", "music", "genetics", "seismogram"]  # by its order, after 30
    s = next(k for k in found if k.id == "seismogram")
    assert (s.icon, s.step, s.attributes[0].options[0]) == ("folder", 0, ("z", "vertikal"))


def test_a_broken_or_taken_kind_is_left_out_with_a_warning(tmp_path, monkeypatch, caplog):
    (tmp_path / "a.toml").write_text(SEISMOGRAM.replace('playback = "audio"', 'playback = "smell"'))
    (tmp_path / "b.toml").write_text(SEISMOGRAM.replace('"seismogram"', '"movie"'))
    (tmp_path / "c.toml").write_text("id = [")
    monkeypatch.setenv("SEQCARTO_KIND_DIRS", str(tmp_path))
    with caplog.at_level(logging.WARNING):
        found = registry.load_kinds()
    assert [k.id for k in found] == list(IDS)
    assert len(caplog.records) == 3
    assert "playback" in caplog.text and "taken" in caplog.text


def test_a_kind_comes_from_a_package(monkeypatch):
    class Point:
        value = "seismo.kinds:KINDS"

        def load(self):
            return lambda: [{**registry.tomllib.loads(SEISMOGRAM)}, registry.BY_ID["ecg"]]

    class Broken:
        value = "broken:KINDS"

        def load(self):
            raise ImportError("no such package")

    monkeypatch.setattr(registry, "entry_points", lambda group: [Point(), Broken()] if group == "seqcarto.kinds" else [])
    found = [k.id for k in registry.load_kinds()]
    assert found.count("ecg") == 1 and "seismogram" in found  # the built-in ecg stays the one


@pytest.mark.parametrize("change, says", [
    ({"id": "Movie Two"}, "id"), ({"shortest": 0}, "shortest"), ({"longest": 1}, "longest"), ({"clip_size": 200}, "clip_size"),
    ({"unit": {"base": "ms", "show": "loud"}}, "unit.show"), ({"colour": "red"}, "unknown colour"),
    ({"attributes": [{"id": "a", "label": "A", "options": [["x"]]}]}, "options"), ({"min_clip": True}, "min_clip"),
])
def test_a_description_says_what_is_wrong(change, says):
    data = {**registry.tomllib.loads(SEISMOGRAM), **change}
    data.pop("order")
    with pytest.raises(ValueError, match=says):
        registry.kind_from(data)
