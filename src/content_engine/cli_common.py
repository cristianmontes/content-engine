"""Shared local command options and boundary errors."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from .storage.paths import StorageError

Root = Annotated[Path, typer.Option("--root")]
JsonOutput = Annotated[bool, typer.Option("--json")]


@contextmanager
def command_errors() -> Iterator[None]:
    """Present expected local operation failures without printing document contents."""
    try:
        yield
    except StorageError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    except ValidationError as error:
        issue = error.errors(include_input=False)[0]
        typer.echo(f"Invalid document or argument: {issue['msg']}", err=True)
        raise typer.Exit(1) from error
    except OSError as error:
        typer.echo(
            f"Storage failure: {error.strerror or 'check file access'}", err=True
        )
        raise typer.Exit(1) from error
