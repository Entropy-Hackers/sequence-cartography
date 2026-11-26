import pytest

from seqcarto_video.omimage import (
    BIG_WIDTH,
    SMALL_WIDTH,
    STRIPE_TILE_WIDTH,
    THUMBS_PER_KEYFRAME,
    Geometry,
    plan_scene,
)
from seqcarto_video.plan import (
    adjoining,
    cut_positions,
    frame_ranges,
    frame_to_ms,
    ms_to_frame,
    om_tile_extra,
    scene_extras,
    stripe_extras,
)

RATES = [25.0, 24.0, 30.0, 50.0, 24000 / 1001, 30000 / 1001, 16.0]


@pytest.mark.parametrize("fps", RATES)
def test_every_frame_is_found_again_from_its_position(fps):
    for frame in (*range(2000), 100_000, 2_000_001):
        assert ms_to_frame(frame_to_ms(frame, fps), fps) == frame


@pytest.mark.parametrize("fps", RATES)
def test_positions_never_go_back(fps):
    positions = [frame_to_ms(f, fps) for f in range(3000)]
    assert all(a < b for a, b in zip(positions, positions[1:]))


@pytest.mark.parametrize("fps", RATES)
def test_scenes_follow_each_other_without_gap_or_overlap(fps):
    bounds = [0, 1, 40, 333, 1000, 4001]
    plans = [plan_scene(i, s, e, fps) for i, (s, e) in enumerate(zip(bounds, bounds[1:]))]
    extras = scene_extras(plans, fps)
    assert extras[0]["start_ms"] == 0
    assert extras[-1]["end_ms"] == frame_to_ms(bounds[-1], fps)
    assert [a["end_ms"] for a in extras[:-1]] == [b["start_ms"] for b in extras[1:]] == cut_positions(plans, fps)
    assert [e["scene_index"] for e in extras] == list(range(5))
    for e in extras:
        assert all(e["start_ms"] <= k < e["end_ms"] for k in e["keyframes_ms"] + e["thumbnails_ms"])


@pytest.mark.parametrize("frames", [1, STRIPE_TILE_WIDTH - 1, STRIPE_TILE_WIDTH, STRIPE_TILE_WIDTH + 1, 4 * STRIPE_TILE_WIDTH])
def test_stripes_cover_the_film(frames):
    count = -(-frames // STRIPE_TILE_WIDTH)
    extras = stripe_extras(count, frames, 25.0)
    assert extras[0]["start_ms"] == 0 and extras[-1]["end_ms"] == frame_to_ms(frames, 25.0)
    assert [a["end_ms"] for a in extras[:-1]] == [b["start_ms"] for b in extras[1:]]
    assert all(e["start_ms"] < e["end_ms"] for e in extras)


@pytest.mark.parametrize("fps", RATES)
@pytest.mark.parametrize(("seconds", "keyframes"), [(0.04, 1), (2, 1), (5, 1), (7, 1), (8, 2), (10, 2), (23, 5), (60, 12)])
def test_a_keyframe_about_every_five_seconds(fps, seconds, keyframes):
    start = 1000
    end = start + max(1, round(seconds * fps))
    plan = plan_scene(3, start, end, fps)
    assert len(plan.keyframes) == keyframes
    assert len(plan.thumbnails) == keyframes * THUMBS_PER_KEYFRAME
    assert plan.width == keyframes * BIG_WIDTH == len(plan.thumbnails) * SMALL_WIDTH
    for frames in (plan.keyframes, plan.thumbnails):
        assert frames == sorted(frames)
        assert all(start <= f < end for f in frames)


@pytest.mark.parametrize(("size", "big", "small"), [((1920, 1080), 281, 56), ((640, 480), 375, 75), ((320, 180), 281, 56), ((4000, 1), 1, 1)])
def test_geometry_keeps_the_picture_s_shape(size, big, small):
    geo = Geometry.for_video(*size)
    assert (geo.big_h, geo.small_h, geo.stripe_h, geo.total_h) == (big, small, big, 2 * big + small)


# ---- clips drawn on demand ----


@pytest.mark.parametrize("fps", RATES)
def test_neighbouring_clips_share_their_boundary_frame(fps):
    bounds = [0, 333, 1000, 1200, 7777, 7977]
    frames = frame_ranges(list(zip(bounds, bounds[1:])), fps)
    assert all(a < b for a, b in frames)
    assert [a[1] for a in frames[:-1]] == [b[0] for b in frames[1:]]


def test_even_the_shortest_clip_has_a_frame():
    assert frame_ranges([(1000, 1001)], 25.0) == [(25, 26)]


def test_what_adjoins_is_read_in_one_go():
    assert adjoining([]) == []
    assert adjoining([(5, 9), (0, 5), (20, 30), (9, 12), (0, 5)]) == [[(0, 5), (5, 9), (9, 12)], [(20, 30)]]
    assert adjoining([(0, 10), (5, 10), (10, 20)]) == [[(0, 10)], [(5, 10), (10, 20)]]


@pytest.mark.parametrize("seconds", [0.04, 5, 8, 60])
def test_a_clip_picture_may_be_divided_between_its_keyframe_columns(seconds):
    plan = plan_scene(0, 0, max(1, round(seconds * 25)), 25.0)
    breaks = om_tile_extra(0, 0, 1000, plan, 25.0)["breaks"]
    assert breaks[0] == 0 and breaks[-1] == plan.width
    assert breaks == [i * BIG_WIDTH for i in range(len(plan.keyframes) + 1)]
