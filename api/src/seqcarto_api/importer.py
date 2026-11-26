"""Other kinds than film come in here (docs/konzept-sequenzarten.md, stage 3):
a sequence the analysis of its kind has computed (tools/werkstatt/export.py:
a folder with manifest.json and one picture per word and band) becomes a raw
sequence like an uploaded film -- with its parts, a clip picture per word
(the bands one under the other), where those may be divided, its spiral,
cut proposals at the words -- and a first document, which from then on is
edited like any other.

    python -m seqcarto_api.importer PROJECT_ID WORK_DIR [FILE ...]

FILE: the original data files of a kind without sound (GenBank, ...), kept
as the raw sequence's parts. Needs DATABASE_URL and SEQCARTO_STORAGE_ROOT.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from PIL import Image
from seqcarto_core.kinds import BY_ID
from sqlalchemy import select

from .documents import create_document, free_title
from .models import (
    AnalysisRun,
    AnalysisStatus,
    DerivativeKind,
    Project,
    SourceAsset,
    SourceDerivative,
    SourcePart,
    SourceProfile,
    SourceStatus,
    Suggestion,
)
from .storage import storage_root

# how many of a kind's unit one of the manifest's makes (it counts seconds,
# bases, orbits, events)
SCALE = {"s": 1000, "Umlauf": 1000, "Schwingung": 1000}
ICON_GEOMETRY = {"size": 256, "turns": 6, "innerRadius": 16, "outerRadius": 118, "band": 14}  # workers/video icon.py


def scale_of(manifest: dict) -> int:
    return SCALE.get(manifest["unit"], 1)


def stacked(work_dir: Path, word: dict, bands: list[dict]) -> Image.Image:
    """The word's picture: its bands one under the other, each in its first
    option -- the others are kept for the clip's attributes."""
    pictures = [Image.open(work_dir / word["files"][f"{b['id']}-{b['options'][0]['id']}"]).convert("RGB") for b in bands]
    width = pictures[0].width
    out = Image.new("RGB", (width, sum(p.height for p in pictures)), (251, 248, 243))
    y = 0
    for p in pictures:
        out.paste(p if p.width == width else p.resize((width, p.height)), (0, y))
        y += p.height
    return out


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def import_work(session, project: Project, work_dir: Path, files: list[Path] = ()) -> SourceAsset:
    manifest = json.loads((work_dir / "manifest.json").read_text())
    kind = BY_ID[manifest["kind"]]
    if project.kind != kind.id:
        raise ValueError(f"{manifest['id']} is {kind.id}, the project holds {project.kind}")
    k = scale_of(manifest)
    at = lambda v: round(v * k)  # noqa: E731
    source = SourceAsset(
        id=uuid.uuid4(), project_id=project.id, kind=kind.id, status=SourceStatus.UPLOADED,
        profile=SourceProfile.AUDIO if manifest["audio"] else SourceProfile.DATA,
        original_filename=manifest["title"], storage_key="", length=at(manifest["length"]),
    )
    session.add(source)
    session.flush()
    base = Path("sources") / str(project.id) / str(source.id)
    folder = storage_root() / base
    (folder / "pictures").mkdir(parents=True, exist_ok=True)

    # the parts: its recordings (played as one), or its data files
    if manifest["audio"]:
        for i, a in enumerate(manifest["audio"]):
            target = folder / "parts" / f"{i:02d}{Path(a['file']).suffix}"
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(work_dir / a["file"], target)
            source.parts.append(SourcePart(ordinal=i, title=Path(a["file"]).stem, original_filename=a["file"], storage_key=str(base / "parts" / target.name),
                                           start=at(a["start"]), end=at(a["end"]), checksum=sha256(target)))
        whole = folder / "sound.m4a"
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as listing:
            listing.write("".join(f"file '{p.as_posix()}'\n" for p in sorted((folder / "parts").iterdir())))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", listing.name, "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(whole)], check=True)
        Path(listing.name).unlink()
        source.storage_key = str(base / "sound.m4a")
    else:
        for i, f in enumerate(files):
            target = folder / "parts" / f"{i:02d}-{f.name}"
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(f, target)
            source.parts.append(SourcePart(ordinal=i, title="", original_filename=f.name, storage_key=str(base / "parts" / target.name),
                                           start=0 if i == 0 else source.length, end=source.length, checksum=sha256(target)))
        source.storage_key = source.parts[0].storage_key if source.parts else ""
    source.checksum = sha256(storage_root() / source.storage_key) if source.storage_key else None

    # a clip picture per word; cuts proposed between words
    run = AnalysisRun(source_id=source.id, kind="import", params={"work": manifest["id"], "version": manifest["version"]}, status=AnalysisStatus.READY, progress=1.0)
    session.add(run)
    session.flush()
    bands = manifest["bands"]
    for i, word in enumerate(manifest["words"]):
        picture = stacked(work_dir, word, bands)
        name = f"pictures/w{i:04d}.webp"
        picture.save(folder / name, quality=88)
        start, end = at(word["start"]), at(word["end"])
        session.add(SourceDerivative(source_id=source.id, kind=DerivativeKind.OM_TILE, storage_key=str(base / name), extra={
            "start_ms": start, "end_ms": end, "breaks": word["breaks"], "base": True, "height": picture.height,
            "label": word["label"], "info": word["info"],
            "bands": {f"{b['id']}-{o['id']}": str(base / "pictures" / f"w{i:04d}-{b['id']}-{o['id']}.webp") for b in bands for o in b["options"]},
        }))
        for b in bands:  # every option of every band, for the clip's attributes later
            for o in b["options"]:
                shutil.copyfile(work_dir / word["files"][f"{b['id']}-{o['id']}"], folder / "pictures" / f"w{i:04d}-{b['id']}-{o['id']}.webp")
        if i:
            session.add(Suggestion(analysis_run_id=run.id, kind="cut_candidate", position=start))
    spiral = next((s for s in manifest["spirals"] if s["kind"] == "equal"), None)
    if spiral:
        shutil.copyfile(work_dir / spiral["file"], folder / "spiral.webp")
        session.add(SourceDerivative(source_id=source.id, kind=DerivativeKind.ICON, storage_key=str(base / "spiral.webp"), extra={"geometry": ICON_GEOMETRY}))
    source.status = SourceStatus.READY
    session.flush()

    # the first document: a clip per word, the chapters as headings, the rest as proposed
    cuts = sorted({at(w["start"]) for w in manifest["words"][1:]} - {0, source.length})
    paragraphs: list[tuple[int, str, str | None]] = []
    chapters = {at(c["start"]): c["title"] for c in manifest["chapters"]} if len(manifest["chapters"]) > 1 else {}
    form = {at(h["start"]): h for h in (manifest.get("form") or {}).get("headings", [])}
    for p in sorted({*chapters, *(at(p["start"]) for p in manifest["paragraphs"]), *form}):
        if p in chapters:
            paragraphs.append((p, chapters[p], "H1"))
        if p in form:
            h = form[p]
            paragraphs.append((p, f"{h['style']}: {h['title']}" if h["title"] else h["style"], "H2"))
        # the text the clips stand in, under the headings
        paragraphs.append((p, next((q["label"] for q in manifest["paragraphs"] if at(q["start"]) == p), ""), None))
    create_document(session, source, free_title(session, project.id, manifest["title"]), cuts=cuts, title_paragraph=True, paragraphs=paragraphs)
    return source


def main(argv: list[str]) -> None:
    from .database import get_session
    from .app import create_app

    project_id, work_dir, files = uuid.UUID(argv[0]), Path(argv[1]), [Path(f) for f in argv[2:]]
    with create_app().app_context():
        session = get_session()
        project = session.get(Project, project_id)
        manifest = json.loads((work_dir / "manifest.json").read_text())
        there = session.scalar(select(SourceAsset).where(SourceAsset.project_id == project_id, SourceAsset.original_filename == manifest["title"]))
        if there is not None:
            print(f"schon da: {manifest['title']}")
            return
        source = import_work(session, project, work_dir, files)
        session.commit()
        from .tasks_client import enqueue_respiral

        try:
            enqueue_respiral(str(source.id))
        except Exception as exc:  # no broker from here: the spiral can be wound later
            print(f"Spirale nach Länge nicht bestellt ({exc.__class__.__name__}); nachholen: python -m seqcarto_video.respiral")
        print(f"eingelesen: {manifest['title']} ({len(manifest['words'])} Clips) -> {source.id}")


if __name__ == "__main__":
    main(sys.argv[1:])
