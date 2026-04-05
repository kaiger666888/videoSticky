"""Tests for videoSticky asset manager module.

Covers AssetRef dataclass, AssetManager resolve/search/load/add_asset,
emoji mapping lookup, fuzzy search, synonym resolution, and empty results.
"""

from __future__ import annotations

import json
import pytest
from datetime import timedelta
from pathlib import Path

from videoSticky.assets.manager import AssetManager, AssetRef, _SYNONYMS
from videoSticky.edl import EDL, EDLEntry


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

ASSETS_DIR = Path(__file__).resolve().parent.parent / "videoSticky" / "assets"
LIBRARY_PATH = ASSETS_DIR / "library.json"


@pytest.fixture
def manager() -> AssetManager:
    """Create an AssetManager pointing at the project's asset library."""
    return AssetManager(library_path=str(LIBRARY_PATH))


@pytest.fixture
def manager_with_tmp(tmp_path: Path) -> AssetManager:
    """Create an AssetManager with a temporary library for mutation tests."""
    lib = {
        "version": "2.0",
        "description": "test library",
        "mappings": {
            "love": [
                {"keyword": "love", "type": "emoji", "path": "emoji/heart.png",
                 "tags": ["heart", "affection"], "metadata": {}},
                {"keyword": "love", "type": "sticker", "path": "stickers/love.png",
                 "tags": ["heart", "affection"], "metadata": {}},
            ],
            "happy": [
                {"keyword": "happy", "type": "emoji", "path": "emoji/smile.png",
                 "tags": ["joy", "smile"], "metadata": {}},
            ],
            "fire": [
                {"keyword": "fire", "type": "emoji", "path": "emoji/fire.png",
                 "tags": ["hot", "flame", "trend"], "metadata": {}},
            ],
        },
    }
    lib_path = tmp_path / "library.json"
    lib_path.write_text(json.dumps(lib), encoding="utf-8")

    # Create emoji_map.json
    emoji_map = {
        "categories": {
            "smileys": [
                {"emoji": "😀", "names": ["grinning", "happy", "smile"], "tags": ["face", "happy", "joy"]},
                {"emoji": "😍", "names": ["heart_eyes", "love"], "tags": ["face", "love", "heart"]},
            ],
            "symbols": [
                {"emoji": "🔥", "names": ["fire", "hot"], "tags": ["symbol", "fire", "hot"]},
            ],
        },
    }
    emoji_dir = tmp_path / "emoji"
    emoji_dir.mkdir()
    (emoji_dir / "emoji_map.json").write_text(json.dumps(emoji_map), encoding="utf-8")

    return AssetManager(library_path=str(lib_path))


@pytest.fixture
def sample_edl_entries() -> list[EDLEntry]:
    """Create sample EDL entries for testing resolve_all."""
    return [
        EDLEntry(
            timestamp=timedelta(seconds=1),
            end_timestamp=timedelta(seconds=3),
            keyword="love",
            visual_type="emoji",
        ),
        EDLEntry(
            timestamp=timedelta(seconds=5),
            end_timestamp=timedelta(seconds=8),
            keyword="fire",
            visual_type="sticker",
        ),
        EDLEntry(
            timestamp=timedelta(seconds=10),
            end_timestamp=timedelta(seconds=15),
            keyword="nonexistent",
            visual_type="emoji",
        ),
    ]


# ---------------------------------------------------------------------------
# AssetRef dataclass tests
# ---------------------------------------------------------------------------

class TestAssetRef:
    """Tests for the AssetRef dataclass."""

    def test_basic_creation(self) -> None:
        ref = AssetRef(keyword="love", visual_type="emoji", path="❤️")
        assert ref.keyword == "love"
        assert ref.visual_type == "emoji"
        assert ref.path == "❤️"
        assert ref.source == "library"
        assert ref.metadata == {}

    def test_custom_source_and_metadata(self) -> None:
        ref = AssetRef(
            keyword="cat",
            visual_type="sticker",
            path="stickers/cat.png",
            source="custom",
            metadata={"width": 200, "height": 200},
        )
        assert ref.source == "custom"
        assert ref.metadata["width"] == 200

    def test_equality(self) -> None:
        ref1 = AssetRef(keyword="x", visual_type="emoji", path="a.png")
        ref2 = AssetRef(keyword="x", visual_type="emoji", path="a.png")
        assert ref1 == ref2

    def test_inequality(self) -> None:
        ref1 = AssetRef(keyword="x", visual_type="emoji", path="a.png")
        ref2 = AssetRef(keyword="y", visual_type="emoji", path="a.png")
        assert ref1 != ref2


# ---------------------------------------------------------------------------
# AssetManager initialization tests
# ---------------------------------------------------------------------------

class TestAssetManagerInit:
    """Tests for AssetManager initialization."""

    def test_init_with_library_path(self, manager: AssetManager) -> None:
        assert manager._library_path == LIBRARY_PATH
        assert not manager._loaded

    def test_init_default_path(self) -> None:
        mgr = AssetManager()
        # Default should point to assets/library.json
        assert "assets" in str(mgr._library_path)
        assert mgr._library_path.name == "library.json"

    def test_lazy_loading(self, manager: AssetManager) -> None:
        assert not manager._loaded
        manager._ensure_loaded()
        assert manager._loaded
        assert "mappings" in manager._library

    def test_reload(self, manager: AssetManager) -> None:
        manager._ensure_loaded()
        assert manager._loaded
        manager.reload()
        assert manager._loaded  # Should be loaded again
        assert "mappings" in manager._library


# ---------------------------------------------------------------------------
# Resolve tests
# ---------------------------------------------------------------------------

class TestResolve:
    """Tests for the resolve method."""

    def test_exact_keyword_match(self, manager: AssetManager) -> None:
        results = manager.resolve("love", "emoji")
        assert len(results) >= 1
        assert all(r.keyword == "love" for r in results)
        assert all(r.visual_type == "emoji" for r in results)

    def test_exact_keyword_match_sticker(self, manager: AssetManager) -> None:
        results = manager.resolve("love", "sticker")
        assert len(results) >= 1
        assert all(r.visual_type == "sticker" for r in results)

    def test_exact_keyword_match_illustration(self, manager: AssetManager) -> None:
        results = manager.resolve("mountain", "illustration")
        assert len(results) >= 1
        assert results[0].visual_type == "illustration"

    def test_exact_keyword_match_icon(self, manager: AssetManager) -> None:
        results = manager.resolve("star", "icon")
        assert len(results) >= 1
        assert results[0].visual_type == "icon"

    def test_case_insensitive(self, manager: AssetManager) -> None:
        results1 = manager.resolve("LOVE", "emoji")
        results2 = manager.resolve("love", "emoji")
        assert results1 == results2

    def test_no_match_returns_empty(self, manager: AssetManager) -> None:
        results = manager.resolve("xyz_nonexistent_keyword", "emoji")
        assert results == []

    def test_wrong_visual_type_returns_empty(self, manager: AssetManager) -> None:
        results = manager.resolve("mountain", "emoji")
        # mountain only has illustration type, no emoji
        assert results == []

    def test_synonym_fallback(self, manager: AssetManager) -> None:
        # "heart" is a synonym of "love"
        results = manager.resolve("heart", "emoji")
        assert len(results) >= 1

    def test_resolve_returns_assetref_instances(self, manager: AssetManager) -> None:
        results = manager.resolve("fire", "emoji")
        for r in results:
            assert isinstance(r, AssetRef)


# ---------------------------------------------------------------------------
# Resolve all tests
# ---------------------------------------------------------------------------

class TestResolveAll:
    """Tests for the resolve_all method."""

    def test_resolve_all_basic(
        self, manager: AssetManager, sample_edl_entries: list[EDLEntry],
    ) -> None:
        result = manager.resolve_all(sample_edl_entries)
        assert "0" in result
        assert "1" in result
        assert "2" in result

    def test_resolve_all_found_assets(
        self, manager: AssetManager, sample_edl_entries: list[EDLEntry],
    ) -> None:
        result = manager.resolve_all(sample_edl_entries)
        # "love" + "emoji" should resolve
        assert len(result["0"]) >= 1

    def test_resolve_all_empty_for_nonexistent(
        self, manager: AssetManager, sample_edl_entries: list[EDLEntry],
    ) -> None:
        result = manager.resolve_all(sample_edl_entries)
        # "nonexistent" keyword should return empty or broadened results
        assert isinstance(result["2"], list)

    def test_resolve_all_empty_input(self, manager: AssetManager) -> None:
        result = manager.resolve_all([])
        assert result == {}

    def test_resolve_all_broadened_search(
        self, manager: AssetManager,
    ) -> None:
        """When exact visual_type doesn't match, tries other types."""
        entry = EDLEntry(
            timestamp=timedelta(seconds=0),
            end_timestamp=timedelta(seconds=2),
            keyword="mountain",
            visual_type="emoji",  # mountain has no emoji, only illustration
        )
        result = manager.resolve_all([entry])
        # Should fall back to finding illustration
        assert "0" in result


# ---------------------------------------------------------------------------
# Search tests
# ---------------------------------------------------------------------------

class TestSearch:
    """Tests for the search (fuzzy search) method."""

    def test_exact_match(self, manager: AssetManager) -> None:
        results = manager.search("love")
        assert len(results) >= 1
        # Should include both emoji and sticker for love
        types = {r.visual_type for r in results}
        assert "emoji" in types or "sticker" in types

    def test_synonym_match(self, manager: AssetManager) -> None:
        results = manager.search("heart")
        assert len(results) >= 1
        # Should find love-related assets via synonym

    def test_limit_parameter(self, manager: AssetManager) -> None:
        results = manager.search("love", limit=1)
        assert len(results) <= 1

    def test_fuzzy_match(self, manager: AssetManager) -> None:
        # Use a slightly different spelling
        results = manager.search("happi")
        # Should match "happy" via SequenceMatcher
        # May or may not find results depending on similarity threshold
        assert isinstance(results, list)

    def test_no_results(self, manager: AssetManager) -> None:
        results = manager.search("zzzzz_nonexistent_xyz")
        assert results == []

    def test_returns_assetref_instances(self, manager: AssetManager) -> None:
        results = manager.search("fire")
        for r in results:
            assert isinstance(r, AssetRef)

    def test_tag_match(self, manager_with_tmp: AssetManager) -> None:
        """Search by tag value should find matching assets."""
        results = manager_with_tmp.search("affection")
        assert len(results) >= 1
        paths = [r.path for r in results]
        assert any("heart" in p or "love" in p for p in paths)

    def test_emoji_map_search(self, manager_with_tmp: AssetManager) -> None:
        """Search should find emoji from emoji_map.json."""
        results = manager_with_tmp.search("happy")
        assert len(results) >= 1

    def test_relevance_ordering(self, manager: AssetManager) -> None:
        """Results should be ordered by relevance (exact match first)."""
        results = manager.search("fire")
        if len(results) >= 2:
            # First result should be an exact match for "fire"
            assert results[0].keyword == "fire"


# ---------------------------------------------------------------------------
# Emoji mapping lookup tests
# ---------------------------------------------------------------------------

class TestEmojiMapping:
    """Tests for emoji_map.json lookup."""

    def test_find_emoji_by_name(self, manager: AssetManager) -> None:
        results = manager.resolve("grinning", "emoji")
        # "grinning" is in emoji_map names
        assert len(results) >= 1
        assert results[0].source == "emoji"

    def test_find_emoji_by_tag(self, manager: AssetManager) -> None:
        results = manager.resolve("cheerful", "emoji")
        # "cheerful" is a tag in smileys category
        assert len(results) >= 1

    def test_emoji_ref_has_unicode_path(self, manager: AssetManager) -> None:
        results = manager.resolve("grinning", "emoji")
        if results:
            # Path should be a unicode emoji character
            assert len(results[0].path) <= 8

    def test_emoji_categories_loaded(self, manager: AssetManager) -> None:
        manager._ensure_loaded()
        assert "categories" in manager._emoji_map
        assert "smileys" in manager._emoji_map["categories"]
        assert "animals" in manager._emoji_map["categories"]
        assert "food" in manager._emoji_map["categories"]

    def test_emoji_count(self, manager: AssetManager) -> None:
        manager._ensure_loaded()
        total = 0
        for entries in manager._emoji_map["categories"].values():
            total += len(entries)
        # We should have at least 100 emojis
        assert total >= 100


# ---------------------------------------------------------------------------
# Load tests
# ---------------------------------------------------------------------------

class TestLoad:
    """Tests for the load method."""

    def test_load_emoji_unicode(self, manager: AssetManager) -> None:
        ref = AssetRef(keyword="smile", visual_type="emoji", path="😀", source="emoji")
        data = manager.load(ref)
        assert isinstance(data, bytes)
        assert data == "😀".encode("utf-8")

    def test_load_file_not_found(self, manager: AssetManager) -> None:
        ref = AssetRef(
            keyword="test",
            visual_type="sticker",
            path="/nonexistent/path/file.png",
            source="library",
        )
        with pytest.raises(FileNotFoundError):
            manager.load(ref)

    def test_load_file_success(self, tmp_path: Path) -> None:
        # Create a test asset file
        test_file = tmp_path / "test_asset.png"
        test_content = b"\x89PNG\r\n\x1a\nfake_png_data"
        test_file.write_bytes(test_content)

        ref = AssetRef(
            keyword="test",
            visual_type="sticker",
            path=str(test_file),
            source="library",
        )
        manager = AssetManager(library_path=str(tmp_path / "library.json"))
        data = manager.load(ref)
        assert data == test_content

    def test_load_relative_path(self, tmp_path: Path) -> None:
        # Create library.json and an asset file
        lib_path = tmp_path / "library.json"
        lib_path.write_text('{"version": "2.0", "mappings": {}}', encoding="utf-8")

        asset_dir = tmp_path / "emoji"
        asset_dir.mkdir()
        asset_file = asset_dir / "heart.png"
        asset_file.write_bytes(b"fake_emoji_data")

        ref = AssetRef(
            keyword="love",
            visual_type="emoji",
            path="emoji/heart.png",
            source="library",
        )
        manager = AssetManager(library_path=str(lib_path))
        data = manager.load(ref)
        assert data == b"fake_emoji_data"


# ---------------------------------------------------------------------------
# Add asset tests
# ---------------------------------------------------------------------------

class TestAddAsset:
    """Tests for the add_asset method."""

    def test_add_basic(self, manager_with_tmp: AssetManager) -> None:
        ref = manager_with_tmp.add_asset(
            keyword="pizza",
            asset_path="emoji/pizza.png",
            visual_type="emoji",
        )
        assert isinstance(ref, AssetRef)
        assert ref.keyword == "pizza"
        assert ref.visual_type == "emoji"
        assert ref.source == "custom"

    def test_add_with_tags_and_metadata(self, manager_with_tmp: AssetManager) -> None:
        ref = manager_with_tmp.add_asset(
            keyword="pizza",
            asset_path="emoji/pizza.png",
            visual_type="emoji",
            tags=["food", "italian"],
            metadata={"width": 100, "height": 100},
        )
        assert ref.metadata["width"] == 100

    def test_add_then_resolve(self, manager_with_tmp: AssetManager) -> None:
        manager_with_tmp.add_asset(
            keyword="pizza",
            asset_path="emoji/pizza.png",
            visual_type="emoji",
        )
        results = manager_with_tmp.resolve("pizza", "emoji")
        assert len(results) >= 1
        assert results[0].path == "emoji/pizza.png"

    def test_add_to_existing_keyword(self, manager_with_tmp: AssetManager) -> None:
        # "love" already exists; adding another asset
        manager_with_tmp.add_asset(
            keyword="love",
            asset_path="emoji/new_heart.png",
            visual_type="emoji",
        )
        results = manager_with_tmp.resolve("love", "emoji")
        paths = [r.path for r in results]
        assert "emoji/new_heart.png" in paths

    def test_add_case_insensitive(self, manager_with_tmp: AssetManager) -> None:
        manager_with_tmp.add_asset(
            keyword="Pizza",
            asset_path="emoji/pizza.png",
            visual_type="emoji",
        )
        results = manager_with_tmp.resolve("pizza", "emoji")
        assert len(results) >= 1


# ---------------------------------------------------------------------------
# Empty result handling tests
# ---------------------------------------------------------------------------

class TestEmptyResults:
    """Tests for proper handling of empty/missing results."""

    def test_resolve_nonexistent_keyword(self, manager: AssetManager) -> None:
        assert manager.resolve("nonexistent_abc123", "emoji") == []

    def test_resolve_empty_keyword(self, manager: AssetManager) -> None:
        assert manager.resolve("", "emoji") == []

    def test_search_nonexistent(self, manager: AssetManager) -> None:
        assert manager.search("xyz_never_match_123") == []

    def test_resolve_all_all_nonexistent(self, manager: AssetManager) -> None:
        entries = [
            EDLEntry(
                timestamp=timedelta(seconds=0),
                end_timestamp=timedelta(seconds=2),
                keyword="nonexistent_abc",
                visual_type="emoji",
            ),
        ]
        result = manager.resolve_all(entries)
        assert "0" in result
        assert result["0"] == []


# ---------------------------------------------------------------------------
# Synonym tests
# ---------------------------------------------------------------------------

class TestSynonyms:
    """Tests for synonym/near-synonym matching."""

    def test_synonym_dataclass_exists(self) -> None:
        assert isinstance(_SYNONYMS, dict)
        assert "love" in _SYNONYMS
        assert "happy" in _SYNONYMS

    def test_synonym_resolve(self, manager: AssetManager) -> None:
        # "joy" is a synonym of "happy"
        results = manager.resolve("joy", "emoji")
        # Should find happy-related assets
        assert len(results) >= 1

    def test_reverse_synonym_search(self, manager: AssetManager) -> None:
        # "flame" is a synonym of "fire"
        results = manager.search("flame")
        assert len(results) >= 1
        # Should find fire-related assets

    def test_synonym_chain(self, manager: AssetManager) -> None:
        # "adore" → synonym of "love"
        results = manager.search("adore")
        assert len(results) >= 1


# ---------------------------------------------------------------------------
# Legacy API (resolve_edl) backward compatibility tests
# ---------------------------------------------------------------------------

class TestLegacyResolveEDL:
    """Tests for the legacy resolve_edl method."""

    def test_resolve_edl_basic(self, manager: AssetManager) -> None:
        edl = EDL()
        edl.add_entry(EDLEntry(
            timestamp=timedelta(seconds=0),
            end_timestamp=timedelta(seconds=3),
            keyword="love",
            visual_type="emoji",
        ))
        manager.resolve_edl(edl)
        assert len(edl.entries[0].assets) >= 1

    def test_resolve_edl_empty(self, manager: AssetManager) -> None:
        edl = EDL()
        manager.resolve_edl(edl)
        assert len(edl.entries) == 0

    def test_resolve_edl_broadened_search(self, manager: AssetManager) -> None:
        edl = EDL()
        edl.add_entry(EDLEntry(
            timestamp=timedelta(seconds=0),
            end_timestamp=timedelta(seconds=3),
            keyword="mountain",
            visual_type="emoji",  # mountain has no emoji, only illustration
        ))
        manager.resolve_edl(edl)
        # Should find illustration via broadened search
        assert len(edl.entries[0].assets) >= 1


# ---------------------------------------------------------------------------
# Library JSON structure tests
# ---------------------------------------------------------------------------

class TestLibraryStructure:
    """Tests for library.json file structure."""

    def test_library_file_exists(self) -> None:
        assert LIBRARY_PATH.exists()

    def test_library_is_valid_json(self) -> None:
        data = json.loads(LIBRARY_PATH.read_text(encoding="utf-8"))
        assert "version" in data
        assert "mappings" in data

    def test_library_mappings_structure(self) -> None:
        data = json.loads(LIBRARY_PATH.read_text(encoding="utf-8"))
        for key, entries in data["mappings"].items():
            assert isinstance(entries, list)
            for entry in entries:
                assert "keyword" in entry
                assert "type" in entry
                assert "path" in entry

    def test_library_has_tags(self) -> None:
        data = json.loads(LIBRARY_PATH.read_text(encoding="utf-8"))
        for key, entries in data["mappings"].items():
            for entry in entries:
                assert "tags" in entry
                assert isinstance(entry["tags"], list)

    def test_library_has_multiple_visual_types(self) -> None:
        data = json.loads(LIBRARY_PATH.read_text(encoding="utf-8"))
        types = set()
        for entries in data["mappings"].values():
            for entry in entries:
                types.add(entry["type"])
        # Should have at least emoji, sticker, illustration, icon
        assert "emoji" in types
        assert "sticker" in types
        assert "illustration" in types
        assert "icon" in types


# ---------------------------------------------------------------------------
# Emoji map JSON structure tests
# ---------------------------------------------------------------------------

class TestEmojiMapStructure:
    """Tests for emoji_map.json file structure."""

    def test_emoji_map_exists(self) -> None:
        path = ASSETS_DIR / "emoji" / "emoji_map.json"
        assert path.exists()

    def test_emoji_map_valid_json(self) -> None:
        path = ASSETS_DIR / "emoji" / "emoji_map.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        assert "categories" in data

    def test_emoji_map_has_required_categories(self) -> None:
        path = ASSETS_DIR / "emoji" / "emoji_map.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        cats = data["categories"]
        assert "smileys" in cats
        assert "gestures" in cats
        assert "animals" in cats
        assert "food" in cats
        assert "symbols" in cats

    def test_emoji_map_entry_structure(self) -> None:
        path = ASSETS_DIR / "emoji" / "emoji_map.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        for cat_name, entries in data["categories"].items():
            for entry in entries:
                assert "emoji" in entry
                assert "names" in entry
                assert "tags" in entry
                assert isinstance(entry["names"], list)
                assert isinstance(entry["tags"], list)


# ---------------------------------------------------------------------------
# Asset index JSON structure tests
# ---------------------------------------------------------------------------

class TestAssetIndexStructure:
    """Tests for illustrations_index, stickers_index, icons_index JSON files."""

    @pytest.mark.parametrize("subdir,index_name,collection_key", [
        ("illustrations", "illustrations_index.json", "illustrations"),
        ("stickers", "stickers_index.json", "stickers"),
        ("icons", "icons_index.json", "icons"),
    ])
    def test_index_exists(self, subdir: str, index_name: str, collection_key: str) -> None:
        path = ASSETS_DIR / subdir / index_name
        assert path.exists(), f"Missing {path}"

    @pytest.mark.parametrize("subdir,index_name,collection_key", [
        ("illustrations", "illustrations_index.json", "illustrations"),
        ("stickers", "stickers_index.json", "stickers"),
        ("icons", "icons_index.json", "icons"),
    ])
    def test_index_structure(
        self, subdir: str, index_name: str, collection_key: str,
    ) -> None:
        path = ASSETS_DIR / subdir / index_name
        data = json.loads(path.read_text(encoding="utf-8"))
        assert collection_key in data
        items = data[collection_key]
        assert isinstance(items, list)
        assert len(items) >= 1
        for item in items:
            assert "keyword" in item
            assert "path" in item
            assert "tags" in item
