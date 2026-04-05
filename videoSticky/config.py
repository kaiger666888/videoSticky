"""Configuration management for videoSticky.

Supports layered configuration with the following priority (lowest to highest):
  1. Global config: ~/.videoSticky/config.yaml
  2. Project config: .videoSticky.yaml (in current working directory)
  3. CLI arguments (passed through Click options)
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class KeywordConfig(BaseModel):
    """Configuration for keyword extraction."""

    min_length: int = Field(default=2, description="Minimum keyword character length")
    max_per_entry: int = Field(default=3, description="Maximum keywords per subtitle entry")
    ignore_list: list[str] = Field(default_factory=list, description="Words to ignore")


class ResolutionConfig(BaseModel):
    """Video resolution settings."""

    width: int = Field(default=1920)
    height: int = Field(default=1080)


class StickerSizeConfig(BaseModel):
    """Sticker overlay size."""

    width: int = Field(default=120)
    height: int = Field(default=120)


class RenderingConfig(BaseModel):
    """Configuration for video rendering."""

    default_duration_ms: int = Field(default=2000)
    max_stickers_per_frame: int = Field(default=3)
    resolution: ResolutionConfig = Field(default_factory=ResolutionConfig)
    sticker_size: StickerSizeConfig = Field(default_factory=StickerSizeConfig)


class AssetConfig(BaseModel):
    """Configuration for asset management."""

    library: str = Field(default="./assets/library.json")
    search_paths: list[str] = Field(
        default_factory=lambda: [
            "./assets/emoji",
            "./assets/icons",
            "./assets/illustrations",
            "./assets/stickers",
        ]
    )


class PreviewConfig(BaseModel):
    """Configuration for the preview server."""

    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8765)


class Config(BaseModel):
    """Top-level videoSticky configuration."""

    video_path: str | None = Field(default=None)
    srt_path: str | None = Field(default=None)
    output_dir: str = Field(default="./output")
    keywords: KeywordConfig = Field(default_factory=KeywordConfig)
    assets: AssetConfig = Field(default_factory=AssetConfig)
    rendering: RenderingConfig = Field(default_factory=RenderingConfig)
    preview: PreviewConfig = Field(default_factory=PreviewConfig)

    @staticmethod
    def _load_yaml(path: Path) -> dict[str, Any]:
        """Load a YAML file and return its contents as a dict."""
        if not path.exists():
            return {}
        with path.open("r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
        """Recursively merge override into base, returning a new dict."""
        merged = copy.deepcopy(base)
        for key, value in override.items():
            if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
                merged[key] = Config._deep_merge(merged[key], value)
            else:
                merged[key] = copy.deepcopy(value)
        return merged

    @classmethod
    def load(cls, config_file: Path | None = None) -> Config:
        """Load configuration with layered priority.

        Priority (lowest → highest):
          1. Global config: ~/.videoSticky/config.yaml
          2. Project config: <cwd>/.videoSticky.yaml
          3. Explicit config file (from --config CLI flag)
        """
        global_path = Path.home() / ".videoSticky" / "config.yaml"
        project_path = Path.cwd() / ".videoSticky.yaml"

        merged: dict[str, Any] = {}

        # Layer 1: global config
        global_data = cls._load_yaml(global_path)
        if global_data:
            merged = cls._deep_merge(merged, global_data)

        # Layer 2: project config
        project_data = cls._load_yaml(project_path)
        if project_data:
            merged = cls._deep_merge(merged, project_data)

        # Layer 3: explicit config file
        if config_file is not None:
            explicit_data = cls._load_yaml(config_file)
            if explicit_data:
                merged = cls._deep_merge(merged, explicit_data)

        return cls(**merged)
