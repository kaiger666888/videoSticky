"""Tests for the SRT parser module."""

import tempfile
from datetime import timedelta
from pathlib import Path

import pytest

from videoSticky.parser.srt_parser import SRTParser, SubtitleEntry


@pytest.fixture
def sample_srt(tmp_path: Path) -> Path:
    """Create a sample SRT file for testing."""
    content = """\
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
    srt_path = tmp_path / "test.srt"
    srt_path.write_text(content, encoding="utf-8")
    return srt_path


@pytest.fixture
def parser() -> SRTParser:
    """Provide an SRTParser instance."""
    return SRTParser()


class TestSRTParser:
    """Tests for SRTParser.parse()."""

    def test_parse_returns_entries(self, parser: SRTParser, sample_srt: Path) -> None:
        """Parsing a valid SRT file returns subtitle entries."""
        entries = parser.parse(sample_srt)
        assert len(entries) == 4
        assert all(isinstance(e, SubtitleEntry) for e in entries)

    def test_entry_timestamps(self, parser: SRTParser, sample_srt: Path) -> None:
        """Entries have correct start and end timestamps."""
        entries = parser.parse(sample_srt)
        first = entries[0]
        assert first.start == timedelta(hours=0, minutes=0, seconds=1, milliseconds=0)
        assert first.end == timedelta(hours=0, minutes=0, seconds=4, milliseconds=0)

    def test_entry_text_content(self, parser: SRTParser, sample_srt: Path) -> None:
        """Entry text matches the original subtitle content."""
        entries = parser.parse(sample_srt)
        assert entries[0].text == "Hello, world!"
        assert "two lines" in entries[1].text

    def test_entries_sorted_by_time(self, parser: SRTParser, sample_srt: Path) -> None:
        """Entries are returned in chronological order."""
        entries = parser.parse(sample_srt)
        for i in range(len(entries) - 1):
            assert entries[i].start <= entries[i + 1].start

    def test_file_not_found(self, parser: SRTParser) -> None:
        """Parsing a non-existent file raises FileNotFoundError."""
        with pytest.raises(FileNotFoundError):
            parser.parse(Path("/nonexistent/file.srt"))

    def test_multiline_subtitle(self, parser: SRTParser, sample_srt: Path) -> None:
        """Multi-line subtitles preserve all lines."""
        entries = parser.parse(sample_srt)
        assert "This is a test subtitle" in entries[1].text
        assert "with two lines." in entries[1].text

    def test_sequential_indices(self, parser: SRTParser, sample_srt: Path) -> None:
        """Entries have sequential indices matching the SRT file."""
        entries = parser.parse(sample_srt)
        indices = [e.index for e in entries]
        assert indices == [1, 2, 3, 4]

    def test_manual_fallback(self, parser: SRTParser, tmp_path: Path) -> None:
        """Manual regex parser handles basic SRT content."""
        content = """\
1
00:00:01,000 --> 00:00:03,000
Fallback test.
"""
        srt_path = tmp_path / "manual.srt"
        srt_path.write_text(content, encoding="utf-8")
        entries = parser._parse_manual(srt_path)
        assert len(entries) == 1
        assert entries[0].text == "Fallback test."

    def test_empty_file(self, parser: SRTParser, tmp_path: Path) -> None:
        """Parsing an empty SRT file returns no entries."""
        srt_path = tmp_path / "empty.srt"
        srt_path.write_text("", encoding="utf-8")
        entries = parser.parse(srt_path)
        assert entries == []
