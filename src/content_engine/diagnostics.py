"""Read-only local diagnostics, independent of the command-line framework."""

import platform
import re
import shutil
import subprocess
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict, computed_field

from content_engine import __version__

SUBPROCESS_TIMEOUT_SECONDS = 5.0


class ExecutableDiagnostic(BaseModel):
    """Outcome of locating and invoking a required executable."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    available: bool
    version: str | None = None
    error: str | None = None

    # Pydantic supports this stack; mypy cannot type property decorators yet.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def ok(self) -> bool:
        return self.available and self.version is not None and self.error is None


class DiagnosticReport(BaseModel):
    """Bootstrap diagnostics only; this is not an episode package contract."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    content_engine_version: str
    python_version: str
    python_compatible: bool
    python_executable: str
    virtual_environment: bool
    ffmpeg: ExecutableDiagnostic
    ffprobe: ExecutableDiagnostic

    # Pydantic supports this stack; mypy cannot type property decorators yet.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def ok(self) -> bool:
        return self.python_compatible and self.ffmpeg.ok and self.ffprobe.ok


def check_executable(name: Literal["ffmpeg", "ffprobe"]) -> ExecutableDiagnostic:
    """Probe a local executable without exposing its stderr or configuration."""
    executable = shutil.which(name)
    if executable is None:
        return ExecutableDiagnostic(
            name=name, available=False, error="Not found on PATH"
        )
    try:
        result = subprocess.run(
            [executable, "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=SUBPROCESS_TIMEOUT_SECONDS,
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return ExecutableDiagnostic(
            name=name, available=True, error="Version check timed out"
        )
    except OSError:
        return ExecutableDiagnostic(
            name=name, available=True, error="Could not execute version check"
        )
    if result.returncode != 0:
        return ExecutableDiagnostic(
            name=name,
            available=True,
            error=f"Version check exited with status {result.returncode}",
        )
    # Extract only the version token, never build configuration or raw tool output.
    match = re.match(
        rf"{name} version ([A-Za-z0-9][A-Za-z0-9.+:~_-]*)\s", result.stdout
    )
    if match is None:
        return ExecutableDiagnostic(
            name=name, available=True, error="Unrecognized version output"
        )
    return ExecutableDiagnostic(name=name, available=True, version=match.group(1))


def collect_diagnostics() -> DiagnosticReport:
    """Inspect Python and local tools without network access or artifact writes."""
    return DiagnosticReport(
        content_engine_version=__version__,
        python_version=platform.python_version(),
        python_compatible=sys.version_info[:2] == (3, 12),
        python_executable=sys.executable,
        virtual_environment=sys.prefix != sys.base_prefix,
        ffmpeg=check_executable("ffmpeg"),
        ffprobe=check_executable("ffprobe"),
    )
