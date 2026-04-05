"""End-to-end integration tests for videoSticky."""

from __future__ import annotations

import json
import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path

import pytest
from click.testing import CliRunner

from videoSticky.config import Config
from videoSticky.edl import EDL, EDLEntry
from videoSticky.parser.srt_parser import parse_srt
from videoSticky.agent.keyword_agent import KeywordAgent
from videoSticky.assets.manager import AssetManager
from videoSticky.renderer.video_renderer import VideoRenderer
from videoSticky.cli import main as cli_main


def _generate_test_video(
    path: Path, duration: float = 10.0, width: int = 640, height: int = 360,
) -> Path:
    """Generate a solid-color test video using FFmpeg."""
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", f"color=c=green:s={width}x{height}:d={duration}:r=25",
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


SAMPLE_SRT = """\
1
00:00:00,500 --> 00:00:02,500
Welcome to our amazing tutorial on machine learning!

2
00:00:03,000 --> 00:00:05,000
Today we'll explore neural networks and deep learning.

3
00:00:06,000 --> 00:00:08,000
The algorithm achieves 99.5% accuracy on the test dataset.

4
00:00:08,500 --> 00:00:10,000
That's absolutely incredible! 🚀
"""


class TestIntegration:
    """End-to-end integration tests."""

    def test_full_pipeline_no_llm(self, tmp_path: Path) -> None:
        """Test the complete pipeline in --no-llm mode."""
        # Setup
        video_path = _generate_test_video(tmp_path / "test.mp4")
        srt_path = tmp_path / "test.srt"
        srt_path.write_text(SAMPLE_SRT, encoding="utf-8")
        output_path = tmp_path / "output_stickied.mp4"
        edl_path = tmp_path / "edl.json"

        # Step 1: Parse SRT
        entries = parse_srt(srt_path)
        assert len(entries) >= 4

        # Step 2: Analyze (rule-based, no LLM)
        config = Config()
        agent = KeywordAgent(config=config)
        edl = agent.analyze(entries)
        assert len(edl.entries) > 0

        # Step 3: Save EDL
        edl_dict = edl.to_dict()
        edl_path.write_text(
            json.dumps(edl_dict, indent=2, default=str), encoding="utf-8",
        )
        assert edl_path.exists()

        # Step 4: Resolve assets
        asset_mgr = AssetManager(config=config)
        asset_mgr.resolve_edl(edl)

        # Step 5: Render
        renderer = VideoRenderer(config=config)
        try:
            result = renderer.render(video_path, edl, output_path)
            assert result.exists(), "Output video should exist"
            assert result.stat().st_size > 1000, "Output should be a valid video file"
        finally:
            renderer.cleanup()

    def test_edl_json_roundtrip(self, tmp_path: Path) -> None:
        """Test EDL serialization and deserialization."""
        edl = EDL(
            video_path="/tmp/test.mp4",
            srt_path="/tmp/test.srt",
            entries=[
                EDLEntry(
                    timestamp=timedelta(seconds=1.0),
                    end_timestamp=timedelta(seconds=3.0),
                    keyword="machine learning",
                    visual_type="text_box",
                    layout="top-right",
                    animation="fade-in",
                    duration_ms=2000,
                    custom_text="ML",
                ),
                EDLEntry(
                    timestamp=timedelta(seconds=4.0),
                    end_timestamp=timedelta(seconds=5.0),
                    keyword="fire",
                    visual_type="emoji",
                    assets=["🔥"],
                    layout="bottom-right",
                    animation="pop-in",
                    duration_ms=1000,
                ),
            ],
        )

        # Serialize
        data = edl.to_dict()
        json_str = json.dumps(data, indent=2, default=str)

        # Deserialize
        loaded = EDL.from_dict(json.loads(json_str))
        assert len(loaded.entries) == 2
        assert loaded.entries[0].keyword == "machine learning"
        assert loaded.entries[1].visual_type == "emoji"
        assert loaded.entries[1].assets == ["🔥"]

    def test_cli_run_no_llm(self, tmp_path: Path) -> None:
        """Test CLI run command with --no-llm and --dry-run."""
        video_path = _generate_test_video(tmp_path / "test.mp4")
        srt_path = tmp_path / "test.srt"
        srt_path.write_text(SAMPLE_SRT, encoding="utf-8")
        edl_path = tmp_path / "edl.json"
        output_path = tmp_path / "output.mp4"

        runner = CliRunner()
        result = runner.invoke(
            cli_main,
            [
                "run", str(video_path),
                "--srt", str(srt_path),
                "--output", str(output_path),
                "--no-llm",
                "--dry-run",
                "--edl-output", str(edl_path),
            ],
        )
        assert result.exit_code == 0, f"CLI failed: {result.output}"
        assert edl_path.exists(), "EDL JSON should be saved in dry-run"

        # Verify EDL content
        edl_data = json.loads(edl_path.read_text(encoding="utf-8"))
        assert "entries" in edl_data
        assert len(edl_data["entries"]) > 0

    def test_cli_init(self, tmp_path: Path) -> None:
        """Test CLI init command."""
        runner = CliRunner()
        result = runner.invoke(
            cli_main,
            ["init", str(tmp_path / "project")],
        )
        assert result.exit_code == 0
        assert (tmp_path / "project" / ".videoSticky.yaml").exists()
        assert (tmp_path / "project" / "assets" / "emoji").is_dir()

    def test_output_video_playable(self, tmp_path: Path) -> None:
        """Verify rendered output is a valid playable video."""
        video_path = _generate_test_video(tmp_path / "test.mp4", duration=10.0)
        srt_path = tmp_path / "test.srt"
        srt_path.write_text(SAMPLE_SRT, encoding="utf-8")
        output_path = tmp_path / "output.mp4"

        config = Config()
        entries = parse_srt(srt_path)
        agent = KeywordAgent(config=config)
        edl = agent.analyze(entries)

        asset_mgr = AssetManager(config=config)
        asset_mgr.resolve_edl(edl)

        renderer = VideoRenderer(config=config)
        try:
            result = renderer.render(video_path, edl, output_path)
            # ffprobe validation
            info = VideoRenderer._probe_video(result)
            assert info["width"] == 640
            assert info["height"] == 360
            assert float(info["duration"]) > 0
        finally:
            renderer.cleanup()
