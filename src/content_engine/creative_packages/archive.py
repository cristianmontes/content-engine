"""Bounded classic ZIP reader for stored and raw DEFLATE members only."""

import hashlib
import os
import re
import stat
import struct
import unicodedata
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import BinaryIO

from .report import Limits, Member, PackageReport


class Reject(Exception):
    """A stable archive failure code with no external data."""


@dataclass(frozen=True)
class Entry:
    name: str
    offset: int
    packed: int
    size: int
    crc: int
    flags: int
    method: int


def _read(stream: BinaryIO, n: int) -> bytes:
    data = stream.read(n)
    if len(data) != n:
        raise Reject("ARCHIVE_INVALID")
    return data


def _directory(stream: BinaryIO, size: int, limits: Limits) -> tuple[list[Entry], int]:
    stream.seek(max(0, size - 65557))
    tail = stream.read(65557)
    end = tail.rfind(b"PK\x05\x06")
    if end < 0 or len(tail) - end < 22:
        raise Reject("ARCHIVE_INVALID")
    disk, start, n, count, length, offset, comment = struct.unpack_from(
        "<4H2IH", tail, end + 4
    )
    if (
        disk
        or start
        or n != count
        or not n
        or length + offset + 22 + comment != size
        or len(tail) - end != 22 + comment
    ):
        raise Reject("ARCHIVE_INVALID")
    if count > limits.entries or length > limits.directory_bytes:
        raise Reject("ARCHIVE_LIMIT_EXCEEDED")
    stream.seek(offset)
    entries = []
    seen = set()
    total = json_total = 0
    for _ in range(count):
        (
            sig,
            _,
            version,
            flags,
            method,
            _,
            _,
            crc,
            packed,
            raw,
            name_len,
            extra,
            note,
            volume,
            _,
            attr,
            local,
        ) = struct.unpack("<4s6H3I5H2I", _read(stream, 46))
        if sig != b"PK\x01\x02" or volume or version > 20:
            raise Reject("ARCHIVE_INVALID")
        if flags & 65:
            raise Reject("ARCHIVE_ENCRYPTED")
        if method not in (0, 8) or flags & ~0x806 or extra:
            raise Reject("ARCHIVE_UNSUPPORTED")
        kind = stat.S_IFMT(attr >> 16)
        if kind not in (0, stat.S_IFREG) or attr & 16:
            raise Reject("ARCHIVE_SPECIAL_ENTRY")
        if not 0 < name_len <= 320:
            raise Reject("ARCHIVE_UNSAFE_PATH")
        name = _read(stream, name_len).decode("utf8" if flags & 2048 else "cp437")
        _read(stream, note)
        normalized = unicodedata.normalize("NFC", name).casefold()
        if normalized in seen:
            raise Reject("ARCHIVE_DUPLICATE_ENTRY")
        seen.add(normalized)
        total += raw
        is_json = name.endswith(".json")
        if is_json:
            json_total += raw
        if (
            total > limits.total_bytes
            or json_total > limits.total_json_bytes
            or raw > (limits.json_bytes if is_json else limits.image_bytes)
            or raw > packed * limits.ratio
        ):
            raise Reject("ARCHIVE_LIMIT_EXCEEDED")
        if method == 0 and raw != packed:
            raise Reject("ARCHIVE_INVALID")
        entries.append(Entry(name, local, packed, raw, crc, flags, method))
    if stream.tell() != offset + length:
        raise Reject("ARCHIVE_INVALID")
    return entries, offset


def _layout(stream: BinaryIO, entries: list[Entry], end: int) -> str:
    roots = set()
    expected = 0
    for item in sorted(entries, key=lambda x: x.offset):
        name = item.name
        if not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}/(?:[A-Za-z0-9_-]+\.json|images/[A-Za-z0-9_-]+\.png)",
            name,
        ) or any(PureWindowsPath(p).is_reserved() for p in name.split("/")):
            raise Reject("ARCHIVE_UNSAFE_PATH")
        roots.add(name.split("/")[0])
        if item.offset != expected:
            raise Reject("ARCHIVE_INVALID")
        stream.seek(expected)
        sig, version, flags, method, _, _, crc, packed, raw, n, extra = struct.unpack(
            "<4s5H3I2H", _read(stream, 30)
        )
        if (
            sig != b"PK\x03\x04"
            or version > 20
            or extra
            or n != len(name)
            or _read(stream, n) != name.encode()
            or (flags, method, crc, packed, raw)
            != (item.flags, item.method, item.crc, item.packed, item.size)
        ):
            raise Reject("ARCHIVE_INVALID")
        expected = stream.tell() + packed
    if expected != end:
        raise Reject("ARCHIVE_INVALID")
    if len(roots) != 1:
        raise Reject("ARCHIVE_ROOT_AMBIGUOUS")
    return roots.pop()


def _inflate(stream: BinaryIO, item: Entry) -> bytes:
    stream.seek(item.offset + 30 + len(item.name))
    remaining = item.packed
    buf = bytearray()
    decoder = zlib.decompressobj(-15) if item.method == 8 else None
    while remaining:
        chunk = _read(stream, min(65536, remaining))
        remaining -= len(chunk)
        if decoder:
            chunk = decoder.decompress(chunk, item.size - len(buf) + 1)
            if decoder.unused_data or decoder.unconsumed_tail:
                raise Reject("ARCHIVE_INVALID")
        buf.extend(chunk)
        if len(buf) > item.size:
            raise Reject("ARCHIVE_LIMIT_EXCEEDED")
    if len(buf) != item.size or (decoder and not decoder.eof):
        raise Reject("ARCHIVE_INVALID")
    if zlib.crc32(buf) != item.crc:
        raise Reject("ARCHIVE_CRC_INVALID")
    if buf.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        raise Reject("ARCHIVE_NESTED")
    return bytes(buf)


def members(
    path: Path, limits: Limits, report: PackageReport
) -> Iterator[tuple[str, bytes]]:
    """Open a regular file once and preflight the whole layout before yielding."""
    if (
        any(p.is_symlink() for p in (*reversed(path.parents), path))
        or not path.is_file()
    ):
        raise Reject("ARCHIVE_UNREADABLE")
    with path.open("rb") as stream:
        yield from stream_members(stream, limits, report)


def stream_members(
    stream: BinaryIO, limits: Limits, report: PackageReport
) -> Iterator[tuple[str, bytes]]:
    """Validate and measure a freshly opened, caller-pinned regular input."""
    initial = os.fstat(stream.fileno())
    size = initial.st_size
    report.archive_bytes = size
    if size > limits.source_bytes:
        raise Reject("ARCHIVE_LIMIT_EXCEEDED")
    h = hashlib.sha256()
    remaining = size
    while remaining:
        part = _read(stream, min(remaining, 65536))
        remaining -= len(part)
        h.update(part)
    report.archive_sha256 = h.hexdigest()
    entries, end = _directory(stream, size, limits)
    report.root = _layout(stream, entries, end)
    for item in sorted(entries, key=lambda x: x.name):
        name = item.name.split("/", 1)[1]
        raw = _inflate(stream, item)
        report.inventory.append(
            Member(
                path=name,
                size_bytes=len(raw),
                compressed_bytes=item.packed,
                method=item.method,
                sha256=hashlib.sha256(raw).hexdigest(),
            )
        )
        yield name, raw
    final = os.fstat(stream.fileno())
    if (initial.st_size, initial.st_mtime_ns, initial.st_ctime_ns) != (
        final.st_size,
        final.st_mtime_ns,
        final.st_ctime_ns,
    ):
        report.archive_sha256 = None
        raise Reject("ARCHIVE_CHANGED")
