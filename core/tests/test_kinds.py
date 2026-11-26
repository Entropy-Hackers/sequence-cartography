from seqcarto_core.kinds import BY_ID, IDS, KINDS, as_json


def test_every_kind_once_and_films_first():
    assert len(set(IDS)) == len(IDS) == len(KINDS)
    assert len({k.name for k in KINDS}) == len(KINDS)
    assert IDS[0] == "movie"


def test_every_kind_can_be_shown_and_wound():
    for k in KINDS:
        assert k.playback in ("video", "audio", "none")
        assert k.unit.show in ("time", "count", "fraction")
        assert k.per_turn > 0
        assert 6 <= k.clip_size <= 144  # what the editor lets one set
        assert k.min_clip >= 1
        assert all(a.id and a.label for a in k.attributes)


def test_as_json_is_plain():
    import json

    data = json.loads(json.dumps(as_json()))
    assert data[0]["unit"] == {"base": "ms", "show": "time", "name": ""}
    assert data[0]["attributes"][0]["options"][0] == ["om", "OM-Image"]
    assert BY_ID["music"].per_turn == 120_000


def test_music_offers_what_its_pictures_have():
    music = BY_ID["music"]
    assert [(a.id, [o for o, _ in a.options]) for a in music.attributes] == [("noten", ["noten", "stimmen", "klang"]), ("harmonie", ["kreis", "uhr"])]
