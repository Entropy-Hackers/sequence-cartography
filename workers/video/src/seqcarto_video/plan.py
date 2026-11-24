"""What the tasks compute, without a database, files or a video: frames to
positions and back, what a derivative says about itself, and what a clip
edit replaces by what."""

from __future__ import annotations

from dataclasses import dataclass

from .omimage import STRIPE_TILE_WIDTH, ScenePlan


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


@dataclass(frozen=True)
class ClipEdit:
    replaced: list[int]
    """Indices of the clips that go."""
    ranges: list[tuple[int, int]]
    """Frames [start, end) to render, one OM image each."""
    spans: list[tuple[int, int]]
    """The new clips' positions in ms."""


def plan_clip_edit(kind: str, clips: list[tuple[int, int]], at_ms: int, fps: float) -> ClipEdit:
    """Splits the clip at_ms is in, on the nearest frame, or joins the two
    clips meeting there. `clips` are (start_ms, end_ms) in order. Outer
    boundaries keep their exact stored positions, so neighbours and
    structure tags stay aligned."""
    if kind == "clip_split":
        index = next((i for i, (start, end) in enumerate(clips) if start < at_ms < end), None)
        if index is None:
            raise ValueError("split position is not inside a clip")
        start_ms, end_ms = clips[index]
        start, cut, end = (ms_to_frame(ms, fps) for ms in (start_ms, at_ms, end_ms))
        if not start < cut < end:
            raise ValueError("split position does not fall inside the clip")
        cut_ms = frame_to_ms(cut, fps)
        return ClipEdit([index], [(start, cut), (cut, end)], [(start_ms, cut_ms), (cut_ms, end_ms)])
    if kind == "clip_join":
        left = next((i for i, (_, end) in enumerate(clips) if end == at_ms), None)
        right = next((i for i, (start, _) in enumerate(clips) if start == at_ms), None)
        if left is None or right is None:
            raise ValueError("join position is not a boundary between two clips")
        start_ms, end_ms = clips[left][0], clips[right][1]
        return ClipEdit([left, right], [(ms_to_frame(start_ms, fps), ms_to_frame(end_ms, fps))], [(start_ms, end_ms)])
    raise ValueError(f"unknown clip edit {kind!r}")
