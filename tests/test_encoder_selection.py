"""
Tests for shape- and pixel-format-aware H.264 encoder selection (issue #73).
"""

import io
import os
import tempfile
from unittest import mock

import pytest

from imageio_ffmpeg import _io


def test_ffmpeg_test_encoder_passes_size_and_pix_fmt():
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return mock.Mock(returncode=0)

    with (
        mock.patch.object(_io, "get_ffmpeg_exe", return_value="ffmpeg"),
        mock.patch.object(_io.subprocess, "run", side_effect=fake_run),
    ):
        assert _io.ffmpeg_test_encoder("libx264")
        assert _io.ffmpeg_test_encoder("libx264", size=(64, 48), pix_fmt="yuv420p")

    assert any("256x256" in arg for arg in calls[0])
    assert calls[0][calls[0].index("-frames:v") + 1] == "1"
    assert "-pix_fmt" not in calls[0]

    assert any("64x48" in arg for arg in calls[1])
    assert calls[1][calls[1].index("-frames:v") + 1] == "1"
    assert "-pix_fmt" in calls[1]
    assert calls[1][calls[1].index("-pix_fmt") + 1] == "yuv420p"


def test_get_first_available_h264_encoder_depends_on_size_and_pix_fmt():
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        encoder = cmd[cmd.index("-vcodec") + 1]
        pix_fmt = cmd[cmd.index("-pix_fmt") + 1] if "-pix_fmt" in cmd else None
        is_small = any("64x64" in arg for arg in cmd)
        # Simulate hardware encoder rejecting small shapes (e.g. NVENC < 145px)
        if encoder == "h264_nvenc" and is_small:
            return mock.Mock(returncode=1)
        # Simulate libx264 rejecting rgb24 while libx264rgb accepts it
        if encoder == "libx264" and pix_fmt == "rgb24":
            return mock.Mock(returncode=1)
        return mock.Mock(returncode=0)

    _io.get_first_available_h264_encoder.cache_clear()
    try:
        with (
            mock.patch.object(_io, "get_ffmpeg_exe", return_value="ffmpeg"),
            mock.patch.object(
                _io,
                "get_compiled_h264_encoders",
                return_value=("h264_nvenc", "libx264", "libx264rgb"),
            ),
            mock.patch.object(_io.subprocess, "run", side_effect=fake_run),
        ):
            assert (
                _io.get_first_available_h264_encoder(size=(256, 256), pix_fmt="yuv420p")
                == "h264_nvenc"
            )
            assert (
                _io.get_first_available_h264_encoder(size=(64, 64), pix_fmt="yuv420p")
                == "libx264"
            )
            assert (
                _io.get_first_available_h264_encoder(size=(64, 64), pix_fmt="rgb24")
                == "libx264rgb"
            )
            calls_before_repeat = len(calls)
            assert (
                _io.get_first_available_h264_encoder(size=(64, 64), pix_fmt="yuv420p")
                == "libx264"
            )
            assert len(calls) == calls_before_repeat
    finally:
        _io.get_first_available_h264_encoder.cache_clear()


@pytest.mark.parametrize(
    "macro_block_size, expected_size",
    [
        (16, (48, 64)),
        (1, (40, 50)),
    ],
)
def test_write_frames_selects_encoder_for_output_shape_and_pix_fmt(
    macro_block_size, expected_size
):
    captured_popen = []

    class DummyProc:
        def __init__(self, cmd, *args, **kwargs):
            captured_popen.append(list(cmd))
            self.stdin = io.BytesIO()
            self.stdout = io.BytesIO()

        def poll(self):
            return 0

    def fake_run(cmd, **kwargs):
        encoder = cmd[cmd.index("-vcodec") + 1]
        pix_fmt = cmd[cmd.index("-pix_fmt") + 1] if "-pix_fmt" in cmd else None
        # Hardware encoder only accepts >= 48x64 and yuv420p
        if encoder == "h264_nvenc":
            if not any("48x64" in arg for arg in cmd) or pix_fmt != "yuv420p":
                return mock.Mock(returncode=1)
        return mock.Mock(returncode=0)

    _io.get_first_available_h264_encoder.cache_clear()
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = os.path.join(tmpdir, "out.mp4")
            with (
                mock.patch.object(_io, "get_ffmpeg_exe", return_value="ffmpeg"),
                mock.patch.object(
                    _io,
                    "get_compiled_h264_encoders",
                    return_value=("h264_nvenc", "libx264"),
                ),
                mock.patch.object(_io.subprocess, "run", side_effect=fake_run),
                mock.patch.object(_io.subprocess, "Popen", DummyProc),
            ):
                gen = _io.write_frames(
                    out_path,
                    (40, 50),
                    pix_fmt_out="yuv420p",
                    macro_block_size=macro_block_size,
                )
                gen.send(None)
                gen.send(b"\x00" * (40 * 50 * 3))
                gen.close()
    finally:
        _io.get_first_available_h264_encoder.cache_clear()

    expected_codec = "h264_nvenc" if expected_size == (48, 64) else "libx264"
    cmd = captured_popen[0]
    out_vcodec_idx = len(cmd) - 1 - cmd[::-1].index("-vcodec") + 1
    assert cmd[out_vcodec_idx] == expected_codec
