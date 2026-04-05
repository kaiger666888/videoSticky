"""Tests for the SRT/VTT parser module."""

from datetime import timedelta
from pathlib import Path

import pytest

from videoSticky.parser.srt_parser import (
    SubtitleBlock,
    SubtitleSegment,
    extract_timeline,
    parse_srt,
    segment_by_scene,
)

# ---------------------------------------------------------------------------
# Sample content
# ---------------------------------------------------------------------------

SAMPLE_SRT = """\
1
00:00:01,000 --> 00:00:04,000
Hello, world!

2
00:00:05,000 --> 00:00:08,500
This is a test subtitle
with two lines.

3
00:00:10,000 --> 00:00:12,000
The quick brown fox jumps over the lazy dog.

4
00:00:13,000 --> 00:00:15,500
Goodbye!
"""

SAMPLE_VTT = """\
WEBVTT

00:00:01.000 --> 00:00:04.000
Hello from VTT!

00:00:05.000 --> 00:00:08.000
Second VTT line.
"""


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_srt(tmp_path: Path) -> Path:
    srt_path = tmp_path / "test.srt"
    srt_path.write_text(SAMPLE_SRT, encoding="utf-8")
    return srt_path


@pytest.fixture
def sample_vtt(tmp_path: Path) -> Path:
    vtt_path = tmp_path / "test.vtt"
    vtt_path.write_text(SAMPLE_VTT, encoding="utf-8")
    return vtt_path


# ---------------------------------------------------------------------------
# parse_srt – SRT
# ---------------------------------------------------------------------------


class TestParseSRT:
    def test_returns_segments(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        assert len(segments) == 4
        assert all(isinstance(s, SubtitleSegment) for s in segments)

    def test_timestamps(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        assert segments[0].start_time == timedelta(seconds=1)
        assert segments[0].end_time == timedelta(seconds=4)

    def test_text_content(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        assert segments[0].text == "Hello, world!"
        assert "two lines" in segments[1].text

    def test_sorted_by_time(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        for i in range(len(segments) - 1):
            assert segments[i].start_time <= segments[i + 1].start_time

    def test_sequential_indices(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        assert [s.index for s in segments] == [1, 2, 3, 4]

    def test_multiline_subtitle(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        assert "This is a test subtitle" in segments[1].text
        assert "with two lines." in segments[1].text

    def test_file_not_found(self) -> None:
        with pytest.raises(FileNotFoundError):
            parse_srt("/nonexistent/file.srt")

    def test_empty_file(self, tmp_path: Path) -> None:
        srt_path = tmp_path / "empty.srt"
        srt_path.write_text("", encoding="utf-8")
        assert parse_srt(srt_path) == []

    def test_accepts_string_path(self, sample_srt: Path) -> None:
        segments = parse_srt(str(sample_srt))
        assert len(segments) == 4


# ---------------------------------------------------------------------------
# parse_srt – VTT
# ---------------------------------------------------------------------------


class TestParseVTT:
    def test_returns_segments(self, sample_vtt: Path) -> None:
        segments = parse_srt(sample_vtt)
        assert len(segments) == 2
        assert all(isinstance(s, SubtitleSegment) for s in segments)

    def test_text_content(self, sample_vtt: Path) -> None:
        segments = parse_srt(sample_vtt)
        assert segments[0].text == "Hello from VTT!"
        assert segments[1].text == "Second VTT line."

    def test_timestamps(self, sample_vtt: Path) -> None:
        segments = parse_srt(sample_vtt)
        assert segments[0].start_time == timedelta(seconds=1)
        assert segments[0].end_time == timedelta(seconds=4)
        assert segments[1].start_time == timedelta(seconds=5)
        assert segments[1].end_time == timedelta(seconds=8)

    def test_cue_ids(self, tmp_path: Path) -> None:
        content = """\
WEBVTT

intro-001
00:00:01.000 --> 00:00:03.000
First cue.

intro-002
00:00:04.000 --> 00:00:06.500
Second cue.
"""
        vtt_path = tmp_path / "cued.vtt"
        vtt_path.write_text(content, encoding="utf-8")
        segments = parse_srt(vtt_path)
        assert len(segments) == 2
        assert segments[0].text == "First cue."

    def test_note_blocks_ignored(self, tmp_path: Path) -> None:
        content = """\
WEBVTT

NOTE This is a comment

00:00:01.000 --> 00:00:03.000
Actual subtitle.
"""
        vtt_path = tmp_path / "noted.vtt"
        vtt_path.write_text(content, encoding="utf-8")
        segments = parse_srt(vtt_path)
        assert len(segments) == 1
        assert segments[0].text == "Actual subtitle."


# ---------------------------------------------------------------------------
# segment_by_scene
# ---------------------------------------------------------------------------


class TestSegmentByScene:
    def test_default_threshold(self, sample_srt: Path) -> None:
        """Gaps: 1s, 1.5s, 1s → blocks split only at the 1.5s gap."""
        segments = parse_srt(sample_srt)
        blocks = segment_by_scene(segments, gap_threshold_ms=1000)
        assert len(blocks) == 2
        assert len(blocks[0].segments) == 2  # seg1 + seg2
        assert len(blocks[1].segments) == 2  # seg3 + seg4

    def test_single_segment(self, tmp_path: Path) -> None:
        srt_path = tmp_path / "single.srt"
        srt_path.write_text(
            "1\n00:00:01,000 --> 00:00:03,000\nSingle.\n",
            encoding="utf-8",
        )
        segments = parse_srt(srt_path)
        blocks = segment_by_scene(segments)
        assert len(blocks) == 1
        assert blocks[0].text == "Single."
        assert len(blocks[0].segments) == 1

    def test_empty_input(self) -> None:
        assert segment_by_scene([]) == []

    def test_zero_threshold_splits_all(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        blocks = segment_by_scene(segments, gap_threshold_ms=0)
        assert len(blocks) == 4

    def test_large_threshold_merges_all(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        blocks = segment_by_scene(segments, gap_threshold_ms=60000)
        assert len(blocks) == 1
        assert len(blocks[0].segments) == 4

    def test_merged_text(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        blocks = segment_by_scene(segments, gap_threshold_ms=60000)
        merged = blocks[0].text
        assert "Hello, world!" in merged
        assert "Goodbye!" in merged

    def test_block_timestamps(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        blocks = segment_by_scene(segments, gap_threshold_ms=60000)
        assert blocks[0].start_time == segments[0].start_time
        assert blocks[0].end_time == segments[-1].end_time

    def test_contiguous_subtitles(self, tmp_path: Path) -> None:
        content = """\
1
00:00:01,000 --> 00:00:03,000
First.

2
00:00:03,000 --> 00:00:05,000
Second.

3
00:00:05,000 --> 00:00:07,000
Third.
"""
        srt_path = tmp_path / "contiguous.srt"
        srt_path.write_text(content, encoding="utf-8")
        segments = parse_srt(srt_path)
        blocks = segment_by_scene(segments, gap_threshold_ms=500)
        assert len(blocks) == 1
        assert "First." in blocks[0].text
        assert "Third." in blocks[0].text


# ---------------------------------------------------------------------------
# extract_timeline
# ---------------------------------------------------------------------------


class TestExtractTimeline:
    def test_format(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        blocks = segment_by_scene(segments, gap_threshold_ms=60000)
        timeline = extract_timeline(blocks)
        assert len(timeline) == 1
        entry = timeline[0]
        assert set(entry) == {"start", "end", "text"}

    def test_timestamp_format(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        blocks = segment_by_scene(segments, gap_threshold_ms=60000)
        timeline = extract_timeline(blocks)
        assert timeline[0]["start"] == "00:00:01.000"
        assert timeline[0]["end"] == "00:00:15.500"

    def test_empty_blocks(self) -> None:
        assert extract_timeline([]) == []

    def test_multiple_blocks(self, sample_srt: Path) -> None:
        segments = parse_srt(sample_srt)
        blocks = segment_by_scene(segments, gap_threshold_ms=0)
        timeline = extract_timeline(blocks)
        assert len(timeline) == 4
        assert timeline[0]["start"] == "00:00:01.000"
        assert timeline[0]["text"] == "Hello, world!"

    def test_hour_formatting(self, tmp_path: Path) -> None:
        content = """\
1
01:23:45,678 --> 01:23:50,000
Long video subtitle.
"""
        srt_path = tmp_path / "hours.srt"
        srt_path.write_text(content, encoding="utf-8")
        segments = parse_srt(srt_path)
        blocks = segment_by_scene(segments)
        timeline = extract_timeline(blocks)
        assert timeline[0]["start"] == "01:23:45.678"
        assert timeline[0]["end"] == "01:23:50.000"
