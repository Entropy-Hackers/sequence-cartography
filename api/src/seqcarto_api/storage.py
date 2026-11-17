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
