"""Contract tests for the Cloudflare build step in scripts/build.sh."""

import os
import subprocess
from pathlib import Path

import pytest

_BUILD_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "build.sh"


def _run_build(tmp_path: Path, *, pytest_exit_code: int) -> tuple[int, list[str]]:
    """Run build.sh with stub commands and return its exit code and the commands it ran."""
    calls = tmp_path / "calls.txt"
    for name, exit_code in (("uv", pytest_exit_code), ("python3", 0)):
        stub = tmp_path / name
        stub.write_text(
            f'#!/bin/sh\necho "{name} $*" >> "{calls}"\nexit {exit_code}\n', encoding="utf-8"
        )
        stub.chmod(0o755)
    result = subprocess.run(
        ["bash", str(_BUILD_SCRIPT)],
        env={"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"},
        check=False,
    )
    return result.returncode, calls.read_text(encoding="utf-8").splitlines()


def test_build_runs_the_tests_before_filling_the_ids(tmp_path: Path) -> None:
    exit_code, calls = _run_build(tmp_path, pytest_exit_code=0)
    assert exit_code == 0
    assert calls == ["uv run pytest", "python3 scripts/set_cloudflare_ids.py"]


@pytest.mark.parametrize("pytest_exit_code", [1, 2, 5])
def test_build_stops_when_the_tests_do_not_pass(tmp_path: Path, pytest_exit_code: int) -> None:
    exit_code, calls = _run_build(tmp_path, pytest_exit_code=pytest_exit_code)
    assert exit_code == pytest_exit_code
    assert calls == ["uv run pytest"]
