"""Asset manager for videoSticky.

Manages the visual asset library, resolves keyword-to-asset mappings,
and provides search/load capabilities for the rendering pipeline.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from videoSticky.config import Config
from videoSticky.edl import EDL, EDLEntry


@dataclass
class AssetRef:
    """Reference to a visual asset in the library.

    Attributes:
        keyword: The keyword that maps to this asset.
        visual_type: Type of visual (emoji/illustration/sticker/meme/text_box/icon).
        path: File path or emoji unicode character.
        source: Where the asset comes from (library/custom/emoji).
        metadata: Extra information (size, format, etc.).
    """

    keyword: str
    visual_type: str
    path: str
    source: str = "library"
    metadata: dict[str, Any] = field(default_factory=dict)


# Synonym / near-synonym mappings for fuzzy keyword matching
_SYNONYMS: dict[str, list[str]] = {
    "love": ["heart", "affection", "adore", "like", "romance", "amor"],
    "happy": ["joy", "glad", "cheerful", "delighted", "pleased", "smile", "laugh"],
    "sad": ["unhappy", "sorrow", "grief", "down", "depressed", "cry", "tear"],
    "angry": ["mad", "furious", "rage", "annoyed", "irritated"],
    "fear": ["scared", "afraid", "terrified", "horror", "frightened"],
    "fire": ["flame", "burn", "blaze", "hot", "heat"],
    "star": ["starlight", "stellar", "bright", "shine", "sparkle"],
    "music": ["song", "melody", "tune", "audio", "sound", "sing"],
    "rain": ["storm", "drizzle", "shower", "downpour"],
    "sun": ["sunshine", "sunny", "daylight", "dawn"],
    "moon": ["night", "lunar", "crescent", "midnight"],
    "cat": ["kitty", "kitten", "feline", "meow"],
    "dog": ["puppy", "hound", "canine", "woof"],
    "food": ["eat", "meal", "dish", "cuisine", "cook"],
    "coffee": ["caffeine", "espresso", "latte", "cappuccino"],
    "money": ["cash", "dollar", "coin", "wealth", "rich", "pay"],
    "time": ["clock", "hour", "minute", "second", "watch"],
    "work": ["job", "task", "office", "business", "labor"],
    "good": ["great", "excellent", "nice", "fine", "wonderful", "awesome"],
    "bad": ["terrible", "awful", "poor", "horrible", "worst"],
    "cool": ["awesome", "amazing", "neat", "sweet", "rad"],
    "think": ["idea", "thought", "consider", "ponder", "brain", "mind"],
    "laugh": ["funny", "hilarious", "lol", "haha", "comedy", "joke"],
    "celebrate": ["party", "congrats", "cheers", "congratulations", "yay"],
    "sleep": ["tired", "zzz", "nap", "rest", "drowsy", "yawn"],
    "run": ["sprint", "jog", "race", "dash", "marathon"],
    "code": ["programming", "developer", "software", "coding", "hack"],
    "rocket": ["launch", "space", "boost", "fly", "launch"],
    "error": ["bug", "fail", "mistake", "fault", "crash"],
    "success": ["win", "victory", "achieve", "champion", "trophy"],
    "mountain": ["peak", "summit", "hill", "cliff", "alpine"],
    "ocean": ["sea", "wave", "water", "beach", "marine"],
    "forest": ["tree", "wood", "jungle", "grove", "nature"],
    "city": ["urban", "downtown", "metropolis", "skyline", "building"],
    "sunset": ["dusk", "evening", "twilight", "sundown"],
    "flower": ["bloom", "rose", "petal", "blossom", "garden"],
    "lightning": ["thunder", "bolt", "electric", "storm"],
    "snow": ["winter", "ice", "frost", "cold", "freeze", "blizzard"],
    "earth": ["globe", "world", "planet", "nature"],
    "ghost": ["spooky", "boo", "phantom", "spirit", "haunt"],
}


class AssetManager:
    """Manages visual assets for the videoSticky pipeline.

    Loads the asset library from library.json, searches configured asset
    directories, and resolves keywords to concrete asset references.

    Supports two construction modes:
      - New API: AssetManager(library_path=..., search_dirs=...)
      - Legacy:  AssetManager(config=Config(...))
    """

    def __init__(
        self,
        library_path: str | Path | None = None,
        search_dirs: list[str] | None = None,
        *,
        config: Config | None = None,
    ) -> None:
        # Resolve paths
        if config is not None:
            self._library_path = Path(config.assets.library)
            self._search_dirs = [Path(p) for p in config.assets.search_paths]
        else:
            if library_path is None:
                library_path = Path(__file__).parent / "library.json"
            self._library_path = Path(library_path)
            if search_dirs is None:
                base = self._library_path.parent
                self._search_dirs = [
                    base / "emoji",
                    base / "icons",
                    base / "illustrations",
                    base / "stickers",
                ]
            else:
                self._search_dirs = [Path(p) for p in search_dirs]

        self._library: dict[str, Any] = {}
        self._emoji_map: dict[str, Any] = {}
        self._illustrations_index: dict[str, Any] = {}
        self._stickers_index: dict[str, Any] = {}
        self._icons_index: dict[str, Any] = {}
        self._loaded = False

    # ------------------------------------------------------------------
    # Lazy loading
    # ------------------------------------------------------------------

    def _ensure_loaded(self) -> None:
        """Lazily load all asset data on first access."""
        if self._loaded:
            return

        # Load main library
        if self._library_path.exists():
            with self._library_path.open("r", encoding="utf-8") as fh:
                self._library = json.load(fh)

        # Load emoji map
        emoji_path = self._library_path.parent / "emoji" / "emoji_map.json"
        if emoji_path.exists():
            with emoji_path.open("r", encoding="utf-8") as fh:
                self._emoji_map = json.load(fh)

        # Load illustrations index
        ill_path = self._library_path.parent / "illustrations" / "illustrations_index.json"
        if ill_path.exists():
            with ill_path.open("r", encoding="utf-8") as fh:
                self._illustrations_index = json.load(fh)

        # Load stickers index
        stk_path = self._library_path.parent / "stickers" / "stickers_index.json"
        if stk_path.exists():
            with stk_path.open("r", encoding="utf-8") as fh:
                self._stickers_index = json.load(fh)

        # Load icons index
        ico_path = self._library_path.parent / "icons" / "icons_index.json"
        if ico_path.exists():
            with ico_path.open("r", encoding="utf-8") as fh:
                self._icons_index = json.load(fh)

        self._loaded = True

    def reload(self) -> None:
        """Force reload all asset data from disk."""
        self._loaded = False
        self._ensure_loaded()

    # ------------------------------------------------------------------
    # Public API — new interface
    # ------------------------------------------------------------------

    def resolve(self, keyword: str, visual_type: str) -> list[AssetRef]:
        """Resolve a keyword and visual type to a list of asset references.

        Searches the library by exact keyword match first, then by tags
        and synonyms for fuzzy matching.

        Args:
            keyword: The search keyword.
            visual_type: Desired visual type (emoji/illustration/sticker/meme/text_box/icon).

        Returns:
            List of matching AssetRef objects, sorted by relevance.
        """
        self._ensure_loaded()
        results: list[AssetRef] = []
        seen_paths: set[str] = set()
        keyword_lower = keyword.lower().strip()

        # 1. Exact keyword match in library mappings
        mappings = self._library.get("mappings", {})
        if keyword_lower in mappings:
            for item in mappings[keyword_lower]:
                ref = self._item_to_assetref(item, keyword_lower)
                if ref and ref.visual_type == visual_type and ref.path not in seen_paths:
                    results.append(ref)
                    seen_paths.add(ref.path)

        # 2. If emoji type, search emoji_map
        if visual_type == "emoji" and not results:
            emoji_ref = self._find_emoji(keyword_lower)
            if emoji_ref and emoji_ref.path not in seen_paths:
                results.append(emoji_ref)
                seen_paths.add(emoji_ref.path)

        # 3. Tag-based fuzzy match
        if not results:
            tag_results = self._search_by_tags(keyword_lower, visual_type)
            for ref in tag_results:
                if ref.path not in seen_paths:
                    results.append(ref)
                    seen_paths.add(ref.path)

        # 4. Synonym-based match
        if not results:
            synonym_results = self._search_by_synonyms(keyword_lower, visual_type)
            for ref in synonym_results:
                if ref.path not in seen_paths:
                    results.append(ref)
                    seen_paths.add(ref.path)

        return results

    def resolve_all(
        self, edl_entries: list[EDLEntry],
    ) -> dict[str, list[AssetRef]]:
        """Resolve assets for a batch of EDL entries.

        Args:
            edl_entries: List of EDLEntry objects to resolve assets for.

        Returns:
            Dict mapping entry index (as str) to list of AssetRef objects.
        """
        self._ensure_loaded()
        result: dict[str, list[AssetRef]] = {}
        for idx, entry in enumerate(edl_entries):
            key = str(idx)
            assets = self.resolve(entry.keyword, entry.visual_type)
            if not assets:
                # Broader search: any visual type
                for vtype in ("emoji", "sticker", "illustration", "icon", "meme"):
                    assets = self.resolve(entry.keyword, vtype)
                    if assets:
                        break
            result[key] = assets
        return result

    def load(self, asset_ref: AssetRef) -> bytes:
        """Load an asset into memory.

        For file-based assets, reads the file bytes.
        For emoji unicode characters, returns the UTF-8 encoded string.

        Args:
            asset_ref: The asset reference to load.

        Returns:
            File contents as bytes, or UTF-8 encoded emoji character.

        Raises:
            FileNotFoundError: If the asset file does not exist.
        """
        path = asset_ref.path

        # Unicode emoji — return encoded string
        if asset_ref.source == "emoji" and len(path) <= 8:
            return path.encode("utf-8")

        # File-based asset
        file_path = Path(path)
        if not file_path.is_absolute():
            file_path = self._library_path.parent / file_path

        if not file_path.exists():
            raise FileNotFoundError(f"Asset file not found: {file_path}")

        return file_path.read_bytes()

    def search(self, query: str, limit: int = 10) -> list[AssetRef]:
        """Fuzzy search the asset library for matching assets.

        Combines exact keyword match, tag match, synonym match, and
        filename similarity to find relevant assets across all types.

        Args:
            query: Search query string.
            limit: Maximum number of results to return.

        Returns:
            List of AssetRef objects sorted by relevance score.
        """
        self._ensure_loaded()
        query_lower = query.lower().strip()
        scored: list[tuple[float, AssetRef]] = []
        seen_paths: set[str] = set()

        # 1. Exact keyword match (highest score)
        mappings = self._library.get("mappings", {})
        if query_lower in mappings:
            for item in mappings[query_lower]:
                ref = self._item_to_assetref(item, query_lower)
                if ref and ref.path not in seen_paths:
                    scored.append((1.0, ref))
                    seen_paths.add(ref.path)

        # 2. Emoji search
        emoji_ref = self._find_emoji(query_lower)
        if emoji_ref and emoji_ref.path not in seen_paths:
            scored.append((0.95, emoji_ref))
            seen_paths.add(emoji_ref.path)

        # 3. Tag match across all library entries
        for kw, items in mappings.items():
            for item in items:
                if not isinstance(item, dict):
                    continue
                tags = [t.lower() for t in item.get("tags", [])]
                if query_lower in tags:
                    ref = self._item_to_assetref(item, kw)
                    if ref and ref.path not in seen_paths:
                        scored.append((0.8, ref))
                        seen_paths.add(ref.path)

        # 4. Synonym match
        synonyms = _SYNONYMS.get(query_lower, [])
        for syn in synonyms:
            if syn in mappings:
                for item in mappings[syn]:
                    ref = self._item_to_assetref(item, syn)
                    if ref and ref.path not in seen_paths:
                        scored.append((0.6, ref))
                        seen_paths.add(ref.path)

        # 5. Reverse synonym: check if query is a synonym of some keyword
        for kw, syns in _SYNONYMS.items():
            if query_lower in syns and kw in mappings:
                for item in mappings[kw]:
                    ref = self._item_to_assetref(item, kw)
                    if ref and ref.path not in seen_paths:
                        scored.append((0.6, ref))
                        seen_paths.add(ref.path)

        # 6. Filename similarity match using SequenceMatcher
        for kw, items in mappings.items():
            sim = SequenceMatcher(None, query_lower, kw).ratio()
            if sim >= 0.6:
                for item in items:
                    ref = self._item_to_assetref(item, kw)
                    if ref and ref.path not in seen_paths:
                        scored.append((sim * 0.5, ref))
                        seen_paths.add(ref.path)

        # Sort by score descending
        scored.sort(key=lambda x: x[0], reverse=True)
        return [ref for _, ref in scored[:limit]]

    def add_asset(
        self, keyword: str, asset_path: str, visual_type: str,
        tags: list[str] | None = None, metadata: dict | None = None,
    ) -> AssetRef:
        """Dynamically add a new asset to the library.

        The asset is added to the in-memory library and optionally persisted.

        Args:
            keyword: Keyword to associate with this asset.
            asset_path: File path or emoji unicode for the asset.
            visual_type: Visual type (emoji/illustration/sticker/meme/text_box/icon).
            tags: Optional list of tags for search.
            metadata: Optional metadata dict.

        Returns:
            The created AssetRef.
        """
        self._ensure_loaded()
        keyword_lower = keyword.lower().strip()

        entry = {
            "keyword": keyword_lower,
            "type": visual_type,
            "path": asset_path,
            "tags": tags or [],
            "metadata": metadata or {},
        }

        mappings = self._library.setdefault("mappings", {})
        if keyword_lower not in mappings:
            mappings[keyword_lower] = []
        mappings[keyword_lower].append(entry)

        return AssetRef(
            keyword=keyword_lower,
            visual_type=visual_type,
            path=asset_path,
            source="custom",
            metadata=metadata or {},
        )

    # ------------------------------------------------------------------
    # Legacy API — backward compatibility
    # ------------------------------------------------------------------

    def resolve_edl(self, edl: EDL) -> None:
        """Resolve asset references in an EDL to file paths (legacy API).

        For each EDL entry, looks up matching assets from the library
        based on keyword and visual_type, populating the assets field.

        Args:
            edl: The EDL whose entries need asset resolution.
        """
        self._ensure_loaded()

        for entry in edl.entries:
            refs = self.resolve(entry.keyword, entry.visual_type)
            if refs:
                entry.assets = [r.path for r in refs]
            else:
                # Broader search across all visual types
                for vtype in ("emoji", "sticker", "illustration", "icon", "meme"):
                    refs = self.resolve(entry.keyword, vtype)
                    if refs:
                        entry.assets = [r.path for r in refs]
                        break

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _item_to_assetref(
        self, item: Any, keyword: str,
    ) -> AssetRef | None:
        """Convert a library item dict to an AssetRef."""
        if isinstance(item, dict):
            return AssetRef(
                keyword=item.get("keyword", keyword),
                visual_type=item.get("type", "sticker"),
                path=item.get("path", ""),
                source="library",
                metadata=item.get("metadata", {}),
            )
        if isinstance(item, str):
            return AssetRef(
                keyword=keyword,
                visual_type="sticker",
                path=item,
                source="library",
            )
        return None

    def _find_emoji(self, keyword: str) -> AssetRef | None:
        """Search the emoji map for a keyword match.

        Searches by keyword name and by tags.
        """
        categories = self._emoji_map.get("categories", {})
        for _cat_name, entries in categories.items():
            if isinstance(entries, list):
                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    names = [n.lower() for n in entry.get("names", [])]
                    tags = [t.lower() for t in entry.get("tags", [])]
                    if keyword in names or keyword in tags:
                        return AssetRef(
                            keyword=keyword,
                            visual_type="emoji",
                            path=entry.get("emoji", ""),
                            source="emoji",
                            metadata={
                                "names": entry.get("names", []),
                                "category": _cat_name,
                            },
                        )
        return None

    def _search_by_tags(
        self, keyword: str, visual_type: str,
    ) -> list[AssetRef]:
        """Search library entries by tag matching."""
        results: list[AssetRef] = []
        mappings = self._library.get("mappings", {})

        for kw, items in mappings.items():
            for item in items:
                if not isinstance(item, dict):
                    continue
                if item.get("type") != visual_type:
                    continue
                tags = [t.lower() for t in item.get("tags", [])]
                if keyword in tags:
                    ref = self._item_to_assetref(item, kw)
                    if ref:
                        results.append(ref)

        return results

    def _search_by_synonyms(
        self, keyword: str, visual_type: str,
    ) -> list[AssetRef]:
        """Search using synonym/near-synonym mappings."""
        results: list[AssetRef] = []
        synonyms = _SYNONYMS.get(keyword, [])
        mappings = self._library.get("mappings", {})

        for syn in synonyms:
            if syn in mappings:
                for item in mappings[syn]:
                    ref = self._item_to_assetref(item, syn)
                    if ref and ref.visual_type == visual_type:
                        results.append(ref)

        # Reverse: check if keyword is a synonym of another keyword
        for kw, syns in _SYNONYMS.items():
            if keyword in syns and kw in mappings:
                for item in mappings[kw]:
                    ref = self._item_to_assetref(item, kw)
                    if ref and ref.visual_type == visual_type:
                        results.append(ref)

        return results
