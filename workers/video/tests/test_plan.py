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
    cut_positions,
    frame_to_ms,
    ms_to_frame,
    plan_clip_edit,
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


# ---- splitting and joining clips ----

CLIPS = [(0, 6000), (6000, 12_000), (12_000, 24_000)]


def test_split_on_the_nearest_frame():
    edit = plan_clip_edit("clip_split", CLIPS, 7011, 25.0)
    assert edit.replaced == [1]
    assert edit.ranges == [(150, 175), (175, 300)]
    assert edit.spans == [(6000, 7000), (7000, 12_000)]


def test_join_two_neighbours():
    edit = plan_clip_edit("clip_join", CLIPS, 12_000, 25.0)
    assert (edit.replaced, edit.ranges, edit.spans) == ([1, 2], [(150, 600)], [(6000, 24_000)])


@pytest.mark.parametrize("fps", RATES)
def test_splitting_and_joining_gives_the_clips_back(fps):
    bounds = [frame_to_ms(f, fps) for f in (0, 77, 400, 401, 900)]
    clips = list(zip(bounds, bounds[1:]))
    for index, (start, end) in enumerate(clips):
        if ms_to_frame(end, fps) - ms_to_frame(start, fps) < 2:
            continue
        edit = plan_clip_edit("clip_split", clips, (start + end) // 2, fps)
        assert edit.replaced == [index]
        (a, cut), (cut2, b) = edit.spans
        assert (a, b) == (start, end) and cut == cut2 and start < cut < end
        halves = [*clips[:index], *edit.spans, *clips[index + 1:]]
        back = plan_clip_edit("clip_join", halves, cut, fps)
        assert back.spans == [(start, end)] and back.replaced == [index, index + 1]
        # the frames rendered are the clip's, each once
        assert edit.ranges[0][1] == edit.ranges[1][0] and back.ranges == [(edit.ranges[0][0], edit.ranges[1][1])]


@pytest.mark.parametrize(
    ("kind", "at"),
    [("clip_split", 0), ("clip_split", 6000), ("clip_split", 24_000), ("clip_split", 99_999), ("clip_split", 6010),
     ("clip_split", 11_990), ("clip_join", 0), ("clip_join", 7000), ("clip_join", 24_000), ("clip_turn", 7000)],
)
def test_edits_that_are_none(kind, at):
    with pytest.raises(ValueError):
        plan_clip_edit(kind, CLIPS, at, 25.0)


def test_clips_with_a_gap_between_them_cannot_be_joined():
    with pytest.raises(ValueError):
        plan_clip_edit("clip_join", [(0, 5000), (5040, 9000)], 5000, 25.0)
