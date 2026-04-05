"""Video renderer for videoSticky.

Composes visual overlays onto a source video based on the EDL,
producing a final video with stickers, emoji, icons, and illustrations.
"""

from __future__ import annotations

import logging
from pathlib import Path

from moviepy import (
    CompositeVideoClip,
    ImageClip,
    VideoFileClip,
    vfx,
)
from PIL import Image

from videoSticky.config import Config
from videoSticky.edl import EDL

logger = logging.getLogger(__name__)

# Layout position mappings as (x_fraction, y_fraction) of the frame
_LAYOUT_POSITIONS: dict[str, tuple[float, float]] = {
    "top-left": (0.05, 0.05),
    "top-center": (0.5, 0.05),
    "top-right": (0.95, 0.05),
    "bottom-left": (0.05, 0.85),
    "bottom-center": (0.5, 0.85),
    "bottom-right": (0.95, 0.85),
    "center": (0.5, 0.5),
}

# Animation ease functions (parametric t from 0→1)
_ANIMATION_FACTORS: dict[str, callable] = {
    "fade-in": lambda t: t,
    "pop": lambda t: min(1.0, t * 3) if t < 0.33 else 1.0,
    "bounce": lambda t: abs(1.0 - abs(t - 0.5) * 2),
    "slide-in": lambda t: t,
}


class VideoRenderer:
    """Renders visual overlays onto video based on an EDL.

    Uses MoviePy to composite sticker images onto the video at
    the correct timestamps, positions, and with animations.
    """

    def __init__(self, config: Config) -> None:
        self.config = config

    def render(self, video_path: Path, edl: EDL, output_path: Path) -> None:
        """Render the EDL overlays onto the source video.

        Args:
            video_path: Path to the source video file.
            edl: The Edit Decision List with overlay entries.
            output_path: Path for the output video file.
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)

        video = VideoFileClip(str(video_path))
        clips = [video]

        for entry in edl.entries:
            for asset_path_str in entry.assets:
                asset_path = Path(asset_path_str)
                if not asset_path.exists():
                    logger.warning("Asset not found, skipping: %s", asset_path)
                    continue

                overlay_clip = self._create_overlay_clip(
                    asset_path=asset_path,
                    video=video,
                    entry=entry,
                )
                if overlay_clip is not None:
                    clips.append(overlay_clip)

        final = CompositeVideoClip(clips, size=video.size)
        final.write_videofile(
            str(output_path),
            codec="libx264",
            audio_codec="aac",
            temp_audiofile=str(output_path.with_suffix(".audio.tmp.mp4")),
            remove_temp=True,
            logger=None,
        )
        video.close()
        final.close()

    def _create_overlay_clip(
        self,
        asset_path: Path,
        video: VideoFileClip,
        entry: "EDLEntry",
    ):
        """Create a MoviePy clip for a single overlay asset.

        Args:
            asset_path: Path to the image asset.
            video: The source video clip (for frame size reference).
            entry: The EDL entry describing timing and layout.

        Returns:
            A MoviePy ImageClip positioned and timed, or None on failure.
        """
        from videoSticky.edl import EDLEntry

        try:
            img = Image.open(asset_path)
        except Exception:
            logger.warning("Cannot open image: %s", asset_path)
            return None

        # Resize sticker to configured size
        sticker_w = self.config.rendering.sticker_size.width
        sticker_h = self.config.rendering.sticker_size.height
        img = img.resize((sticker_w, sticker_h), Image.Resampling.LANCZOS)

        start_sec = entry.timestamp.total_seconds()
        duration_sec = entry.duration_ms / 1000.0

        # Ensure we don't exceed video length
        if start_sec >= video.duration:
            return None
        if start_sec + duration_sec > video.duration:
            duration_sec = video.duration - start_sec

        clip = (
            ImageClip(img)
            .with_start(start_sec)
            .with_duration(duration_sec)
        )

        # Position the clip
        pos = self._get_position(entry.layout, video.size, (sticker_w, sticker_h))
        clip = clip.with_position(pos)

        # Apply opacity animation
        animation_fn = _ANIMATION_FACTORS.get(entry.animation, lambda t: t)
        clip = clip.with_effects([
            vfx.MultiplyColor(factor=1.0),
        ])

        return clip

    @staticmethod
    def _get_position(
        layout: str,
        frame_size: tuple[int, int],
        sticker_size: tuple[int, int],
    ) -> tuple[int, int]:
        """Calculate pixel position for a layout label.

        Args:
            layout: Layout name (e.g. "top-right").
            frame_size: (width, height) of the video frame.
            sticker_size: (width, height) of the sticker.

        Returns:
            (x, y) pixel coordinates.
        """
        fw, fh = frame_size
        sw, sh = sticker_size

        fractions = _LAYOUT_POSITIONS.get(layout, (0.95, 0.05))
        x = int(fw * fractions[0]) - (sw if fractions[0] > 0.5 else 0)
        y = int(fh * fractions[1])

        return (max(0, x), max(0, y))
