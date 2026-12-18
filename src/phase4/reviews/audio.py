"""Private, immutable consultation audio stored outside the repository."""

import os
from pathlib import Path
from uuid import UUID, uuid4

from .service import ReviewError, consultation_case

MAX_AUDIO_BYTES = 10 * 1024 * 1024
AUDIO_TYPES = {"mp3": "audio/mpeg", "m4a": "audio/mp4", "ogg": "audio/ogg", "wav": "audio/wav"}


def _valid_audio(kind, data):
    return {
        "mp3": data.startswith(b"ID3") or len(data) >= 2 and data[0] == 255 and data[1] & 224 == 224,
        "m4a": len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in (b"M4A ", b"M4B "),
        "ogg": data.startswith(b"OggS") and (b"OpusHead" in data[:4096] or b"\x01vorbis" in data[:4096]),
        "wav": data.startswith(b"RIFF") and data[8:12] == b"WAVE",
    }.get(kind, False)


def _directory():
    configured = os.getenv("PHASE4_CONSULTATION_AUDIO_DIR", "")
    path = Path(configured)
    if not path.is_absolute():
        raise ReviewError(503, "AUDIO_STORAGE_UNAVAILABLE")
    root = path.resolve()
    repo = Path(__file__).resolve().parents[3]
    if root == repo or repo in root.parents:
        raise ReviewError(503, "AUDIO_STORAGE_UNAVAILABLE")
    try:
        if root.stat().st_mode & 0o077:
            raise ReviewError(503, "AUDIO_STORAGE_UNAVAILABLE")
        return os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        raise ReviewError(503, "AUDIO_STORAGE_UNAVAILABLE") from None


def upload(conn, code, kind, data, created):
    if not 1 <= len(data) <= MAX_AUDIO_BYTES or not _valid_audio(kind, data):
        raise ReviewError(422, "INVALID_AUDIO")
    key = str(uuid4())
    metadata = consultation_case(conn, "upload", code, {
        "storage_key": key, "format": kind, "size_bytes": len(data),
    })
    directory = _directory()
    try:
        fd = os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        created.append(key)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        raise ReviewError(503, "AUDIO_STORAGE_UNAVAILABLE") from None
    finally:
        os.close(directory)
    return {key: value for key, value in metadata.items() if key != "storage_key"}


def discard(created):
    if not created:
        return
    try:
        directory = _directory()
        try:
            for key in created:
                os.unlink(key, dir_fd=directory)
        finally:
            os.close(directory)
    except (OSError, ReviewError):
        pass


def download(conn, code):
    metadata = consultation_case(conn, "download", code)
    directory = _directory()
    try:
        fd = os.open(str(UUID(metadata["storage_key"])), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            data = stream.read(MAX_AUDIO_BYTES + 1)
        if len(data) != metadata["size_bytes"] or not _valid_audio(metadata["format"], data):
            raise ReviewError(503, "AUDIO_STORAGE_UNAVAILABLE")
        return data, AUDIO_TYPES[metadata["format"]]
    except OSError:
        raise ReviewError(503, "AUDIO_STORAGE_UNAVAILABLE") from None
    finally:
        os.close(directory)
