"""Tier-2 unit tests for vibe4fpga-platform. No external tools required."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from vibe4fpga_platform import (
    ProcessTimeoutError,
    ToolNotFoundError,
    find_tool,
    long_path,
    normalize_for_subprocess,
    require_tool,
    run,
    scratch_dir,
    scratch_file,
)
from vibe4fpga_platform import paths as paths_mod


def test_scratch_dir_exists_and_is_unique():
    a = scratch_dir("t_")
    b = scratch_dir("t_")
    assert a.is_dir() and b.is_dir()
    assert a != b
    assert a.name.startswith("t_")


def test_scratch_file_shares_parent_and_keeps_suffix():
    f1 = scratch_file(".vvp")
    f2 = scratch_file(".vvp")
    assert f1.parent == f2.parent
    assert f1.parent.is_dir()
    assert f1 != f2
    assert f1.suffix == ".vvp"
    assert not f1.exists()


def test_long_path_passthrough_on_posix(monkeypatch):
    monkeypatch.setattr(paths_mod, "IS_WINDOWS", False)
    p = "a" * 300
    assert long_path(p) == Path(p)


def test_long_path_prefixes_only_long_paths_on_windows(monkeypatch):
    monkeypatch.setattr(paths_mod, "IS_WINDOWS", True)
    short = long_path("short")
    assert not str(short).startswith("\\\\?\\")
    long_ = long_path("x" * 300)
    assert str(long_).startswith("\\\\?\\")


def test_long_path_keeps_existing_prefix(monkeypatch):
    monkeypatch.setattr(paths_mod, "IS_WINDOWS", True)
    p = "\\\\?\\C:\\already"
    assert str(long_path(p)) == p


def test_normalize_for_subprocess_none():
    assert normalize_for_subprocess(None) is None


def test_find_tool_env_override(tmp_path, monkeypatch):
    exe = tmp_path / "fake-tool"
    exe.write_text("")
    monkeypatch.setenv("FAKE_TOOL_PATH", str(exe))
    assert find_tool("definitely-not-on-path-xyz", env_var="FAKE_TOOL_PATH") == exe


def test_find_tool_missing_returns_none():
    assert find_tool("definitely-not-on-path-xyz") is None


def test_require_tool_missing_raises():
    with pytest.raises(ToolNotFoundError):
        require_tool("definitely-not-on-path-xyz")


async def test_run_captures_output_and_forces_utf8():
    res = await run([
        sys.executable, "-c",
        "import os,sys; print(os.environ['PYTHONIOENCODING']); "
        "sys.stderr.write('err'); sys.exit(3)",
    ])
    assert res.returncode == 3
    assert not res.ok
    assert res.stdout_text().strip() == "utf-8"
    assert res.stderr_text() == "err"


async def test_run_passes_stdin_and_extra_env():
    res = await run(
        [sys.executable, "-c",
         "import os,sys; print(sys.stdin.read() + os.environ['EXTRA_X'])"],
        stdin=b"hello-",
        env={"EXTRA_X": "world"},
    )
    assert res.ok
    assert res.stdout_text().strip() == "hello-world"


async def test_run_timeout_raises():
    with pytest.raises(ProcessTimeoutError):
        await run([sys.executable, "-c", "import time; time.sleep(10)"], timeout=0.5)
