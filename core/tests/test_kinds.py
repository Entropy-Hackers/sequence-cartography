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
