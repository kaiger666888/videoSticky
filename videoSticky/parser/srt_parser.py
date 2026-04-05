"""SRT/VTT subtitle parser for videoSticky.

Parses .srt and .vtt files into structured SubtitleSegment objects,
supports scene-based segmentation and timeline extraction.

Uses pysubs2 for robust parsing with a manual regex fallback.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Union

import pysubs2

_TIMESTAMP_RE = re.compile(
    r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*"
    r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})"
)


@dataclass
class SubtitleSegment:
    """A single parsed subtitle segment.

    Attributes:
        start_time: Start timestamp as timedelta.
        end_time: End timestamp as timedelta.
        text: The subtitle text content (may contain multiple lines).
        index: The sequential index in the subtitle file (1-based).
    """

    start_time: timedelta
    end_time: timedelta
    text: str
    index: int


@dataclass
class SubtitleBlock:
    """A scene block composed of merged adjacent subtitle segments.

    Attributes:
        start_time: Start timestamp of the block.
        end_time: End timestamp of the block.
        text: Merged text from all segments in the block.
        segments: List of constituent SubtitleSegment objects.
    """

    start_time: timedelta
    end_time: timedelta
    text: str
    segments: list[SubtitleSegment] = field(default_factory=list)


def _detect_format(path: Path) -> str:
    """Detect subtitle format from file extension."""
    suffix = path.suffix.lower()
    if suffix == ".vtt":
        return "vtt"
    return "srt"


def parse_srt(file_path: Union[str, Path]) -> list[SubtitleSegment]:
    """Parse an SRT or VTT subtitle file.

    Format is auto-detected from file extension (.srt or .vtt).
    Uses pysubs2 for parsing with a manual regex fallback.

    Args:
        file_path: Path to the .srt or .vtt file.

    Returns:
        List of SubtitleSegment objects sorted by start time.

    Raises:
        FileNotFoundError: If the file does not exist.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Subtitle file not found: {path}")

    try:
        return _parse_with_pysubs2(path)
    except Exception:
        return _parse_manual(path)


def _parse_with_pysubs2(path: Path) -> list[SubtitleSegment]:
    """Parse using the pysubs2 library."""
    fmt = _detect_format(path)
    subs = pysubs2.load(str(path), encoding="utf-8", format_=fmt)

    segments: list[SubtitleSegment] = []
    for idx, event in enumerate(subs, start=1):
        start = timedelta(milliseconds=event.start)
        end = timedelta(milliseconds=event.end)
        text = event.text.replace("\\N", "\n").replace("\\n", "\n")
        # pysubs2 may include the next VTT cue ID as trailing text
        if "\n\n" in text:
            text = text.split("\n\n")[0]
        if text.strip():
            segments.append(
                SubtitleSegment(
                    start_time=start,
                    end_time=end,
                    text=text,
                    index=idx,
                )
            )
    return segments


def _parse_manual(path: Path) -> list[SubtitleSegment]:
    """Fallback manual parser using regex."""
    content = path.read_text(encoding="utf-8")

    # Strip WEBVTT header if present
    if content.lstrip().startswith("WEBVTT"):
        content = re.sub(r"^WEBVTT[^\n]*\n", "", content)
        # Remove STYLE or NOTE blocks
        content = re.sub(
            r"^(STYLE|NOTE)\b[^\n]*\n(?:[^\n]+\n)*\n",
            "",
            content,
            flags=re.MULTILINE,
        )

    blocks = re.split(r"\n\s*\n", content.strip())
    segments: list[SubtitleSegment] = []

    for block in blocks:
        lines = block.strip().splitlines()
        if len(lines) < 2:
            continue

        # Find the timestamp line
        ts_line_idx = None
        for i, line in enumerate(lines):
            if _TIMESTAMP_RE.search(line):
                ts_line_idx = i
                break

        if ts_line_idx is None:
            continue

        ts_match = _TIMESTAMP_RE.search(lines[ts_line_idx])
        assert ts_match is not None

        start = _parse_timestamp_parts(
            ts_match.group(1), ts_match.group(2),
            ts_match.group(3), ts_match.group(4),
        )
        end = _parse_timestamp_parts(
            ts_match.group(5), ts_match.group(6),
            ts_match.group(7), ts_match.group(8),
        )

        # Text is everything after the timestamp line
        text_lines = lines[ts_line_idx + 1:]
        text = "\n".join(text_lines).strip()

        if text:
            segments.append(
                SubtitleSegment(
                    start_time=start,
                    end_time=end,
                    text=text,
                    index=0,  # assigned below after sorting
                )
            )

    segments.sort(key=lambda s: s.start_time)
    for i, seg in enumerate(segments, start=1):
        seg.index = i

    return segments


def _parse_timestamp_parts(h: str, m: str, s: str, ms: str) -> timedelta:
    """Convert timestamp components to timedelta."""
    return timedelta(
        hours=int(h), minutes=int(m), seconds=int(s), milliseconds=int(ms),
    )


def segment_by_scene(
    segments: list[SubtitleSegment],
    gap_threshold_ms: int = 1000,
) -> list[SubtitleBlock]:
    """Merge adjacent subtitle segments into scene blocks based on time gaps.

    Segments separated by less than or equal to ``gap_threshold_ms`` are
    merged into a single SubtitleBlock.  A gap *strictly greater* than the
    threshold starts a new block.

    Args:
        segments: List of SubtitleSegment objects (should be sorted by time).
        gap_threshold_ms: Maximum gap in milliseconds between segments to
            still be considered part of the same scene.  Default: 1000 ms.

    Returns:
        List of SubtitleBlock objects.
    """
    if not segments:
        return []

    blocks: list[SubtitleBlock] = []
    current_segments = [segments[0]]

    for i in range(1, len(segments)):
        prev = segments[i - 1]
        curr = segments[i]

        gap_ms = (curr.start_time - prev.end_time).total_seconds() * 1000

        if gap_ms > gap_threshold_ms:
            blocks.append(_make_block(current_segments))
            current_segments = [curr]
        else:
            current_segments.append(curr)

    if current_segments:
        blocks.append(_make_block(current_segments))

    return blocks


def _make_block(segments: list[SubtitleSegment]) -> SubtitleBlock:
    """Create a SubtitleBlock from a list of segments."""
    merged_text = " ".join(s.text.replace("\n", " ") for s in segments)
    return SubtitleBlock(
        start_time=segments[0].start_time,
        end_time=segments[-1].end_time,
        text=merged_text,
        segments=list(segments),
    )


def extract_timeline(blocks: list[SubtitleBlock]) -> list[dict]:
    """Convert subtitle blocks into a timeline of dicts.

    Args:
        blocks: List of SubtitleBlock objects.

    Returns:
        List of dicts with keys ``start``, ``end``, ``text``.
        Timestamps are formatted as ``HH:MM:SS.mmm``.
    """
    return [
        {
            "start": _format_timedelta(b.start_time),
            "end": _format_timedelta(b.end_time),
            "text": b.text,
        }
        for b in blocks
    ]


def _format_timedelta(td: timedelta) -> str:
    """Format a timedelta as HH:MM:SS.mmm."""
    total_seconds = int(td.total_seconds())
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    milliseconds = td.microseconds // 1000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"
