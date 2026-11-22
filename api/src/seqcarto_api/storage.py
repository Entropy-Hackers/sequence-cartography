"""Local-disk object storage for this milestone. storage_key is always a
relative path under the configured root; nothing stores or trusts an
absolute path or a client-supplied path. Swapping this for MinIO/S3 in
deploy/compose.yaml later only touches this module -- callers only ever
deal in storage_key strings, never filesystem paths."""

from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path

from werkzeug.datastructures import FileStorage


def storage_root() -> Path:
    # Resolved to an absolute path: the API process and worker processes
    # each construct this independently, and storage_key values must
    # mean the same thing regardless of either process's cwd.
    root = Path(os.environ.get("SEQCARTO_STORAGE_ROOT", "./data/storage")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def resolve(storage_key: str) -> Path:
    return storage_root() / storage_key


def save_upload(file_storage: FileStorage, *, project_id: uuid.UUID) -> tuple[str, str]:
    """Streams the upload to disk, hashing as it goes, and returns
    (storage_key, sha256_hex). Never calls file_storage.filename.lower()
    into the storage key -- only the generated id -- so there is no path
    traversal surface from a hostile Content-Disposition filename."""

    source_id = uuid.uuid4()
    storage_key = f"sources/{project_id}/{source_id}/original"
    dest = resolve(storage_key)
    dest.parent.mkdir(parents=True, exist_ok=True)

    digest = hashlib.sha256()
    with dest.open("wb") as out:
        while chunk := file_storage.stream.read(1024 * 1024):
            digest.update(chunk)
            out.write(chunk)

    return storage_key, digest.hexdigest()


# Heights (px) a scaled copy of an image derivative comes in. A request
# asks for the height it shows the image at (times the screen's pixel
# ratio); it gets the next size up, so a handful of copies per image
# serve every zoom level.
SCALED_HEIGHTS = (48, 96, 192, 384)


def scaled_height(requested: int) -> int | None:
    """The stored size for a requested display height, or None when only
    the original is large enough."""
    return next((h for h in SCALED_HEIGHTS if h >= requested), None)


def scaled_image(path: Path, height: int) -> Path:
    """A JPEG copy of the image at `path`, `height` px high, made once and
    kept next to it (`<name>.h<height>.jpg`). OM images are up to 40 000
    px wide at 618 px high but shown about 40 px high: the browser would
    otherwise download and decode hundreds of MB to show a few. Returns
    the original when it is not larger than asked for."""
    out = path.with_name(f"{path.stem}.h{height}.jpg")
    if out.exists() and out.stat().st_mtime >= path.stat().st_mtime:
        return out
    from PIL import Image  # only the image endpoint needs it

    with Image.open(path) as image:
        if image.height <= height:
            return path
        width = max(1, round(image.width * height / image.height))
        # JPEG: decode at a reduced scale right away (DCT scaling), much
        # cheaper than decoding the full image and shrinking it after.
        image.draft("RGB", (width, height))
        scaled = image.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
    tmp = out.with_name(f"{out.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    scaled.save(tmp, "JPEG", quality=82, optimize=True)
    tmp.replace(out)  # atomic: a parallel request sees the old or the new file, never half of one
    return out
