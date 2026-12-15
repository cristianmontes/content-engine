"""CLI behavior and installed package entry point tests."""

import json
import subprocess
import sys
import tomllib
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from content_engine import __version__
from content_engine.cli import app
from content_engine.diagnostics import DiagnosticReport, ExecutableDiagnostic

runner = CliRunner()


def test_help() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "doctor" in result.output
    assert "version" in result.output


def test_version_consistency() -> None:
    metadata = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.output.strip() == __version__ == version("content-engine")
    assert __version__ == metadata["project"]["version"]


def test_module_entry_point() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "content_engine", "--help"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0
    assert "doctor" in result.stdout


@pytest.mark.parametrize("ok", [True, False])
@pytest.mark.parametrize("json_output", [True, False])
def test_doctor_output_and_exit_code(ok: bool, json_output: bool) -> None:
    report = DiagnosticReport(
        content_engine_version=__version__,
        python_version="3.12.3",
        python_compatible=True,
        python_executable="/project/.venv/bin/python",
        virtual_environment=True,
        ffmpeg=ExecutableDiagnostic(
            name="ffmpeg",
            available=ok,
            version="6.1.1" if ok else None,
            error=None if ok else "Not found on PATH",
        ),
        ffprobe=ExecutableDiagnostic(name="ffprobe", available=True, version="6.1.1"),
    )
    with patch("content_engine.cli.collect_diagnostics", return_value=report):
        result = runner.invoke(app, ["doctor", *(["--json"] if json_output else [])])
    assert result.exit_code == (0 if ok else 1)
    if json_output:
        assert json.loads(result.output) == report.model_dump()
        assert json.loads(result.output)["ok"] is ok
    else:
        assert f"Overall: {'OK' if ok else 'FAIL'}" in result.output
        assert "Python executable: /project/.venv/bin/python" in result.output
