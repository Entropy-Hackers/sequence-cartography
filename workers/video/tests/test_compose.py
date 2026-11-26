from pathlib import Path

import cv2
import numpy as np

from seqcarto_video.compose import Word, breaks_of, compose, parse_variant, plan


def word(tmp: Path, start, end, width, breaks, shade):
    path = tmp / f"w{start}.png"
    cv2.imwrite(str(path), np.full((10, width, 3), shade, np.uint8))
    return Word(start, end, path, tuple(breaks))


def test_a_clip_is_put_together_from_the_words_it_runs_over(tmp_path):
    words = [word(tmp_path, 0, 100, 200, [0, 100, 200], 10), word(tmp_path, 100, 150, 300, [0, 150, 300], 200)]
    assert [(w.start, a, b) for w, a, b in plan(words, 50, 125)] == [(0, 100.0, 200.0), (100, 0.0, 150.0)]
    extra = compose(words, 50, 125, tmp_path / "out.webp")
    img = cv2.imread(str(tmp_path / "out.webp"), cv2.IMREAD_GRAYSCALE)
    assert img.shape == (10, 250)
    assert img[:, :95].mean() < 40 and img[:, 105:].mean() > 170  # the first word's end, then the second's beginning
    assert extra == {"start_ms": 50, "end_ms": 125, "breaks": [0, 100, 250], "height": 10}


def test_it_keeps_the_words_places_to_divide_inside_the_range(tmp_path):
    w = word(tmp_path, 0, 90, 900, [0, 300, 600, 900], 0)
    assert breaks_of(plan([w], 0, 90)) == [0, 300, 600, 900]
    assert breaks_of(plan([w], 10, 70)) == [0, 200, 500, 600]


def test_a_tiny_range_still_has_a_picture(tmp_path):
    w = word(tmp_path, 0, 10_000, 100, [0, 100], 0)
    extra = compose([w], 5000, 5001, tmp_path / "t.webp")
    assert cv2.imread(str(tmp_path / "t.webp")).shape[1] >= 1
    assert extra["breaks"][0] == 0 and extra["breaks"][-1] >= 1


def test_a_clip_is_drawn_with_other_choices(tmp_path):
    def band(name, h, shade):
        path = tmp_path / f"{name}.png"
        cv2.imwrite(str(path), np.full((h, 100, 3), shade, np.uint8))
        return path

    bands = (("noten", "noten", band("n1", 6, 10)), ("noten", "klang", band("n2", 6, 250)), ("streifen", "spektrum", band("s", 4, 120)))
    w = Word(0, 100, band("whole", 10, 10), (0, 100), bands)
    assert parse_variant("noten=klang;x=y") == {"noten": "klang", "x": "y"} and parse_variant("") == {}
    extra = compose([w], 0, 100, tmp_path / "v.webp", "noten=klang")
    img = cv2.imread(str(tmp_path / "v.webp"), cv2.IMREAD_GRAYSCALE)
    assert img.shape == (10, 100) and img[:6].mean() > 200 and abs(img[6:].mean() - 120) < 10
    assert extra["variant"] == "noten=klang"
    # an option it doesn't know: the first
    compose([w], 0, 100, tmp_path / "u.webp", "noten=nichts")
    assert cv2.imread(str(tmp_path / "u.webp"), cv2.IMREAD_GRAYSCALE)[:6].mean() < 40


def test_a_raw_sequence_gets_its_spiral_by_length(tmp_path, monkeypatch):
    """respiral: from the spiral it had (six windings), wound by its length."""
    import types

    from seqcarto_video import respiral as module
    from seqcarto_video.icon import GEOMETRY, wind

    monkeypatch.setenv("SEQCARTO_STORAGE_ROOT", str(tmp_path))
    strip = np.full((24, 2000, 3), 200, np.uint8)
    old = tmp_path / "sources" / "p" / "s" / "spiral.webp"
    old.parent.mkdir(parents=True)
    cv2.imwrite(str(old), wind(strip, GEOMETRY))
    icon = types.SimpleNamespace(kind=module.DerivativeKind.ICON, extra={"geometry": GEOMETRY}, storage_key="sources/p/s/spiral.webp")
    source = types.SimpleNamespace(id="s", kind="music", length=60_000, status=module.SourceStatus.READY, derivatives=[icon])
    added = []
    session = types.SimpleNamespace(add=added.append)
    session.delete = lambda d: source.derivatives.remove(d)
    assert module.respiral(session, source) == "wound, 5 windings"  # a minute of music: the fewest
    assert added[0].extra["geometry"]["turns"] == 5 and (tmp_path / added[0].storage_key).exists()
    source.derivatives.append(added[0])
    assert module.respiral(session, source) == "has one"
    source.length = 90 * 60_000  # longer: the spiral by length is drawn anew, the earlier one goes
    assert module.respiral(session, source) == "wound, 20 windings"
    assert [d.extra["geometry"].get("turns") for d in source.derivatives] == [6]  # the earlier one by length is gone
    assert not (tmp_path / added[0].storage_key).exists()
