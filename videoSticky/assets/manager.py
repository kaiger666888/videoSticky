"""Asset manager for videoSticky.

Manages the visual asset library, resolves keyword-to-asset mappings,
and ensures asset files are available for the rendering pipeline.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from videoSticky.config import Config
from videoSticky.edl import EDL


class AssetManager:
    """Manages visual assets for the videoSticky pipeline.

    Loads the asset library from library.json, searches configured asset
    directories, and resolves EDL entries to concrete asset file paths.
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self._library: dict[str, Any] = {}
        self._loaded = False

    def _ensure_loaded(self) -> None:
        """Lazily load the asset library on first access."""
        if self._loaded:
            return
        library_path = Path(self.config.assets.library)
        if library_path.exists():
            with library_path.open("r", encoding="utf-8") as fh:
                self._library = json.load(fh)
        self._loaded = True

    def resolve(self, edl: EDL) -> None:
        """Resolve asset references in the EDL to file paths.

        For each EDL entry, looks up matching assets from the library
        based on keyword and visual_type, populating the assets field.

        Args:
            edl: The EDL whose entries need asset resolution.
        """
        self._ensure_loaded()

        for entry in edl.entries:
            candidates = self._lookup(entry.keyword, entry.visual_type)
            if candidates:
                entry.assets = candidates
            else:
                # Try a broader search across all visual types
                candidates = self._lookup(entry.keyword, None)
                if candidates:
                    entry.assets = candidates

    def _lookup(self, keyword: str, visual_type: str | None) -> list[str]:
        """Search the library for assets matching a keyword and visual type.

        Args:
            keyword: The search keyword.
            visual_type: Optional visual type filter (emoji, icon, etc.).

        Returns:
            List of asset file paths.
        """
        results: list[str] = []
        keyword_lower = keyword.lower()

        # Search in library entries
        mappings = self._library.get("mappings", {})
        if keyword_lower in mappings:
            mapping = mappings[keyword_lower]
            if isinstance(mapping, list):
                for item in mapping:
                    if isinstance(item, dict):
                        if visual_type is None or item.get("type") == visual_type:
                            results.append(item.get("path", ""))
                    elif isinstance(item, str):
                        results.append(item)
            elif isinstance(mapping, dict):
                if visual_type is None or mapping.get("type") == visual_type:
                    results.append(mapping.get("path", ""))
            elif isinstance(mapping, str):
                results.append(mapping)

        # Fallback: search file system in configured paths
        if not results:
            results = self._search_filesystem(keyword_lower, visual_type)

        return [r for r in results if r]

    def _search_filesystem(self, keyword: str, visual_type: str | None) -> list[str]:
        """Search asset directories for files matching the keyword.

        Args:
            keyword: Keyword to match against filenames.
            visual_type: Optional visual type to restrict search directory.

        Returns:
            List of matching file paths.
        """
        results: list[str] = []

        for search_path_str in self.config.assets.search_paths:
            search_path = Path(search_path_str)
            if not search_path.exists():
                continue

            # If visual_type is specified, only search in matching subdirectory
            if visual_type:
                type_dir = search_path.parent / visual_type if search_path.name != visual_type else search_path
                if not type_dir.exists():
                    continue
                search_path = type_dir

            for file_path in search_path.rglob("*"):
                if not file_path.is_file():
                    continue
                if keyword in file_path.stem.lower():
                    results.append(str(file_path))

        return results
