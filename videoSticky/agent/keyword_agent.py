"""Keyword extraction agent for videoSticky.

Analyzes parsed subtitle entries and produces an Edit Decision List (EDL)
by extracting meaningful keywords and mapping them to visual asset types.
"""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

from videoSticky.config import Config
from videoSticky.edl import EDL, EDLEntry
from videoSticky.parser.srt_parser import SubtitleEntry

# Common stop words to filter out
_STOP_WORDS: set[str] = {
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "shall", "can", "need", "dare", "ought",
    "used", "to", "of", "in", "for", "on", "with", "at", "by", "from",
    "as", "into", "through", "during", "before", "after", "above", "below",
    "between", "out", "off", "over", "under", "again", "further", "then",
    "once", "and", "but", "or", "nor", "not", "so", "very", "just", "about",
    "up", "down", "here", "there", "when", "where", "why", "how", "all",
    "each", "few", "more", "most", "other", "some", "such", "no", "only",
    "own", "same", "than", "too", "also", "it", "its", "this", "that",
    "these", "those", "i", "me", "my", "myself", "we", "our", "ours",
    "you", "your", "yours", "he", "him", "his", "she", "her", "hers",
    "they", "them", "their", "what", "which", "who", "whom",
}

# Visual type mapping: keyword patterns → visual_type
_VISUAL_TYPE_RULES: list[tuple[str, str]] = [
    (r"[😊😂🤣❤️😍🥺😢😡🔥⭐👍👎🎉💯✨🙏💕🎵🌸🌈💎🍕☕🚀🎯💡]", "emoji"),
    (r"\b(error|bug|crash|fail|warning|alert)\b", "icon"),
    (r"\b(landscape|mountain|ocean|city|forest|sunset|sunrise)\b", "illustration"),
]


class KeywordAgent:
    """Agent that extracts keywords from subtitles and builds an EDL.

    The agent processes subtitle entries, identifies meaningful keywords,
    determines appropriate visual types, and generates EDL entries with
    timing, layout, and animation information.
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self._ignore_set = set(config.keywords.ignore_list) | _STOP_WORDS

    def analyze(self, entries: list[SubtitleEntry]) -> EDL:
        """Analyze subtitle entries and produce an EDL.

        Args:
            entries: Parsed subtitle entries from SRTParser.

        Returns:
            An EDL containing visual overlay decisions.
        """
        edl = EDL()

        for entry in entries:
            keywords = self._extract_keywords(entry.text)
            keywords = keywords[: self.config.keywords.max_per_entry]

            for keyword in keywords:
                visual_type = self._determine_visual_type(keyword)
                duration = self._calculate_duration(entry.start, entry.end)

                edl_entry = EDLEntry(
                    timestamp=entry.start,
                    end_timestamp=entry.end,
                    keyword=keyword,
                    visual_type=visual_type,
                    assets=[],
                    layout=self._determine_layout(len(edl.entries)),
                    animation=self._determine_animation(visual_type),
                    duration_ms=duration,
                    custom_text=None,
                )
                edl.add_entry(edl_entry)

        return edl

    def _extract_keywords(self, text: str) -> list[str]:
        """Extract meaningful keywords from subtitle text.

        Tokenizes the text, removes stop words and short words,
        and returns candidate keywords.
        """
        # Normalize text: strip HTML-like tags, collapse whitespace
        cleaned = re.sub(r"<[^>]+>", "", text)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()

        # Tokenize on word boundaries
        tokens = re.findall(r"\b[\w']+\b", cleaned.lower())

        keywords: list[str] = []
        seen: set[str] = set()

        for token in tokens:
            if token in self._ignore_set:
                continue
            if len(token) < self.config.keywords.min_length:
                continue
            if token in seen:
                continue

            seen.add(token)
            keywords.append(token)

        return keywords

    def _determine_visual_type(self, keyword: str) -> str:
        """Determine the visual type for a keyword based on rules."""
        for pattern, visual_type in _VISUAL_TYPE_RULES:
            if re.search(pattern, keyword, re.IGNORECASE):
                return visual_type
        return "sticker"

    @staticmethod
    def _calculate_duration(start: timedelta, end: timedelta) -> int:
        """Calculate overlay duration in milliseconds from subtitle timing."""
        delta = end - start
        return max(int(delta.total_seconds() * 1000), 500)

    @staticmethod
    def _determine_layout(entry_index: int) -> str:
        """Assign a layout position based on entry index to avoid overlap."""
        positions = [
            "top-right",
            "top-left",
            "bottom-right",
            "bottom-left",
            "top-center",
            "bottom-center",
        ]
        return positions[entry_index % len(positions)]

    @staticmethod
    def _determine_animation(visual_type: str) -> str:
        """Choose an animation style based on visual type."""
        animations = {
            "emoji": "pop",
            "icon": "fade-in",
            "illustration": "slide-in",
            "sticker": "bounce",
        }
        return animations.get(visual_type, "fade-in")
