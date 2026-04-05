"""Keyword extraction agent for videoSticky.

Analyzes parsed subtitle timelines and produces an Edit Decision List (EDL)
by extracting meaningful keywords and mapping them to visual asset types.

Supports two modes:
  - LLM mode: generates prompt/expect JSON files for external OpenClaw sub-agent.
  - Rule-based fallback: uses TF-IDF, regex, and heuristic scoring when no LLM.
"""

from __future__ import annotations

import json
import math
import re
import uuid
from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import Any

from videoSticky.config import Config
from videoSticky.edl import EDL, EDLEntry
from videoSticky.parser.srt_parser import SubtitleSegment

# ---------------------------------------------------------------------------
# Stop words (English + common Chinese particles)
# ---------------------------------------------------------------------------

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
    # common filler
    "like", "know", "think", "really", "thing", "things", "going",
    "want", "get", "got", "make", "way", "say", "said", "let", "go",
    "come", "see", "look", "take", "give", "tell", "put", "keep",
    "because", "if", "then", "else", "while", "still", "even",
    "right", "okay", "yeah", "yes", "well", "much", "lot",
}

# ---------------------------------------------------------------------------
# Visual type constants
# ---------------------------------------------------------------------------

VISUAL_TEXT_BOX = "text_box"
VISUAL_EMOJI = "emoji"
VISUAL_ILLUSTRATION = "illustration"
VISUAL_STICKER = "sticker"
VISUAL_MEME = "meme"
VISUAL_COMBO = "combo"

VALID_VISUAL_TYPES = frozenset({
    VISUAL_TEXT_BOX, VISUAL_EMOJI, VISUAL_ILLUSTRATION,
    VISUAL_STICKER, VISUAL_MEME, VISUAL_COMBO,
})

# Priority tiers (lower number = higher priority)
PRIORITY_TECHNICAL = 1  # 专业概念
PRIORITY_DATA = 2       # 数据/数字
PRIORITY_EMOTIONAL = 3  # 情感高潮
PRIORITY_HUMOR = 4      # 幽默点

# ---------------------------------------------------------------------------
# Pattern-based keyword classification rules
# ---------------------------------------------------------------------------

_TECHNICAL_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(API|SDK|CPU|GPU|RAM|SSD|HTTP|REST|JSON|XML|SQL|ORM|CRUD)\b", re.I),
    re.compile(r"\b(algorithm|framework|architecture|protocol|compiler|runtime|middleware)\b", re.I),
    re.compile(r"\b(machine learning|deep learning|neural network|gradient descent)\b", re.I),
    re.compile(r"\b([A-Z]{2,}[A-Z0-9]+)\b"),  # acronyms like RESTful, OOP
    re.compile(r"\b\w+(?:tion|ment|ism|ity|ics|ology|graphy)\b", re.I),  # academic suffixes
    re.compile(r"\b(microservice|container|kubernetes|docker|serverless|devops)\b", re.I),
    re.compile(r"\b(recursion|polymorphism|abstraction|encapsulation|inheritance)\b", re.I),
]

_DATA_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b\d+[\.,]?\d*\s*%?\b"),        # numbers with optional decimal/percent
    re.compile(r"\b\$[\d,]+(?:\.\d{2})?\b"),       # dollar amounts
    re.compile(r"\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b"),  # comma-separated numbers
    re.compile(r"\b(?:million|billion|trillion)\b", re.I),
    re.compile(r"\b\d+x\b"),                        # multipliers like "10x"
    re.compile(r"\b(?:percent|percentage|ratio|rate)\b", re.I),
]

_EMOTIONAL_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"[😊😂🤣❤️😍🥺😢😡🔥⭐👍👎🎉💯✨🙏💕🎵🌸🌈💎🍕☕🚀🎯💡😱🤯💪]"),
    re.compile(r"\b(amazing|incredible|unbelievable|shocking|terrible|awesome|horrible)\b", re.I),
    re.compile(r"\b(love|hate|fear|hope|dream|believe|destroy|create|breakthrough)\b", re.I),
    re.compile(r"\b(absolutely|definitely|completely|totally|extremely)\b", re.I),
    re.compile(r"!{2,}"),  # multiple exclamation marks
]

_HUMOR_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(funny|joke|hilarious|lol|rofl|lmao|wtf|omg|bruh|yeet)\b", re.I),
    re.compile(r"\b(internet|viral|meme|trend|vibe|flex|noob|pro|git)\b", re.I),
    re.compile(r"\b(猫|狗|鱼|梗|吐槽)\b"),  # Chinese humor cues
]

_MEME_KEYWORDS: set[str] = {
    "lol", "rofl", "lmao", "wtf", "omg", "bruh", "yeet", "dank",
    "viral", "meme", "trend", "flex", "noob", "git", "gud", "rekt",
    "nerf", "buff", "pwned", "fail", "win", "epic", "cope", "seethe",
}

# Layout positions cycled to avoid overlap
_LAYOUT_POSITIONS = [
    "top-right", "top-left", "bottom-right",
    "bottom-left", "top-center", "bottom-center",
]

# Animation styles per visual type
_ANIMATION_MAP: dict[str, str] = {
    VISUAL_TEXT_BOX: "fade-in",
    VISUAL_EMOJI: "pop",
    VISUAL_ILLUSTRATION: "slide-in",
    VISUAL_STICKER: "bounce",
    VISUAL_MEME: "zoom",
    VISUAL_COMBO: "cascade",
}

# Density control: max visual enhancements per time window
_DENSITY_WINDOW_SEC = 30
_MAX_PER_WINDOW = 3
_MIN_PER_WINDOW = 1


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_ts(value: str | timedelta) -> timedelta:
    """Parse a timestamp string (HH:MM:SS.mmm) or pass through timedelta."""
    if isinstance(value, timedelta):
        return value
    parts = value.strip().split(":")
    h, m = int(parts[0]), int(parts[1])
    sec_parts = parts[2].split(".")
    s = int(sec_parts[0])
    ms = int(sec_parts[1].ljust(3, "0")[:3]) if len(sec_parts) > 1 else 0
    return timedelta(hours=h, minutes=m, seconds=s, milliseconds=ms)


def _tokenize(text: str) -> list[str]:
    """Tokenize text into lowercase words."""
    cleaned = re.sub(r"<[^>]+>", "", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return re.findall(r"\b[\w']+\b", cleaned.lower())


def _classify_keyword(keyword: str, context: str = "") -> tuple[str, int]:
    """Return (visual_type, priority) for a keyword based on pattern rules.

    Uses pattern matching to determine the most appropriate visual type
    and assigns a priority tier.
    """
    for pat in _TECHNICAL_PATTERNS:
        if pat.search(keyword):
            return VISUAL_TEXT_BOX, PRIORITY_TECHNICAL

    for pat in _DATA_PATTERNS:
        if pat.search(keyword):
            return VISUAL_TEXT_BOX, PRIORITY_DATA

    for pat in _EMOTIONAL_PATTERNS:
        if pat.search(keyword):
            return VISUAL_EMOJI, PRIORITY_EMOTIONAL

    if keyword.lower() in _MEME_KEYWORDS:
        return VISUAL_MEME, PRIORITY_HUMOR

    for pat in _HUMOR_PATTERNS:
        if pat.search(keyword):
            return VISUAL_STICKER, PRIORITY_HUMOR

    return VISUAL_STICKER, PRIORITY_EMOTIONAL


# ---------------------------------------------------------------------------
# TF-IDF based keyword scoring
# ---------------------------------------------------------------------------

def _compute_tfidf(documents: list[list[str]]) -> dict[str, float]:
    """Compute TF-IDF scores across a list of tokenized documents.

    Returns a dict mapping term → TF-IDF score.
    """
    n_docs = len(documents)
    if n_docs == 0:
        return {}

    # Document frequency
    df: Counter[str] = Counter()
    for doc in documents:
        unique_terms = set(doc)
        for term in unique_terms:
            df[term] += 1

    # Average TF-IDF across all documents
    scores: dict[str, float] = {}
    for doc in documents:
        tf: Counter[str] = Counter(doc)
        doc_len = len(doc)
        if doc_len == 0:
            continue
        for term, count in tf.items():
            term_tf = count / doc_len
            term_idf = math.log((n_docs + 1) / (df[term] + 1)) + 1
            score = term_tf * term_idf
            if term not in scores or scores[term] < score:
                scores[term] = score

    return scores


def _extract_significant_words(
    texts: list[str],
    stop_words: set[str],
    min_length: int = 2,
) -> dict[str, float]:
    """Extract significant words from a list of texts using TF-IDF.

    Returns a dict mapping word → significance score.
    """
    documents = []
    for text in texts:
        tokens = [
            t for t in _tokenize(text)
            if t not in stop_words and len(t) >= min_length
        ]
        documents.append(tokens)

    return _compute_tfidf(documents)


# ---------------------------------------------------------------------------
# KeywordAgent
# ---------------------------------------------------------------------------

class KeywordAgent:
    """Agent that extracts keywords from subtitle timelines and builds EDL entries.

    Supports two operation modes:

    1. **LLM prompt mode**: ``analyze_timeline`` generates JSON prompt/expect
       files in ``/tmp/`` for an external OpenClaw sub-agent to process with
       an actual LLM.  The prompt file contains the timeline data and
       instructions; the expect file describes the desired output schema.

    2. **Rule-based fallback**: When no external LLM response is available,
       the agent uses TF-IDF scoring, regex pattern matching, and heuristic
       rules to identify keywords and generate EDL entries.  This ensures the
       tool can operate independently.
    """

    def __init__(
        self,
        model: str = "default",
        config: Config | None = None,
    ) -> None:
        self.model = model
        self.config = config or Config()
        self._ignore_set = (
            set(self.config.keywords.ignore_list) | _STOP_WORDS
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def analyze_timeline(
        self,
        timeline: list[dict],
        video_context: dict | None = None,
    ) -> list[EDLEntry]:
        """Analyze a timeline and produce EDL entries.

        Generates a prompt file and an expect file for external LLM
        processing, then falls back to rule-based analysis to produce
        results immediately.

        Args:
            timeline: List of dicts with keys ``start``, ``end``, ``text``.
                Timestamps formatted as ``HH:MM:SS.mmm``.
            video_context: Optional metadata about the video (title,
                description, language, etc.).

        Returns:
            List of EDLEntry objects representing visual overlay decisions.
        """
        video_context = video_context or {}

        # Step 1: Generate prompt/expect files for external LLM
        self._generate_prompt_files(timeline, video_context)

        # Step 2: Rule-based fallback analysis
        return self._rule_based_analysis(timeline)

    def analyze(self, entries: list[SubtitleSegment]) -> EDL:
        """Analyze subtitle segments and produce a full EDL (legacy API).

        Maintains backward compatibility with the original interface.

        Args:
            entries: Parsed subtitle segments from SRTParser.

        Returns:
            An EDL containing visual overlay decisions.
        """
        timeline = [
            {
                "start": str(e.start_time),
                "end": str(e.end_time),
                "text": e.text,
            }
            for e in entries
        ]
        edl_entries = self.analyze_timeline(timeline)
        edl = EDL()
        for entry in edl_entries:
            edl.add_entry(entry)
        return edl

    @staticmethod
    def apply_overrides(
        edl_entries: list[EDLEntry],
        overrides: list[dict],
    ) -> list[EDLEntry]:
        """Apply user overrides to a list of EDL entries.

        Overrides can add, remove, or modify entries.  Each override dict
        may contain:

        - ``action``: ``"add"`` | ``"remove"`` | ``"modify"`` (default: ``"add"``)
        - ``match``: For ``"remove"``/``"modify"``, a dict of field→value to
          match against entries.
        - ``fields``: For ``"modify"``, a dict of field→new_value to apply.
        - For ``"add"``, full EDLEntry fields should be provided.

        Args:
            edl_entries: Existing EDL entries.
            overrides: List of override specifications.

        Returns:
            New list of EDLEntry objects with overrides applied.
        """
        result = list(edl_entries)

        for override in overrides:
            action = override.get("action", "add")

            if action == "remove":
                result = _apply_remove(result, override)
            elif action == "modify":
                result = _apply_modify(result, override)
            elif action == "add":
                result.extend(_apply_add(override))

        # Re-sort by timestamp
        result.sort(key=lambda e: e.timestamp)
        return result

    # ------------------------------------------------------------------
    # LLM prompt generation
    # ------------------------------------------------------------------

    def _generate_prompt_files(
        self,
        timeline: list[dict],
        video_context: dict,
    ) -> tuple[Path, Path]:
        """Generate prompt and expect JSON files for external LLM processing.

        Returns:
            Tuple of (prompt_path, expect_path).
        """
        prompt_id = uuid.uuid4().hex[:12]
        prompt_path = Path(f"/tmp/videoSticky-prompt-{prompt_id}.json")
        expect_path = Path(f"/tmp/videoSticky-expect-{prompt_id}.json")

        prompt_data = {
            "task": "keyword_extraction",
            "model": self.model,
            "video_context": video_context,
            "timeline": timeline,
            "instructions": {
                "description": (
                    "Analyze the subtitle timeline and extract keywords "
                    "that would benefit from visual enhancement. For each "
                    "keyword, determine the best visual_type, layout, "
                    "animation, and duration."
                ),
                "visual_types": sorted(VALID_VISUAL_TYPES),
                "priority_order": [
                    "technical concepts (text_box)",
                    "data/numbers (text_box)",
                    "emotional highlights (emoji)",
                    "humor points (sticker/meme)",
                ],
                "density": (
                    f"1-{_MAX_PER_WINDOW} visual enhancements per "
                    f"{_DENSITY_WINDOW_SEC}-second window. Avoid clutter."
                ),
                "layout_options": _LAYOUT_POSITIONS,
                "animation_options": list(_ANIMATION_MAP.values()),
            },
        }

        expect_data = {
            "output_format": {
                "type": "array",
                "items": {
                    "timestamp": "HH:MM:SS.mmm (start time)",
                    "end_timestamp": "HH:MM:SS.mmm (end time)",
                    "keyword": "string — the extracted keyword",
                    "visual_type": f"one of {sorted(VALID_VISUAL_TYPES)}",
                    "layout": f"one of {_LAYOUT_POSITIONS}",
                    "animation": "string — animation style",
                    "duration_ms": "integer — display duration in ms",
                    "custom_text": "string or null — optional explanation",
                    "priority": f"integer 1-{PRIORITY_HUMOR} (1=highest)",
                },
            },
            "notes": (
                "Return ONLY the JSON array. No markdown fences, no commentary."
            ),
        }

        prompt_path.write_text(
            json.dumps(prompt_data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        expect_path.write_text(
            json.dumps(expect_data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        return prompt_path, expect_path

    # ------------------------------------------------------------------
    # Rule-based fallback
    # ------------------------------------------------------------------

    def _rule_based_analysis(self, timeline: list[dict]) -> list[EDLEntry]:
        """Perform rule-based keyword extraction and EDL generation.

        Pipeline:
          1. Score words using TF-IDF across the timeline.
          2. Scan each segment for pattern-based keywords (technical,
             data, emotional, humor).
          3. Assign visual types and priorities.
          4. Apply density control (limit per time window).
          5. Build final EDL entries sorted by time.

        Args:
            timeline: List of dicts with ``start``, ``end``, ``text``.

        Returns:
            List of EDLEntry objects.
        """
        if not timeline:
            return []

        # 1. TF-IDF scoring across all segments
        texts = [item.get("text", "") for item in timeline]
        tfidf_scores = _extract_significant_words(
            texts, self._ignore_set, self.config.keywords.min_length,
        )

        # 2. Collect candidate keywords from each segment
        candidates: list[_KeywordCandidate] = []

        for item in timeline:
            start = _parse_ts(item["start"])
            end = _parse_ts(item["end"])
            text = item.get("text", "")

            # Pattern-based extraction
            pattern_keywords = self._extract_pattern_keywords(text)

            # TF-IDF top keywords
            tfidf_keywords = self._extract_tfidf_keywords(
                text, tfidf_scores,
            )

            # Merge: pattern keywords take priority, fill with TF-IDF
            seen: set[str] = set()
            for kw, visual_type, priority in pattern_keywords:
                if kw.lower() not in seen:
                    seen.add(kw.lower())
                    candidates.append(_KeywordCandidate(
                        keyword=kw, start=start, end=end,
                        visual_type=visual_type, priority=priority,
                        text_context=text,
                    ))

            max_fill = self.config.keywords.max_per_entry - len(seen)
            for kw, score in tfidf_keywords:
                if max_fill <= 0:
                    break
                if kw.lower() in seen:
                    continue
                seen.add(kw.lower())
                vtype, pri = _classify_keyword(kw, text)
                # TF-IDF keywords get slightly lower priority than pattern-matched ones
                candidates.append(_KeywordCandidate(
                    keyword=kw, start=start, end=end,
                    visual_type=vtype, priority=pri + 0.5,
                    text_context=text,
                ))
                max_fill -= 1

        # 3. Apply density control
        filtered = self._apply_density_control(candidates)

        # 4. Build EDL entries
        entries: list[EDLEntry] = []
        for idx, cand in enumerate(filtered):
            duration_ms = max(
                int((cand.end - cand.start).total_seconds() * 1000),
                500,
            )
            entries.append(EDLEntry(
                timestamp=cand.start,
                end_timestamp=cand.end,
                keyword=cand.keyword,
                visual_type=cand.visual_type,
                assets=[],
                layout=_LAYOUT_POSITIONS[idx % len(_LAYOUT_POSITIONS)],
                animation=_ANIMATION_MAP.get(cand.visual_type, "fade-in"),
                duration_ms=duration_ms,
                custom_text=None,
            ))

        return entries

    def _extract_pattern_keywords(
        self, text: str,
    ) -> list[tuple[str, str, int]]:
        """Extract keywords using pattern matching.

        Respects ``min_length`` and ``ignore_list`` from config.
        Returns list of (keyword, visual_type, priority).
        """
        results: list[tuple[str, str, int]] = []
        seen: set[str] = set()

        def _try_add(kw: str, vtype: str, pri: int) -> None:
            if kw.lower() in seen:
                return
            if kw.lower() in self._ignore_set:
                return
            if len(kw) < self.config.keywords.min_length:
                return
            seen.add(kw.lower())
            results.append((kw, vtype, pri))

        # Technical patterns → text_box
        for pat in _TECHNICAL_PATTERNS:
            for m in pat.finditer(text):
                _try_add(m.group(0), VISUAL_TEXT_BOX, PRIORITY_TECHNICAL)

        # Data/number patterns → text_box
        for pat in _DATA_PATTERNS:
            for m in pat.finditer(text):
                _try_add(m.group(0), VISUAL_TEXT_BOX, PRIORITY_DATA)

        # Emotional patterns → emoji
        for pat in _EMOTIONAL_PATTERNS:
            for m in pat.finditer(text):
                _try_add(m.group(0), VISUAL_EMOJI, PRIORITY_EMOTIONAL)

        # Humor/meme patterns
        for pat in _HUMOR_PATTERNS:
            for m in pat.finditer(text):
                kw = m.group(0)
                if kw.lower() in _MEME_KEYWORDS:
                    _try_add(kw, VISUAL_MEME, PRIORITY_HUMOR)
                else:
                    _try_add(kw, VISUAL_STICKER, PRIORITY_HUMOR)

        return results

    def _extract_tfidf_keywords(
        self,
        text: str,
        tfidf_scores: dict[str, float],
        top_n: int | None = None,
    ) -> list[tuple[str, float]]:
        """Extract top keywords from text based on TF-IDF scores.

        Returns list of (keyword, score) sorted by score descending.
        """
        if top_n is None:
            top_n = self.config.keywords.max_per_entry

        tokens = _tokenize(text)
        scored: list[tuple[str, float]] = []
        seen: set[str] = set()

        for token in tokens:
            if token in self._ignore_set:
                continue
            if len(token) < self.config.keywords.min_length:
                continue
            if token in seen:
                continue
            seen.add(token)
            score = tfidf_scores.get(token, 0.0)
            if score > 0:
                scored.append((token, score))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_n]

    def _apply_density_control(
        self,
        candidates: list[_KeywordCandidate],
    ) -> list[_KeywordCandidate]:
        """Enforce density limits: 1-3 entries per 30-second window.

        Within each window, sorts by priority and keeps up to _MAX_PER_WINDOW.
        """
        if not candidates:
            return []

        # Sort by priority first, then by start time
        candidates.sort(key=lambda c: (c.start, c.priority))

        # Group into time windows
        window_map: dict[int, list[_KeywordCandidate]] = {}
        for cand in candidates:
            window_idx = int(cand.start.total_seconds()) // _DENSITY_WINDOW_SEC
            window_map.setdefault(window_idx, []).append(cand)

        # Apply per-window limits
        result: list[_KeywordCandidate] = []
        for window_idx in sorted(window_map):
            window_items = window_map[window_idx]
            # Sort by priority (lower = higher priority)
            window_items.sort(key=lambda c: c.priority)
            # Keep at most _MAX_PER_WINDOW per window, ensure at least _MIN_PER_WINDOW
            keep_count = min(len(window_items), _MAX_PER_WINDOW)
            result.extend(window_items[:keep_count])

        return result


# ---------------------------------------------------------------------------
# Override helpers
# ---------------------------------------------------------------------------

def _apply_add(override: dict) -> list[EDLEntry]:
    """Create new EDLEntry from an add override."""
    ts = override.get("timestamp")
    end_ts = override.get("end_timestamp")
    if ts is None or end_ts is None:
        return []

    return [EDLEntry(
        timestamp=_parse_ts(ts),
        end_timestamp=_parse_ts(end_ts),
        keyword=override.get("keyword", ""),
        visual_type=override.get("visual_type", VISUAL_STICKER),
        assets=override.get("assets", []),
        layout=override.get("layout", "top-right"),
        animation=override.get("animation", "fade-in"),
        duration_ms=override.get("duration_ms", 2000),
        custom_text=override.get("custom_text"),
    )]


def _apply_remove(
    entries: list[EDLEntry], override: dict,
) -> list[EDLEntry]:
    """Remove entries matching the override's ``match`` criteria."""
    match = override.get("match", {})
    if not match:
        return entries

    def matches(entry: EDLEntry) -> bool:
        for field, value in match.items():
            entry_val = getattr(entry, field, None)
            if entry_val is None:
                return False
            # String comparison for timedelta fields
            if isinstance(entry_val, timedelta) and isinstance(value, str):
                if str(entry_val) != value:
                    return False
            elif entry_val != value:
                return False
        return True

    return [e for e in entries if not matches(e)]


def _apply_modify(
    entries: list[EDLEntry], override: dict,
) -> list[EDLEntry]:
    """Modify entries matching ``match`` criteria with new field values."""
    match = override.get("match", {})
    fields = override.get("fields", {})
    if not match or not fields:
        return entries

    result = []
    for entry in entries:
        if _entry_matches(entry, match):
            update = dict(fields)
            # Handle timedelta fields
            for ts_field in ("timestamp", "end_timestamp"):
                if ts_field in update and isinstance(update[ts_field], str):
                    update[ts_field] = _parse_ts(update[ts_field])
            result.append(entry.model_copy(update=update))
        else:
            result.append(entry)

    return result


def _entry_matches(entry: EDLEntry, match: dict) -> bool:
    """Check if an entry matches all match criteria."""
    for field, value in match.items():
        entry_val = getattr(entry, field, None)
        if entry_val is None:
            return False
        if isinstance(entry_val, timedelta) and isinstance(value, str):
            if str(entry_val) != value:
                return False
        elif entry_val != value:
            return False
    return True


# ---------------------------------------------------------------------------
# Internal candidate data class
# ---------------------------------------------------------------------------

class _KeywordCandidate:
    """Internal candidate for visual enhancement."""

    __slots__ = ("keyword", "start", "end", "visual_type", "priority", "text_context")

    def __init__(
        self,
        keyword: str,
        start: timedelta,
        end: timedelta,
        visual_type: str,
        priority: int | float,
        text_context: str = "",
    ) -> None:
        self.keyword = keyword
        self.start = start
        self.end = end
        self.visual_type = visual_type
        self.priority = priority
        self.text_context = text_context
