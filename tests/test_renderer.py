"""Tests for the video renderer."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import pytest

from videoSticky.config import Config
from videoSticky.edl import EDL, EDLEntry
from videoSticky.renderer.video_renderer import VideoRenderer


def _generate_test_video(
    path: Path, duration: float = 5.0, width: int = 640, height: int = 360,
) -> Path:
    """Generate a solid-color test video using FFmpeg."""
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", f"color=c=blue:s={width}x{height}:d={duration}:r=25",
        "-f", "lavfi",
        "-i", f"sine=frequency=440:duration={duration}",
        "-c:v", "libx264",
        "-c:a", "aac",
        "-shortest",
        str(path),
    ]
    result = subprocess.run(cmd, capture_output=True, timeout=30)
    if result.returncode != 0:
        pytest.skip(f"Cannot generate test video: {result.stderr.decode()[:200]}")
    return path


class TestVideoRenderer:
    """Tests for VideoRenderer."""

    def test_text_box_overlay(self, tmp_path: Path) -> None:
        """Test rendering a text_box overlay onto a test video."""
        video_path = _generate_test_video(tmp_path / "test.mp4")
        output_path = tmp_path / "output_text.mp4"

        config = Config()
        renderer = VideoRenderer(config=config)

        edl = EDL(
            entries=[
                EDLEntry(
                    timestamp=__import__("datetime").timedelta(seconds=1.0),
                    end_timestamp=__import__("datetime").timedelta(seconds=3.0),
                    keyword="API",
                    visual_type="text_box",
                    layout="top-right",
                    animation="fade-in",
                    duration_ms=2000,
                    custom_text="REST API",
                ),
            ]
        )

        try:
            result = renderer.render(video_path, edl, output_path)
            assert result.exists(), "Output video should exist"
            assert result.stat().st_size > 0, "Output video should not be empty"
        finally:
            renderer.cleanup()

    def test_emoji_overlay(self, tmp_path: Path) -> None:
        """Test rendering an emoji overlay onto a test video."""
        video_path = _generate_test_video(tmp_path / "test.mp4")
        output_path = tmp_path / "output_emoji.mp4"

        config = Config()
        renderer = VideoRenderer(config=config)

        edl = EDL(
            entries=[
                EDLEntry(
                    timestamp=__import__("datetime").timedelta(seconds=1.0),
                    end_timestamp=__import__("datetime").timedelta(seconds=2.5),
                    keyword="fire",
                    visual_type="emoji",
                    assets=["🔥"],
                    layout="bottom-right",
                    animation="pop-in",
                    duration_ms=1500,
                ),
            ]
        )

        try:
            result = renderer.render(video_path, edl, output_path)
            assert result.exists(), "Output video should exist"
            assert result.stat().st_size > 0, "Output video should not be empty"
        finally:
            renderer.cleanup()

    def test_multiple_overlays(self, tmp_path: Path) -> None:
        """Test rendering multiple overlays with different types."""
        from datetime import timedelta

        video_path = _generate_test_video(tmp_path / "test.mp4", duration=10.0)
        output_path = tmp_path / "output_multi.mp4"

        config = Config()
        renderer = VideoRenderer(config=config)

        edl = EDL(
            entries=[
                EDLEntry(
                    timestamp=timedelta(seconds=1.0),
                    end_timestamp=timedelta(seconds=2.0),
                    keyword="machine learning",
                    visual_type="text_box",
                    layout="top-left",
                    animation="fade-in",
                    duration_ms=1000,
                    custom_text="Machine Learning",
                ),
                EDLEntry(
                    timestamp=timedelta(seconds=3.0),
                    end_timestamp=timedelta(seconds=4.5),
                    keyword="amazing",
                    visual_type="emoji",
                    assets=["✨"],
                    layout="bottom-right",
                    animation="pop-in",
                    duration_ms=1500,
                ),
                EDLEntry(
                    timestamp=timedelta(seconds=6.0),
                    end_timestamp=timedelta(seconds=7.0),
                    keyword="data",
                    visual_type="text_box",
                    layout="top-right",
                    animation="slide-up",
                    duration_ms=1000,
                    custom_text="10x Growth",
                ),
            ]
        )

        try:
            result = renderer.render(video_path, edl, output_path)
            assert result.exists(), "Output video should exist"
            assert result.stat().st_size > 0, "Output video should not be empty"
        finally:
            renderer.cleanup()

    def test_empty_edl_copies_video(self, tmp_path: Path) -> None:
        """Test that empty EDL copies the source video."""
        video_path = _generate_test_video(tmp_path / "test.mp4")
        output_path = tmp_path / "output_copy.mp4"

        config = Config()
        renderer = VideoRenderer(config=config)

        edl = EDL(entries=[])

        try:
            result = renderer.render(video_path, edl, output_path)
            assert result.exists()
            assert result.stat().st_size > 0
        finally:
            renderer.cleanup()

    def test_combo_overlay(self, tmp_path: Path) -> None:
        """Test combo (text + emoji) overlay."""
        from datetime import timedelta

        video_path = _generate_test_video(tmp_path / "test.mp4")
        output_path = tmp_path / "output_combo.mp4"

        config = Config()
        renderer = VideoRenderer(config=config)

        edl = EDL(
            entries=[
                EDLEntry(
                    timestamp=timedelta(seconds=1.0),
                    end_timestamp=timedelta(seconds=3.0),
                    keyword="celebrate",
                    visual_type="combo",
                    assets=["🎉"],
                    layout="center",
                    animation="fade-in",
                    duration_ms=2000,
                    custom_text="Success!",
                ),
            ]
        )

        try:
            result = renderer.render(video_path, edl, output_path)
            assert result.exists()
            assert result.stat().st_size > 0
        finally:
            renderer.cleanup()

    def test_probe_video(self, tmp_path: Path) -> None:
        """Test video metadata probing."""
        video_path = _generate_test_video(tmp_path / "test.mp4")
        info = VideoRenderer._probe_video(video_path)
        assert info["width"] == 640
        assert info["height"] == 360
        assert "duration" in info

    def test_output_playable(self, tmp_path: Path) -> None:
        """Verify output video is playable (ffprobe validates it)."""
        from datetime import timedelta

        video_path = _generate_test_video(tmp_path / "test.mp4")
        output_path = tmp_path / "output_playable.mp4"

        config = Config()
        renderer = VideoRenderer(config=config)

        edl = EDL(
            entries=[
                EDLEntry(
                    timestamp=timedelta(seconds=0.5),
                    end_timestamp=timedelta(seconds=2.0),
                    keyword="test",
                    visual_type="text_box",
                    layout="top-right",
                    animation="none",
                    duration_ms=1500,
                    custom_text="Hello",
                ),
            ]
        )

        try:
            result = renderer.render(video_path, edl, output_path)
            # Verify with ffprobe
            probe = VideoRenderer._probe_video(result)
            assert probe["width"] == 640
            assert probe["height"] == 360
            assert float(probe["duration"]) > 0
        finally:
            renderer.cleanup()
