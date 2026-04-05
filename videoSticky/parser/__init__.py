"""Parser sub-package for subtitle file handling."""

from videoSticky.parser.srt_parser import (
    SubtitleBlock,
    SubtitleSegment,
    extract_timeline,
    parse_srt,
    segment_by_scene,
)

__all__ = [
    "SubtitleBlock",
    "SubtitleSegment",
    "extract_timeline",
    "parse_srt",
    "segment_by_scene",
]
