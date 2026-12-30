import subprocess

import pytest

import imageio_ffmpeg


@pytest.mark.parametrize("kwargs", [{"bits_per_pixel": -8}, {"bpp": -1}])
def test_negative_bit_depth_rejected_before_launch(monkeypatch, kwargs):
    def fail_launch(*args, **kwargs):
        pytest.fail("Invalid bit depth must not launch FFmpeg")

    monkeypatch.setattr(subprocess, "Popen", fail_launch)
    with pytest.raises(ValueError, match="bits_per_pixel must be positive"):
        next(imageio_ffmpeg.read_frames("unused.mp4", **kwargs))


@pytest.mark.parametrize("kwargs", [{}, {"bpp": 3}, {"bits_per_pixel": 24}])
def test_valid_bit_depth_reads_complete_frames(tmp_path, kwargs):
    path = tmp_path / "sample.mkv"
    # Generate a tiny silent video locally so no network fixture is needed.
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=red:size=16x16:rate=3",
            "-frames:v",
            "3",
            "-c:v",
            "ffv1",
            "-an",
            str(path),
        ],
        check=True,
    )
    reader = imageio_ffmpeg.read_frames(path, **kwargs)
    assert next(reader)["size"] == (16, 16)
    assert [len(frame) for frame in reader] == [16 * 16 * 3] * 3
