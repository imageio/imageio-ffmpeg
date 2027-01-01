"""
Tests for locating the ffmpeg executable.
"""

import os
import sys

import pytest

from imageio_ffmpeg import _utils

pytestmark = pytest.mark.skipif(
    sys.platform.startswith("win"), reason="executable permission is POSIX-only"
)


@pytest.fixture
def bundled_exe(tmp_path, monkeypatch):
    """A bundled ffmpeg that lost its executable permission, as in #121."""
    exe = tmp_path / "ffmpeg-fake"
    exe.write_text("#!/bin/sh\necho 'ffmpeg version 9.0'\n")
    os.chmod(exe, 0o644)
    monkeypatch.setattr(_utils, "_get_bin_dir", lambda: str(tmp_path))
    monkeypatch.setattr(_utils, "FNAME_PER_PLATFORM", {"linux-x86_64": "ffmpeg-fake"})
    monkeypatch.setattr(_utils, "get_platform", lambda: "linux-x86_64")
    _utils._get_ffmpeg_exe.cache_clear()
    yield exe
    _utils._get_ffmpeg_exe.cache_clear()


def test_bundled_exe_without_execute_permission_is_repaired(bundled_exe):
    assert _utils._get_ffmpeg_exe() == str(bundled_exe)
    # Only the owner's execute bit is added; other permissions are kept.
    assert os.stat(bundled_exe).st_mode & 0o777 == 0o744


def test_bundled_exe_that_cannot_be_repaired_falls_through(bundled_exe, monkeypatch):
    def raise_oserror(*args):
        raise OSError("read-only filesystem")

    monkeypatch.setattr(os, "chmod", raise_oserror)
    # No exception, and the unusable bundled binary is not returned; the
    # conda/system locations below it get their chance instead.
    assert _utils._get_ffmpeg_exe() != str(bundled_exe)
