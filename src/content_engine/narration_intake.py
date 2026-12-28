"""Read-only, descriptor-relative discovery of operator-supplied recordings."""

import json
import os
import stat
import subprocess
from datetime import UTC, datetime
from hashlib import sha256

from pydantic import TypeAdapter, ValidationError

from .batch_service import _issue
from .creative_packages.report import Finding
from .creative_packages.transaction import stamp
from .domain.artifacts import PortablePath
from .readiness import NarrationCandidate
from .storage import linux as fs
from .storage.paths import StorageError, collision_key

_FORMATS = {"wav": "wav", "mp3": "mp3", "flac": "flac", "m4a": "mov"}
_PARTIAL = (".tmp", ".part", ".partial", ".crdownload", "~")


def inventory(
    fd: int, known: set[str], findings: list[Finding]
) -> dict[str, list[str]]:
    """Group aliases before selection and never descend into drop entries."""
    groups: dict[str, list[str]] = {}
    for name in sorted(
        os.listdir(fd), key=lambda n: (collision_key(n), os.fsencode(n))
    ):
        token = sha256(os.fsencode(name)).hexdigest()
        if name.startswith(".") or name.lower().endswith(_PARTIAL):
            findings.append(
                _issue("AUDIO_TEMPORARY", "Ignored transfer file.", "INFO", token)
            )
            continue
        stem, _, ext = name.rpartition(".")
        key = collision_key(stem)
        try:
            TypeAdapter(PortablePath).validate_python("narrations/" + name)
        except ValidationError:
            findings.append(
                _issue(
                    "AUDIO_UNSAFE_NAME",
                    "Use a portable recording name.",
                    "ERROR",
                    token,
                )
            )
            if key in known and ext.lower() in _FORMATS:
                groups.setdefault(key, []).append(name)
            continue
        if ext.lower() not in _FORMATS:
            findings.append(
                _issue(
                    "AUDIO_UNSUPPORTED",
                    "Unsupported recording extension.",
                    "REVIEW",
                    name,
                )
            )
        elif key not in known:
            findings.append(
                _issue("AUDIO_UNMATCHED", "No matching episode.", "REVIEW", name)
            )
        else:
            groups.setdefault(key, []).append(name)
    return groups


def _probe(fd: int, extension: str) -> bool:
    """Check for an audio packet in the declared container, without decoding."""
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-f",
            _FORMATS[extension],
            "-select_streams",
            "a:0",
            "-read_intervals",
            "%+#32",
            "-show_entries",
            "stream=sample_rate,codec_name:packet=size",
            "-of",
            "json",
            f"/proc/self/fd/{fd}",
        ],
        pass_fds=(fd,),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=15,
        check=False,
    )
    if probe.returncode:
        return False
    try:
        info = json.loads(probe.stdout)
        stream = info["streams"][0]
        return bool(
            stream.get("codec_name")
            and int(stream["sample_rate"]) > 0
            and any(int(packet["size"]) > 0 for packet in info["packets"])
        )
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        return False


def observe(fd: int, episode: str, name: str, ambiguous: bool) -> NarrationCandidate:
    """Observe one file. Explicit confirmation is required to mark it stable."""
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    # Use the filesystem's UTC change observation for a repeatable snapshot.
    observed = datetime.fromtimestamp(info.st_ctime, UTC)
    stem, _, ext = name.rpartition(".")
    owner = episode if stem == episode else None
    digest = None
    status: str = "UNVERIFIED"
    issues: list[Finding] = []
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        status = "UNSAFE"
        issues.append(
            _issue("AUDIO_UNSAFE", "Require a single-link regular recording.")
        )
    elif ambiguous:
        status = "AMBIGUOUS"
    elif not owner:
        status = "UNMATCHED"
    elif not info.st_size:
        status = "EMPTY"
        issues.append(_issue("AUDIO_EMPTY", "Supply a nonempty recording.", "REVIEW"))
    else:
        with os.fdopen(os.open(name, fs.READ, dir_fd=fd), "rb") as stream:
            handle = stream.fileno()
            if stamp(os.fstat(handle)) != stamp(info) or fs.mount_id(
                handle
            ) != fs.mount_id(fd):
                raise StorageError("Recording changed")
            hashed = sha256()
            remaining = info.st_size
            while remaining:
                chunk = stream.read(min(1 << 20, remaining))
                if not chunk:
                    raise StorageError("Short recording")
                hashed.update(chunk)
                remaining -= len(chunk)
            digest = hashed.hexdigest()
            if not _probe(handle, ext.lower()):
                status = "UNSAFE"
                issues.append(
                    _issue(
                        "AUDIO_INVALID",
                        "No readable audio packet in declared container.",
                    )
                )
            if stamp(os.fstat(handle)) != stamp(info):
                raise StorageError("Recording changed")
    if stamp(os.stat(name, dir_fd=fd, follow_symlinks=False)) != stamp(info):
        raise StorageError("Recording replaced")
    return NarrationCandidate.model_validate(
        dict(
            schema_version="1.0",
            episode_id=owner,
            relative_path="narrations/" + name,
            observed_at=observed,
            size_bytes=info.st_size,
            audio_sha256=digest,
            status=status,
            findings=tuple(issues),
        )
    )
