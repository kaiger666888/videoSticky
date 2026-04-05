"""SRT subtitle parser for videoSticky.

Parses .srt files into a structured list of SubtitleEntry objects,
each containing start/end timestamps and the text content.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pysubs2


@dataclass
class SubtitleEntry:
    """A single parsed subtitle entry.

    Attributes:
        index: The sequential index in the SRT file (1-based).
        start: Start timestamp as timedelta.
        end: End timestamp as timedelta.
        text: The subtitle text content (may contain multiple lines).
    """

    index: int
    start: timedelta
    end: timedelta
    text: str


class SRTParser:
    """Parser for SubRip (.srt) subtitle files.

    Uses pysubs2 for robust parsing of various SRT dialects,
    with a fallback to a manual regex-based parser.
    """

    # Pattern: 00:01:23,456 --> 00:01:25,789
    _TIMESTAMP_RE = re.compile(
        r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*"
        r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})"
    )

    def parse(self, path: Path) -> list[SubtitleEntry]:
        """Parse an SRT file and return a list of SubtitleEntry objects.

        Args:
            path: Path to the .srt file.

        Returns:
            List of SubtitleEntry objects sorted by start time.

        Raises:
            FileNotFoundError: If the SRT file does not exist.
            ValueError: If the file cannot be parsed.
        """
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"SRT file not found: {path}")

        try:
            return self._parse_with_pysubs2(path)
        except Exception:
            return self._parse_manual(path)

    def _parse_with_pysubs2(self, path: Path) -> list[SubtitleEntry]:
        """Parse using the pysubs2 library."""
        subs = pysubs2.load(str(path), encoding="utf-8")
        entries: list[SubtitleEntry] = []
        for idx, event in enumerate(subs, start=1):
            start = timedelta(milliseconds=event.start)
            end = timedelta(milliseconds=event.end)
            text = event.text.replace("\\N", "\n").replace("\\n", "\n")
            if text.strip():
                entries.append(SubtitleEntry(
                    index=idx,
                    start=start,
                    end=end,
                    text=text,
                ))
        return entries

    def _parse_manual(self, path: Path) -> list[SubtitleEntry]:
        """Fallback manual parser using regex."""
        content = path.read_text(encoding="utf-8")
        blocks = re.split(r"\n\s*\n", content.strip())
        entries: list[SubtitleEntry] = []

        for block in blocks:
            lines = block.strip().splitlines()
            if len(lines) < 3:
                continue

            # First line: index
            try:
                index = int(lines[0].strip())
            except ValueError:
                continue

            # Second line: timestamps
            ts_match = self._TIMESTAMP_RE.search(lines[1])
            if not ts_match:
                continue

            start = self._parse_timestamp(
                ts_match.group(1), ts_match.group(2),
                ts_match.group(3), ts_match.group(4),
            )
            end = self._parse_timestamp(
                ts_match.group(5), ts_match.group(6),
                ts_match.group(7), ts_match.group(8),
            )

            text = "\n".join(lines[2:]).strip()
            if text:
                entries.append(SubtitleEntry(
                    index=index,
                    start=start,
                    end=end,
                    text=text,
                ))

        entries.sort(key=lambda e: e.start)
        return entries

    @staticmethod
    def _parse_timestamp(h: str, m: str, s: str, ms: str) -> timedelta:
        """Convert timestamp components to timedelta."""
        return timedelta(
            hours=int(h),
            minutes=int(m),
            seconds=int(s),
            milliseconds=int(ms),
        )
