"""
Parser sub-package for subtitle file handling.

Provides parsers for various subtitle formats (SRT, ASS, etc.) that
extract timed text entries for downstream keyword analysis.
"""

from videoSticky.parser.srt_parser import SRTParser

__all__ = ["SRTParser"]
