"""What the tasks compute, without a database, files or a video: frames to
positions and back, and what a derivative says about itself."""

from __future__ import annotations

from .omimage import BIG_WIDTH, STRIPE_TILE_WIDTH, ScenePlan


def frame_to_ms(frame: int, fps: float) -> int:
    return round(frame / fps * 1000)


def ms_to_frame(ms: int, fps: float) -> int:
    return round(ms * fps / 1000)


def om_tile_extra(index: int, start_ms: int, end_ms: int, plan: ScenePlan, fps: float) -> dict:
    return {
        "scene_index": index,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "keyframes_ms": [frame_to_ms(f, fps) for f in plan.keyframes],
        "thumbnails_ms": [frame_to_ms(f, fps) for f in plan.thumbnails],
        # where the picture may be divided at a line's end: between keyframe columns
        "breaks": [i * BIG_WIDTH for i in range(len(plan.keyframes) + 1)],
    }


def scene_extras(plans: list[ScenePlan], fps: float) -> list[dict]:
    """One per scene: they follow each other without a gap or an overlap."""
    return [om_tile_extra(p.index, frame_to_ms(p.start, fps), frame_to_ms(p.end, fps), p, fps) for p in plans]


def stripe_extras(count: int, frames: int, fps: float) -> list[dict]:
    """One per stripe tile of a film of `frames` frames."""
    return [
        {
            "tile_index": i,
            "start_ms": frame_to_ms(i * STRIPE_TILE_WIDTH, fps),
            "end_ms": frame_to_ms(min(frames, (i + 1) * STRIPE_TILE_WIDTH), fps),
        }
        for i in range(count)
    ]


def cut_positions(plans: list[ScenePlan], fps: float) -> list[int]:
    """A cut is the boundary *between* scenes -- scene 0's own start
    (position 0) is the sequence start, not a cut."""
    return [frame_to_ms(p.start, fps) for p in plans[1:]]


def frame_ranges(ranges: list[tuple[int, int]], fps: float) -> list[tuple[int, int]]:
    """The frames of position ranges. Neighbours share their boundary frame
    exactly, as both round the same position; every clip has at least one
    frame."""
    found = []
    for start, end in ranges:
        first, last = ms_to_frame(start, fps), ms_to_frame(end, fps)
        found.append((first, max(last, first + 1)))
    return found


def adjoining(ranges: list[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    """Ranges grouped so that each group is read in one go: sorted, every
    one beginning where the one before ended."""
    groups: list[list[tuple[int, int]]] = []
    for r in sorted(set(ranges)):
        if groups and groups[-1][-1][1] == r[0]:
            groups[-1].append(r)
        else:
            groups.append([r])
    return groups
