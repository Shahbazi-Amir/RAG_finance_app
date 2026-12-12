"""Sniff formats, strip image metadata and access uploads with directory file descriptors."""

from contextlib import contextmanager
import csv
import hashlib
from io import StringIO
import os
from pathlib import Path
import re
import stat
import struct
from unicodedata import category
from zlib import crc32


MAX_FILE = 10 * 1024 * 1024
MAX_MULTIPART = MAX_FILE + 32 * 1024
_FORMATS = {
    "xlsx": ("excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "csv": ("csv", "text/csv"), "pdf": ("pdf", "application/pdf"),
    "png": ("image", "image/png"), "jpg": ("image", "image/jpeg"),
    "jpeg": ("image", "image/jpeg"), "webp": ("image", "image/webp"),
}
PNG = b"\x89PNG\r\n\x1a\n"


class UploadError(ValueError):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def _invalid():
    return UploadError("ساختار محتوای فایل با قالب آن سازگار نیست.")


def _jpeg(data):
    if not data.startswith(b"\xff\xd8"):
        raise _invalid()
    out, position, scan, frame = bytearray(data[:2]), 2, False, False
    while position < len(data):
        if data[position] != 255:
            raise _invalid()
        end = position + 1
        while end < len(data) and data[end] == 255:
            end += 1
        if end == len(data):
            raise _invalid()
        marker = data[end]
        if marker == 217:
            if not scan or not frame:
                raise _invalid()
            return bytes(out + b"\xff\xd9")
        if marker == 0 or marker == 216 or 208 <= marker <= 215 or end + 3 > len(data):
            raise _invalid()
        size = int.from_bytes(data[end+1:end+3], "big")
        following = end + 1 + size
        if size < 2 or following > len(data):
            raise _invalid()
        if 192 <= marker <= 207 and marker not in {196, 200, 204}:
            frame = True
        # APP segments carry EXIF, XMP, IPTC and other application metadata.
        if not (224 <= marker <= 239 or marker == 254):
            out.extend(data[position:following])
        position = following
        if marker == 218:
            scan = True
            start = position
            while True:
                split = data.find(b"\xff", position)
                if split < 0 or split + 1 >= len(data):
                    raise _invalid()
                code = data[split + 1]
                if code == 0 or 208 <= code <= 215:
                    position = split + 2
                elif code == 255:
                    position = split + 1
                else:
                    out.extend(data[start:split])
                    position = split
                    break
    raise _invalid()


def _png(data):
    if not data.startswith(PNG):
        raise _invalid()
    out, offset, seen_idat = bytearray(PNG), len(PNG), False
    allowed = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"acTL", b"fcTL", b"fdAT"}
    while offset + 12 <= len(data):
        size, tag = struct.unpack_from(">I4s", data, offset)
        end = offset + size + 12
        if end > len(data) or (offset == len(PNG) and (tag != b"IHDR" or size != 13)):
            raise _invalid()
        if crc32(data[offset+4:end-4]) != int.from_bytes(data[end-4:end], "big"):
            raise _invalid()
        if tag in allowed:
            out.extend(data[offset:end])
        elif not (tag[0] & 32):
            raise _invalid()
        if tag == b"IDAT":
            seen_idat = True
        if tag == b"IEND":
            if size or not seen_idat:
                raise _invalid()
            return bytes(out)
        offset = end
    raise _invalid()


def _webp(data):
    if len(data) < 20 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise _invalid()
    if int.from_bytes(data[4:8], "little") + 8 != len(data):
        raise _invalid()
    chunks, offset, found = bytearray(b"WEBP"), 12, False
    # A nested animation frame has its own RIFF chunks. Restrict this importer to still images.
    while offset + 8 <= len(data):
        tag, size = struct.unpack_from("<4sI", data, offset)
        end = offset + 8 + size + (size & 1)
        if end > len(data) or tag in {b"ANIM", b"ANMF"}:
            raise _invalid()
        if tag in {b"VP8 ", b"VP8L", b"ALPH", b"VP8X"}:
            payload = bytearray(data[offset:end])
            if tag == b"VP8X":
                if size != 10 or payload[8] & 2:
                    raise _invalid()
                payload[8] &= ~(0x20 | 0x08 | 0x04)
            if tag == b"VP8 ":
                if size < 10 or payload[11:14] != b"\x9d\x01\x2a":
                    raise _invalid()
                found = True
            if tag == b"VP8L":
                if size < 5 or payload[8] != 0x2F:
                    raise _invalid()
                found = True
            chunks.extend(payload)
        offset = end
    if not found or offset != len(data):
        raise _invalid()
    return b"RIFF" + len(chunks).to_bytes(4, "little") + chunks


def csv_rows(data):
    # CSV has no signature: verify decoded plain text and a consistent tabular structure.
    try:
        text = data.decode("utf-8-sig")
        if any(category(char) == "Cc" and char not in "\r\n\t" for char in text):
            raise _invalid()
        dialect = csv.Sniffer().sniff(text[:16384], delimiters=",;\t")
        rows = []
        for row in csv.reader(StringIO(text, newline=""), dialect, strict=True):
            if len(rows) >= 5000 or len(row) > 80:
                raise UploadError("تعداد سطرها یا ستون‌های فایل بیش از حد مجاز است.")
            if any(cell.strip() for cell in row):
                rows.append(row)
        if not rows or len(rows[0]) < 2:
            raise _invalid()
        return rows
    except (UnicodeError, csv.Error) as exc:
        raise _invalid() from exc


def validate_file(filename, data, max_bytes):
    if (not filename or len(filename) > 200 or filename in {".", ".."} or
            re.search(r"[/\\]", filename) or any(category(char) in {"Cc", "Cf", "Cs"} and char not in "\u200c\u200d" for char in filename)):
        raise UploadError("نام فایل معتبر نیست.")
    ext = Path(filename).suffix.lower().removeprefix(".")
    if ext not in _FORMATS:
        raise UploadError("پسوند فایل مجاز نیست.", 415)
    if len(data) > max_bytes:
        raise UploadError("حجم فایل از سقف مجاز بیشتر است.", 413)
    if not data:
        raise _invalid()
    kind, mime = _FORMATS[ext]
    if ext == "xlsx" and not data.startswith(b"PK\x03\x04"):
        raise _invalid()
    if ext == "pdf" and (not re.match(br"%PDF-[12]\.\d(?:\r|\n)", data) or b"%%EOF" not in data[-2048:]):
        raise _invalid()
    if kind == "image":
        data = {"jpg": _jpeg, "jpeg": _jpeg, "png": _png, "webp": _webp}[ext](data)
    return ext, kind, mime, data


def owner_segment(owner):
    # Owner IDs matching the product contract remain recognizable. Legacy IDs are hashed.
    return owner if re.fullmatch(r"[A-Za-z0-9_-]{1,128}", owner) else "~" + hashlib.sha256(owner.encode()).hexdigest()


@contextmanager
def _directory(owner, create=False):
    root = Path(os.environ.get("PHASE4_UPLOADS_DIR") or "/var/lib/ragfinance/uploads")
    if not root.is_absolute():
        raise OSError("upload root must be absolute")
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    base = os.open(root, flags)
    try:
        segment = owner_segment(owner)
        if create:
            try:
                os.mkdir(segment, mode=0o700, dir_fd=base)
            except FileExistsError:
                pass
        fd = os.open(segment, flags, dir_fd=base)
        try:
            yield fd, segment
        finally:
            os.close(fd)
    finally:
        os.close(base)


def store(owner, ident, ext, data):
    name = f"{ident}.{ext}"
    with _directory(owner, create=True) as (folder, segment):
        fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=folder)
        try:
            with os.fdopen(fd, "wb") as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
        except BaseException:
            os.unlink(name, dir_fd=folder)
            raise
        return f"{segment}/{name}"


def _name(owner, relative):
    segment, sep, name = relative.partition("/")
    if not sep or segment != owner_segment(owner) or not re.fullmatch(
        r"[0-9a-f-]{36}\.(?:xlsx|csv|pdf|png|jpe?g|webp)", name
    ):
        raise OSError("invalid private upload path")
    return name


def remove(owner, relative):
    name = _name(owner, relative)
    try:
        with _directory(owner) as (folder, _):
            os.unlink(name, dir_fd=folder)
    except FileNotFoundError:
        pass


def quarantine(owner, relative):
    """Temporarily detach a file so the caller can recover if its transaction fails."""
    name = _name(owner, relative)
    shadow = "." + name + ".deleting"
    try:
        with _directory(owner) as (folder, _):
            current = os.stat(name, dir_fd=folder, follow_symlinks=False)
            if not stat.S_ISREG(current.st_mode):
                raise OSError("invalid private upload object")
            os.rename(name, shadow, src_dir_fd=folder, dst_dir_fd=folder)
    except FileNotFoundError:
        return lambda committed: None

    def finish(committed):
        with _directory(owner) as (folder, _):
            if committed:
                os.unlink(shadow, dir_fd=folder)
            else:
                os.rename(shadow, name, src_dir_fd=folder, dst_dir_fd=folder)
    return finish
