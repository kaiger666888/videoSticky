"""Tests for the keyword extraction agent module."""

from datetime import timedelta
from pathlib import Path

import pytest

from videoSticky.agent.keyword_agent import (
    VALID_VISUAL_TYPES,
    KeywordAgent,
    _classify_keyword,
    _compute_tfidf,
    _entry_matches,
    _extract_significant_words,
    _parse_ts,
    _tokenize,
    VISUAL_COMBO,
    VISUAL_EMOJI,
    VISUAL_ILLUSTRATION,
    VISUAL_MEME,
    VISUAL_STICKER,
    VISUAL_TEXT_BOX,
)
from videoSticky.config import Config
from videoSticky.edl import EDLEntry


# ---------------------------------------------------------------------------
# Sample data
# ---------------------------------------------------------------------------

SAMPLE_TIMELINE: list[dict] = [
    {
        "start": "00:00:01.000",
        "end": "00:00:04.000",
        "text": "Today we'll explore the REST API architecture pattern",
    },
    {
        "start": "00:00:05.000",
        "end": "00:00:08.500",
        "text": "The algorithm runs in O(n log n) time complexity",
    },
    {
        "start": "00:00:10.000",
        "end": "00:00:14.000",
        "text": "Revenue grew 42% reaching $3.5 billion!",
    },
    {
        "start": "00:00:15.000",
        "end": "00:00:18.000",
        "text": "That's absolutely hilarious lol the meme went viral",
    },
    {
        "start": "00:00:35.000",
        "end": "00:00:40.000",
        "text": "Machine learning models use gradient descent optimization",
    },
    {
        "start": "00:01:05.000",
        "end": "00:01:10.000",
        "text": "The CPU utilization hit 95% during peak load",
    },
]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def agent() -> KeywordAgent:
    """Create a default KeywordAgent."""
    return KeywordAgent(model="test-model")


@pytest.fixture
def agent_with_config() -> KeywordAgent:
    """Create a KeywordAgent with custom config."""
    config = Config()
    config.keywords.min_length = 3
    config.keywords.max_per_entry = 5
    return KeywordAgent(model="test", config=config)


# ---------------------------------------------------------------------------
# _parse_ts
# ---------------------------------------------------------------------------


class TestParseTimestamp:
    def test_parse_hhmmssmmm(self) -> None:
        td = _parse_ts("01:23:45.678")
        assert td == timedelta(hours=1, minutes=23, seconds=45, milliseconds=678)

    def test_parse_simple(self) -> None:
        td = _parse_ts("00:00:05.000")
        assert td == timedelta(seconds=5)

    def test_passthrough_timedelta(self) -> None:
        original = timedelta(seconds=10)
        assert _parse_ts(original) is original

    def test_no_milliseconds(self) -> None:
        td = _parse_ts("00:01:30")
        assert td == timedelta(minutes=1, seconds=30)


# ---------------------------------------------------------------------------
# _tokenize
# ---------------------------------------------------------------------------


class TestTokenize:
    def test_basic(self) -> None:
        assert _tokenize("Hello World") == ["hello", "world"]

    def test_strips_html(self) -> None:
        assert _tokenize("<b>Bold</b> text") == ["bold", "text"]

    def test_collapses_whitespace(self) -> None:
        assert _tokenize("many   spaces") == ["many", "spaces"]


# ---------------------------------------------------------------------------
# _classify_keyword
# ---------------------------------------------------------------------------


class TestClassifyKeyword:
    def test_technical_acronym(self) -> None:
        vtype, pri = _classify_keyword("API")
        assert vtype == VISUAL_TEXT_BOX
        assert pri == 1

    def test_technical_term(self) -> None:
        vtype, pri = _classify_keyword("algorithm")
        assert vtype == VISUAL_TEXT_BOX
        assert pri == 1

    def test_number(self) -> None:
        vtype, pri = _classify_keyword("42%")
        assert vtype == VISUAL_TEXT_BOX
        assert pri == 2

    def test_dollar_amount(self) -> None:
        vtype, pri = _classify_keyword("$3.5")
        assert vtype == VISUAL_TEXT_BOX
        assert pri == 2

    def test_emotional_word(self) -> None:
        vtype, pri = _classify_keyword("amazing")
        assert vtype == VISUAL_EMOJI
        assert pri == 3

    def test_meme_keyword(self) -> None:
        vtype, pri = _classify_keyword("lol")
        assert vtype == VISUAL_MEME
        assert pri == 4

    def test_default_sticker(self) -> None:
        vtype, pri = _classify_keyword("something")
        assert vtype == VISUAL_STICKER


# ---------------------------------------------------------------------------
# TF-IDF
# ---------------------------------------------------------------------------


class TestTfidf:
    def test_empty_documents(self) -> None:
        assert _compute_tfidf([]) == {}

    def test_single_term(self) -> None:
        scores = _compute_tfidf([["python", "python", "python"]])
        assert "python" in scores
        assert scores["python"] > 0

    def test_rare_terms_score_higher_with_equal_tf(self) -> None:
        # Same TF (1/2) for both, but rare word has higher IDF
        docs = [
            ["common", "rare"],
            ["common", "other"],
        ]
        scores = _compute_tfidf(docs)
        assert scores.get("rare", 0) > scores.get("common", 0)

    def test_higher_tf_can_beat_lower_idf(self) -> None:
        # "common" appears 3x per doc → high TF beats IDF of rare terms
        docs = [
            ["common", "common", "common", "rare"],
            ["common", "common", "common"],
        ]
        scores = _compute_tfidf(docs)
        assert scores.get("common", 0) > scores.get("rare", 0)

    def test_extract_significant_words(self) -> None:
        texts = [
            "python programming language",
            "python web framework",
            "programming data structures",
        ]
        scores = _extract_significant_words(texts, set())
        assert isinstance(scores, dict)
        assert len(scores) > 0


# ---------------------------------------------------------------------------
# KeywordAgent — analyze_timeline (rule-based fallback)
# ---------------------------------------------------------------------------


class TestAnalyzeTimeline:
    def test_empty_timeline(self, agent: KeywordAgent) -> None:
        result = agent.analyze_timeline([])
        assert result == []

    def test_returns_edl_entries(self, agent: KeywordAgent) -> None:
        result = agent.analyze_timeline(SAMPLE_TIMELINE)
        assert all(isinstance(e, EDLEntry) for e in result)

    def test_entries_have_valid_visual_type(self, agent: KeywordAgent) -> None:
        result = agent.analyze_timeline(SAMPLE_TIMELINE)
        for entry in result:
            assert entry.visual_type in VALID_VISUAL_TYPES

    def test_technical_keyword_detected(self, agent: KeywordAgent) -> None:
        timeline = [
            {
                "start": "00:00:01.000",
                "end": "00:00:04.000",
                "text": "The REST API handles HTTP requests",
            },
        ]
        result = agent.analyze_timeline(timeline)
        keywords = [e.keyword.upper() for e in result]
        assert any(kw in keywords for kw in ["REST", "API", "HTTP"])

    def test_data_numbers_detected(self, agent: KeywordAgent) -> None:
        timeline = [
            {
                "start": "00:00:01.000",
                "end": "00:00:04.000",
                "text": "Revenue grew 42% reaching $3.5 billion",
            },
        ]
        result = agent.analyze_timeline(timeline)
        keywords = [e.keyword for e in result]
        assert any("42" in kw or "$" in kw or "billion" in kw for kw in keywords)

    def test_emotional_keyword_detected(self, agent: KeywordAgent) -> None:
        timeline = [
            {
                "start": "00:00:01.000",
                "end": "00:00:04.000",
                "text": "This is absolutely amazing and incredible!",
            },
        ]
        result = agent.analyze_timeline(timeline)
        keywords_lower = [e.keyword.lower() for e in result]
        assert any(w in keywords_lower for w in ["amazing", "incredible", "absolutely"])

    def test_meme_keyword_detected(self, agent: KeywordAgent) -> None:
        timeline = [
            {
                "start": "00:00:01.000",
                "end": "00:00:04.000",
                "text": "That was lol so funny the meme went viral",
            },
        ]
        result = agent.analyze_timeline(timeline)
        keywords_lower = [e.keyword.lower() for e in result]
        assert "lol" in keywords_lower or "meme" in keywords_lower or "viral" in keywords_lower

    def test_density_control(self, agent: KeywordAgent) -> None:
        """Many keywords in a single 30-second window should be limited."""
        timeline = [
            {
                "start": "00:00:01.000",
                "end": "00:00:03.000",
                "text": "API SDK REST HTTP JSON XML SQL ORM CRUD",
            },
            {
                "start": "00:00:04.000",
                "end": "00:00:06.000",
                "text": "CPU GPU RAM SSD algorithm framework protocol",
            },
            {
                "start": "00:00:07.000",
                "end": "00:00:09.000",
                "text": "compiler runtime middleware architecture",
            },
        ]
        result = agent.analyze_timeline(timeline)
        # All within the first 30-second window → max 3 entries
        assert len(result) <= 3

    def test_entries_sorted_by_timestamp(self, agent: KeywordAgent) -> None:
        result = agent.analyze_timeline(SAMPLE_TIMELINE)
        timestamps = [e.timestamp for e in result]
        assert timestamps == sorted(timestamps)

    def test_custom_duration(self, agent: KeywordAgent) -> None:
        timeline = [
            {
                "start": "00:00:01.000",
                "end": "00:00:05.000",
                "text": "The API framework provides middleware",
            },
        ]
        result = agent.analyze_timeline(timeline)
        for entry in result:
            assert entry.duration_ms > 0
            # 4 seconds = 4000ms
            assert entry.duration_ms == 4000

    def test_min_duration_500ms(self, agent: KeywordAgent) -> None:
        timeline = [
            {
                "start": "00:00:01.000",
                "end": "00:00:01.200",  # only 200ms
                "text": "API",
            },
        ]
        result = agent.analyze_timeline(timeline)
        for entry in result:
            assert entry.duration_ms >= 500


# ---------------------------------------------------------------------------
# KeywordAgent — prompt file generation
# ---------------------------------------------------------------------------


class TestPromptGeneration:
    def test_generates_prompt_file(self, agent: KeywordAgent) -> None:
        timeline = SAMPLE_TIMELINE[:2]
        agent.analyze_timeline(timeline)

        # Check that prompt files were created in /tmp/
        import glob
        prompts = glob.glob("/tmp/videoSticky-prompt-*.json")
        expects = glob.glob("/tmp/videoSticky-expect-*.json")
        assert len(prompts) >= 1
        assert len(expects) >= 1

    def test_prompt_file_structure(self, agent: KeywordAgent) -> None:
        import json
        timeline = SAMPLE_TIMELINE[:1]
        # Call _generate_prompt_files directly to avoid interference from other tests
        prompt_path, expect_path = agent._generate_prompt_files(
            timeline, {"title": "Test Video"},
        )

        data = json.loads(prompt_path.read_text())
        assert data["task"] == "keyword_extraction"
        assert data["model"] == "test-model"
        assert data["video_context"]["title"] == "Test Video"
        assert len(data["timeline"]) == 1
        assert "instructions" in data
        assert "visual_types" in data["instructions"]

        # Cleanup
        prompt_path.unlink(missing_ok=True)
        expect_path.unlink(missing_ok=True)

    def test_expect_file_structure(self, agent: KeywordAgent) -> None:
        import json
        import glob
        timeline = SAMPLE_TIMELINE[:1]
        agent.analyze_timeline(timeline)

        expect_files = sorted(glob.glob("/tmp/videoSticky-expect-*.json"))
        assert expect_files

        data = json.loads(Path(expect_files[-1]).read_text())
        assert "output_format" in data
        assert "items" in data["output_format"]


# ---------------------------------------------------------------------------
# KeywordAgent — legacy analyze() API
# ---------------------------------------------------------------------------


class TestLegacyAnalyze:
    def test_with_subtitle_segments(self, agent: KeywordAgent) -> None:
        from videoSticky.parser.srt_parser import SubtitleSegment

        segments = [
            SubtitleSegment(
                start_time=timedelta(seconds=1),
                end_time=timedelta(seconds=4),
                text="The REST API architecture",
                index=1,
            ),
            SubtitleSegment(
                start_time=timedelta(seconds=5),
                end_time=timedelta(seconds=8),
                text="Machine learning optimization",
                index=2,
            ),
        ]
        edl = agent.analyze(segments)
        assert len(edl.entries) > 0
        assert all(isinstance(e, EDLEntry) for e in edl.entries)


# ---------------------------------------------------------------------------
# apply_overrides
# ---------------------------------------------------------------------------


class TestApplyOverrides:
    def _make_entry(
        self,
        keyword: str = "test",
        start: str = "00:00:01.000",
        end: str = "00:00:04.000",
        visual_type: str = VISUAL_STICKER,
    ) -> EDLEntry:
        return EDLEntry(
            timestamp=_parse_ts(start),
            end_timestamp=_parse_ts(end),
            keyword=keyword,
            visual_type=visual_type,
            assets=[],
            layout="top-right",
            animation="fade-in",
            duration_ms=3000,
        )

    def test_add_entry(self) -> None:
        original = [self._make_entry("API")]
        overrides = [
            {
                "action": "add",
                "timestamp": "00:00:10.000",
                "end_timestamp": "00:00:13.000",
                "keyword": "new_keyword",
                "visual_type": VISUAL_EMOJI,
            },
        ]
        result = KeywordAgent.apply_overrides(original, overrides)
        assert len(result) == 2
        assert result[1].keyword == "new_keyword"

    def test_remove_entry(self) -> None:
        original = [
            self._make_entry("API"),
            self._make_entry("REST", start="00:00:05.000", end="00:00:08.000"),
        ]
        overrides = [
            {"action": "remove", "match": {"keyword": "API"}},
        ]
        result = KeywordAgent.apply_overrides(original, overrides)
        assert len(result) == 1
        assert result[0].keyword == "REST"

    def test_remove_no_match(self) -> None:
        original = [self._make_entry("API")]
        overrides = [
            {"action": "remove", "match": {"keyword": "nonexistent"}},
        ]
        result = KeywordAgent.apply_overrides(original, overrides)
        assert len(result) == 1

    def test_modify_entry(self) -> None:
        original = [self._make_entry("API", visual_type=VISUAL_TEXT_BOX)]
        overrides = [
            {
                "action": "modify",
                "match": {"keyword": "API"},
                "fields": {"visual_type": VISUAL_EMOJI, "animation": "pop"},
            },
        ]
        result = KeywordAgent.apply_overrides(original, overrides)
        assert len(result) == 1
        assert result[0].visual_type == VISUAL_EMOJI
        assert result[0].animation == "pop"

    def test_modify_preserves_unmatched(self) -> None:
        original = [
            self._make_entry("API"),
            self._make_entry("REST", start="00:00:05.000", end="00:00:08.000"),
        ]
        overrides = [
            {
                "action": "modify",
                "match": {"keyword": "API"},
                "fields": {"visual_type": VISUAL_MEME},
            },
        ]
        result = KeywordAgent.apply_overrides(original, overrides)
        assert len(result) == 2
        api_entry = next(e for e in result if e.keyword == "API")
        rest_entry = next(e for e in result if e.keyword == "REST")
        assert api_entry.visual_type == VISUAL_MEME
        assert rest_entry.visual_type == VISUAL_STICKER  # unchanged

    def test_add_with_timedelta_string(self) -> None:
        overrides = [
            {
                "action": "add",
                "timestamp": "00:00:20.000",
                "end_timestamp": "00:00:23.000",
                "keyword": "added",
            },
        ]
        result = KeywordAgent.apply_overrides([], overrides)
        assert len(result) == 1
        assert result[0].timestamp == timedelta(seconds=20)

    def test_empty_overrides(self) -> None:
        original = [self._make_entry("API")]
        result = KeywordAgent.apply_overrides(original, [])
        assert result == original

    def test_result_sorted_by_timestamp(self) -> None:
        original = [
            self._make_entry("late", start="00:00:20.000", end="00:00:23.000"),
        ]
        overrides = [
            {
                "action": "add",
                "timestamp": "00:00:05.000",
                "end_timestamp": "00:00:08.000",
                "keyword": "early",
            },
        ]
        result = KeywordAgent.apply_overrides(original, overrides)
        assert result[0].keyword == "early"
        assert result[1].keyword == "late"

    def test_add_missing_timestamps_skipped(self) -> None:
        overrides = [
            {
                "action": "add",
                "keyword": "no_time",
            },
        ]
        result = KeywordAgent.apply_overrides([], overrides)
        assert len(result) == 0

    def test_modify_with_timedelta_field(self) -> None:
        original = [self._make_entry("API")]
        overrides = [
            {
                "action": "modify",
                "match": {"keyword": "API"},
                "fields": {"timestamp": "00:00:10.000"},
            },
        ]
        result = KeywordAgent.apply_overrides(original, overrides)
        assert result[0].timestamp == timedelta(seconds=10)

    def test_multiple_overrides(self) -> None:
        original = [
            self._make_entry("API"),
            self._make_entry("REST", start="00:00:05.000", end="00:00:08.000"),
            self._make_entry("JSON", start="00:00:10.000", end="00:00:13.000"),
        ]
        overrides = [
            {"action": "remove", "match": {"keyword": "REST"}},
            {
                "action": "modify",
                "match": {"keyword": "JSON"},
                "fields": {"visual_type": VISUAL_ILLUSTRATION},
            },
            {
                "action": "add",
                "timestamp": "00:00:20.000",
                "end_timestamp": "00:00:23.000",
                "keyword": "added",
            },
        ]
        result = KeywordAgent.apply_overrides(original, overrides)
        keywords = [e.keyword for e in result]
        assert "REST" not in keywords
        assert "API" in keywords
        assert "JSON" in keywords
        assert "added" in keywords
        json_entry = next(e for e in result if e.keyword == "JSON")
        assert json_entry.visual_type == VISUAL_ILLUSTRATION


# ---------------------------------------------------------------------------
# _entry_matches helper
# ---------------------------------------------------------------------------


class TestEntryMatches:
    def test_match_keyword(self) -> None:
        entry = EDLEntry(
            timestamp=timedelta(seconds=1),
            end_timestamp=timedelta(seconds=4),
            keyword="API",
        )
        assert _entry_matches(entry, {"keyword": "API"})
        assert not _entry_matches(entry, {"keyword": "REST"})

    def test_match_visual_type(self) -> None:
        entry = EDLEntry(
            timestamp=timedelta(seconds=1),
            end_timestamp=timedelta(seconds=4),
            keyword="test",
            visual_type=VISUAL_TEXT_BOX,
        )
        assert _entry_matches(entry, {"visual_type": VISUAL_TEXT_BOX})
        assert not _entry_matches(entry, {"visual_type": VISUAL_MEME})

    def test_match_multiple_fields(self) -> None:
        entry = EDLEntry(
            timestamp=timedelta(seconds=1),
            end_timestamp=timedelta(seconds=4),
            keyword="API",
            visual_type=VISUAL_TEXT_BOX,
        )
        assert _entry_matches(entry, {"keyword": "API", "visual_type": VISUAL_TEXT_BOX})
        assert not _entry_matches(entry, {"keyword": "API", "visual_type": VISUAL_MEME})

    def test_match_nonexistent_field(self) -> None:
        entry = EDLEntry(
            timestamp=timedelta(seconds=1),
            end_timestamp=timedelta(seconds=4),
            keyword="test",
        )
        assert not _entry_matches(entry, {"nonexistent": "value"})

    def test_match_empty_criteria(self) -> None:
        entry = EDLEntry(
            timestamp=timedelta(seconds=1),
            end_timestamp=timedelta(seconds=4),
            keyword="test",
        )
        assert _entry_matches(entry, {})


# ---------------------------------------------------------------------------
# KeywordAgent — config integration
# ---------------------------------------------------------------------------


class TestConfigIntegration:
    def test_custom_min_length(self) -> None:
        config = Config()
        config.keywords.min_length = 8  # only words with 8+ chars
        agent = KeywordAgent(config=config)
        timeline = [
            {
                "start": "00:00:01.000",
                "end": "00:00:04.000",
                "text": "The API framework provides optimization",
            },
        ]
        result = agent.analyze_timeline(timeline)
        # "API" (3 chars) should be filtered by min_length=8
        keywords_lower = [e.keyword.lower() for e in result]
        assert "api" not in keywords_lower

    def test_ignore_list(self) -> None:
        config = Config()
        config.keywords.ignore_list = ["algorithm", "framework"]
        agent = KeywordAgent(config=config)
        timeline = [
            {
                "start": "00:00:01.000",
                "end": "00:00:04.000",
                "text": "The algorithm framework REST API",
            },
        ]
        result = agent.analyze_timeline(timeline)
        keywords_lower = [e.keyword.lower() for e in result]
        assert "algorithm" not in keywords_lower
        assert "framework" not in keywords_lower

    def test_model_stored(self) -> None:
        agent = KeywordAgent(model="gpt-4")
        assert agent.model == "gpt-4"
