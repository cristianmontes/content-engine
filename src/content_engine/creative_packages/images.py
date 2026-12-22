"""PNG preflight and bounded local frame decoding."""

import os
import struct
import subprocess
import zlib

from .report import Image, Limits, PackageReport, VisualProfile


def _scanline_bytes(data: bytes) -> int:
    """Compute exact filtered scanline length, including the seven Adam7 passes."""
    w, h, depth, color, _, _, interlaced = struct.unpack(">IIBBBBB", data[16:29])
    bits = depth * {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
    passes = [(0, 0, 1, 1)]
    if interlaced:
        passes = [
            (0, 0, 8, 8),
            (4, 0, 8, 8),
            (0, 4, 4, 8),
            (2, 0, 4, 4),
            (0, 2, 2, 4),
            (1, 0, 2, 2),
            (0, 1, 1, 2),
        ]
    total = 0
    for x, y, dx, dy in passes:
        width = (w - x + dx - 1) // dx
        height = (h - y + dy - 1) // dy
        if width and height:
            total += height * (1 + (width * bits + 7) // 8)
    return total


def _chunks(data: bytes) -> bool:
    """Check chunk boundaries, integrity and static PNG layout before FFmpeg."""
    pos = 8
    remaining = _scanline_bytes(data)
    decoder = zlib.decompressobj()
    idat = False
    finished = False
    palette = False
    count = 0
    while pos + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + 8 + length
        count += 1
        if (
            end + 4 > len(data)
            or count > 4096
            or zlib.crc32(data[pos + 4 : end]) != int.from_bytes(data[end : end + 4])
        ):
            return False
        if kind == b"IEND":
            return (
                decoder.eof and not remaining and length == 0 and end + 4 == len(data)
            )
        if idat and kind != b"IDAT":
            finished = True
        if kind == b"IDAT":
            if finished or (data[25] == 3 and not palette):
                return False
            idat = True
            for start in range(pos + 8, end, 65536):
                chunk = data[start : min(start + 65536, end)]
                while chunk:
                    try:
                        block = decoder.decompress(chunk, min(65536, remaining + 1))
                    except zlib.error:
                        return False
                    remaining -= len(block)
                    if remaining < 0 or decoder.unused_data:
                        return False
                    chunk = decoder.unconsumed_tail
        elif kind == b"PLTE":
            if (
                palette
                or idat
                or data[25] in (0, 4)
                or not 0 < length <= 768
                or length % 3
            ):
                return False
            palette = True
        elif kind == b"IHDR":
            if pos != 8:
                return False
        elif kind not in (
            b"caBX",
            b"pHYs",
            b"gAMA",
            b"sRGB",
            b"cHRM",
            b"tEXt",
            b"tIME",
            b"bKGD",
            b"tRNS",
            b"sBIT",
        ):
            return False
        pos = end + 4
    return False


def _decode(data: bytes, limits: Limits, item: Image, report: PackageReport) -> None:
    command = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-xerror",
        "-abort_on",
        "empty_output",
        "-max_alloc",
        "134217728",
        "-protocol_whitelist",
        "pipe",
        "-f",
        "image2pipe",
        "-c:v",
        "png",
        "-threads",
        "1",
        "-i",
        "pipe:0",
        "-frames:v",
        "1",
        "-f",
        "null",
        "-",
    ]
    try:
        result = subprocess.run(
            command,
            input=data,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=limits.decode_seconds,
            check=False,
            shell=False,
            env={"PATH": os.environ.get("PATH", os.defpath)},
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        item.decode = "UNAVAILABLE"
        report.add(
            "IMAGE_DECODE_TIMEOUT"
            if isinstance(exc, subprocess.TimeoutExpired)
            else "IMAGE_DECODER_UNAVAILABLE",
            "Full decoding unavailable. Check FFmpeg and limits.",
            item.path,
            severity="REVIEW",
        )
        return
    except (OSError, subprocess.SubprocessError):
        item.decode = "UNAVAILABLE"
        report.add(
            "DECODER_FAILURE", "Decoder invocation failed. Check runtime.", item.path
        )
        return
    if result.returncode < 0:
        item.decode = "UNAVAILABLE"
        report.add("DECODER_FAILURE", "Decoder terminated unexpectedly.", item.path)
        return
    if result.returncode:
        item.decode = "FAIL"
        report.add("IMAGE_DECODE_FAILED", "FFmpeg rejected the PNG data.", item.path)
    else:
        item.decode = "PASS"


def examine(
    data: bytes, report: PackageReport, limits: Limits, profile: VisualProfile
) -> None:
    """Measure from IHDR and optionally require a complete frame."""
    member = report.inventory[-1]
    item = Image(path=member.path, sha256=member.sha256, header="FAIL")
    if any(i.sha256 == item.sha256 for i in report.images):
        report.add(
            "IMAGE_DUPLICATE",
            "Identical image bytes also used elsewhere.",
            item.path,
            severity="WARNING",
        )
    report.images.append(item)
    if (
        len(data) < 33
        or data[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        or zlib.crc32(data[12:29]) != int.from_bytes(data[29:33])
    ):
        report.add("IMAGE_INVALID", "Invalid PNG signature or IHDR.", item.path)
        return
    w, h, depth, color, compression, filtering, interlace = struct.unpack(
        ">IIBBBBB", data[16:29]
    )
    item.width, item.height, item.bit_depth, item.color_type = w, h, depth, color
    if (
        not w
        or not h
        or max(w, h) > limits.dimension
        or w * h > limits.pixels
        or compression
        or filtering
        or interlace > 1
        or color not in (0, 2, 3, 4, 6)
        or depth
        not in {
            0: (1, 2, 4, 8, 16),
            2: (8, 16),
            3: (1, 2, 4, 8),
            4: (8, 16),
            6: (8, 16),
        }[color]
    ):
        report.add(
            "IMAGE_INVALID",
            "Invalid IHDR or dimensions outside safety limits.",
            item.path,
        )
        return
    item.header = "PASS"
    item.aspect_ratio = w / h
    r = item.aspect_ratio / (profile.target_width / profile.target_height)
    item.relative_deviation = abs(r - 1)
    item.cover_crop_fraction = 1 - min(r, 1 / r)
    item.upscale_factor = max(profile.target_width / w, profile.target_height / h)
    item.profile_pass = (
        w >= profile.minimum_width
        and h >= profile.minimum_height
        and item.relative_deviation <= profile.max_deviation
        and item.cover_crop_fraction <= profile.max_crop
        and item.upscale_factor <= profile.max_upscale
    )
    if not item.profile_pass:
        report.add(
            "IMAGE_PROFILE_DEVIATION",
            "Outside the selected visual profile.",
            item.path,
            severity="WARNING",
        )
    if report.mode == "validate":
        if not _chunks(data):
            item.decode = "FAIL"
            report.add(
                "IMAGE_INVALID", "Corrupt or unsupported PNG chunk layout.", item.path
            )
        else:
            _decode(data, limits, item, report)
