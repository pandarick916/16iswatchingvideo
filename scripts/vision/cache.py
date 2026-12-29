"""Content-aware caches for derived media artifacts.

The cache is deliberately small: identities are hashed dictionaries, results are
sealed with a checksum, and manifests are published with an atomic replace.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

SAMPLE_BYTES = 1024 * 1024


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")


def source_fingerprint(path: Path) -> dict:
    """Describe a source without keeping its absolute directory in the record."""
    file_path = Path(path).expanduser().resolve()
    stat = file_path.stat()
    hasher = hashlib.sha256()
    hasher.update(str(stat.st_size).encode("ascii"))
    with file_path.open("rb") as stream:
        hasher.update(stream.read(SAMPLE_BYTES))
        if stat.st_size > SAMPLE_BYTES:
            stream.seek(max(0, stat.st_size - SAMPLE_BYTES))
            hasher.update(stream.read(SAMPLE_BYTES))
    return {
        "name": file_path.name,
        "size_bytes": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "edge_sha256": hasher.hexdigest(),
    }


def _atomic_write(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(payload)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def write_manifest(path: Path, payload: dict) -> None:
    _atomic_write(Path(path), json.dumps(payload, ensure_ascii=False, indent=2))


def manifest_matches(path: Path, expected: dict) -> bool:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")) == expected
    except (OSError, ValueError, TypeError):
        return False


def result_path(directory: Path, identity: dict) -> Path:
    digest = hashlib.sha256(_canonical(identity)).hexdigest()
    return Path(directory) / f"{digest}.json"


def read_result(path: Path) -> dict | None:
    try:
        envelope = json.loads(Path(path).read_text(encoding="utf-8"))
        result = envelope["result"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(result, dict) or envelope.get("sha256") != hashlib.sha256(_canonical(result)).hexdigest():
        return None
    return result


def write_result(path: Path, result: dict) -> None:
    envelope = {"result": result, "sha256": hashlib.sha256(_canonical(result)).hexdigest()}
    _atomic_write(Path(path), json.dumps(envelope, ensure_ascii=False, indent=2))
