"""Edit Decision List (EDL) data models for videoSticky.

Defines the data structures that represent visual overlay decisions:
  - EDLEntry: A single overlay event at a specific timestamp.
  - EDL: The full decision list for a video, containing all entries.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from pydantic import BaseModel, Field


class EDLEntry(BaseModel):
    """A single visual overlay entry in the Edit Decision List.

    Attributes:
        timestamp: Start time of the overlay as a timedelta.
        end_timestamp: End time of the overlay as a timedelta.
        keyword: The keyword that triggered this overlay.
        visual_type: Type of visual asset (emoji, icon, illustration, sticker).
        assets: List of asset file paths or identifiers to render.
        layout: Position/alignment on the video frame (e.g. "top-right", "bottom-center").
        animation: Animation style for the overlay (e.g. "fade-in", "bounce", "pop").
        duration_ms: Display duration in milliseconds.
        custom_text: Optional custom text to display alongside the visual.
    """

    timestamp: timedelta
    end_timestamp: timedelta
    keyword: str
    visual_type: str = Field(default="sticker")
    assets: list[str] = Field(default_factory=list)
    layout: str = Field(default="top-right")
    animation: str = Field(default="fade-in")
    duration_ms: int = Field(default=2000)
    custom_text: str | None = Field(default=None)


class EDL(BaseModel):
    """Edit Decision List containing all visual overlay entries for a video.

    Attributes:
        entries: Ordered list of EDL entries.
        video_path: Path to the source video file.
        srt_path: Path to the source SRT subtitle file.
        metadata: Arbitrary metadata about the EDL generation.
    """

    entries: list[EDLEntry] = Field(default_factory=list)
    video_path: str | None = Field(default=None)
    srt_path: str | None = Field(default=None)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def add_entry(self, entry: EDLEntry) -> None:
        """Append an entry and keep the list sorted by timestamp."""
        self.entries.append(entry)
        self.entries.sort(key=lambda e: e.timestamp)

    def get_entries_at(self, time: timedelta) -> list[EDLEntry]:
        """Return all entries active at the given time."""
        return [
            e for e in self.entries
            if e.timestamp <= time <= e.end_timestamp
        ]

    def to_dict(self) -> dict[str, Any]:
        """Serialize EDL to a JSON-friendly dictionary."""
        return self.model_dump(mode="json")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EDL:
        """Deserialize an EDL from a dictionary."""
        return cls.model_validate(data)
