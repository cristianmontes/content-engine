"""Isolated diagnostics tests; no installed multimedia tools are needed."""

import subprocess
from unittest.mock import patch

import pytest

from content_engine import __version__
from content_engine.diagnostics import (
    SUBPROCESS_TIMEOUT_SECONDS,
    check_executable,
    collect_diagnostics,
)


def tool_result(name: str) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=[name, "-version"],
        returncode=0,
        stdout=f"{name} version 6.1.1 Copyright\n",
    )


def test_successful_diagnostics() -> None:
    with (
        patch("content_engine.diagnostics.shutil.which", return_value="/usr/bin/tool"),
        patch(
            "content_engine.diagnostics.subprocess.run",
            side_effect=[tool_result("ffmpeg"), tool_result("ffprobe")],
        ) as run,
        patch("content_engine.diagnostics.sys.version_info", (3, 12, 3)),
        patch("content_engine.diagnostics.sys.prefix", "/project/.venv"),
        patch("content_engine.diagnostics.sys.base_prefix", "/usr"),
    ):
        report = collect_diagnostics()
    assert report.ok
    assert report.virtual_environment
    assert report.content_engine_version == __version__
    assert report.ffmpeg.version == "6.1.1"
    assert report.ffprobe.version == "6.1.1"
    assert run.call_count == 2
    run.assert_called_with(
        ["/usr/bin/tool", "-version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
        check=False,
        shell=False,
    )


@pytest.mark.parametrize("missing", ["ffmpeg", "ffprobe"])
def test_missing_executable(missing: str) -> None:
    def which(name: str) -> str | None:
        return None if name == missing else f"/usr/bin/{name}"

    other = "ffprobe" if missing == "ffmpeg" else "ffmpeg"
    with (
        patch("content_engine.diagnostics.shutil.which", side_effect=which),
        patch(
            "content_engine.diagnostics.subprocess.run", return_value=tool_result(other)
        ),
    ):
        report = collect_diagnostics()
    result = report.ffmpeg if missing == "ffmpeg" else report.ffprobe
    assert not result.available
    assert result.error == "Not found on PATH"
    assert not report.ok


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (OSError("private detail"), "Could not execute version check"),
        (subprocess.TimeoutExpired("ffmpeg", 5), "Version check timed out"),
    ],
)
def test_invocation_exception(failure: Exception, message: str) -> None:
    with (
        patch(
            "content_engine.diagnostics.shutil.which", return_value="/usr/bin/ffmpeg"
        ),
        patch("content_engine.diagnostics.subprocess.run", side_effect=failure),
    ):
        result = check_executable("ffmpeg")
    assert result.available
    assert not result.ok
    assert result.error == message


def test_failed_exit_does_not_disclose_output() -> None:
    with (
        patch(
            "content_engine.diagnostics.shutil.which", return_value="/usr/bin/ffmpeg"
        ),
        patch(
            "content_engine.diagnostics.subprocess.run",
            return_value=subprocess.CompletedProcess(
                ["ffmpeg"], 2, "private", "secret"
            ),
        ),
    ):
        result = check_executable("ffmpeg")
    assert not result.ok
    assert result.error == "Version check exited with status 2"
    assert "secret" not in result.model_dump_json()
    assert "private" not in result.model_dump_json()


def test_unrecognized_output() -> None:
    with (
        patch(
            "content_engine.diagnostics.shutil.which", return_value="/usr/bin/ffmpeg"
        ),
        patch(
            "content_engine.diagnostics.subprocess.run",
            return_value=subprocess.CompletedProcess(
                ["ffmpeg"], 0, "unexpected output"
            ),
        ),
    ):
        result = check_executable("ffmpeg")
    assert not result.ok
    assert result.error == "Unrecognized version output"


@pytest.mark.parametrize("python_version", [(3, 11, 9), (3, 13, 0)])
def test_unsupported_python(python_version: tuple[int, int, int]) -> None:
    with (
        patch("content_engine.diagnostics.sys.version_info", python_version),
        patch("content_engine.diagnostics.shutil.which", return_value="/usr/bin/tool"),
        patch(
            "content_engine.diagnostics.subprocess.run",
            side_effect=[tool_result("ffmpeg"), tool_result("ffprobe")],
        ),
    ):
        report = collect_diagnostics()
    assert not report.python_compatible
    assert not report.ok


def test_no_virtual_environment_is_informational() -> None:
    with (
        patch("content_engine.diagnostics.sys.prefix", "/usr"),
        patch("content_engine.diagnostics.sys.base_prefix", "/usr"),
        patch("content_engine.diagnostics.sys.version_info", (3, 12, 3)),
        patch("content_engine.diagnostics.shutil.which", return_value="/usr/bin/tool"),
        patch(
            "content_engine.diagnostics.subprocess.run",
            side_effect=[tool_result("ffmpeg"), tool_result("ffprobe")],
        ),
    ):
        report = collect_diagnostics()
    assert not report.virtual_environment
    assert report.ok
