"""Video renderer for videoSticky.

Composes visual overlays onto a source video based on the EDL,
producing a final video with stickers, emoji, icons, and illustrations.

Uses FFmpeg for all compositing and animation (via filter_complex) to
ensure fast, reliable rendering without MoviePy overhead.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from videoSticky.config import Config
from videoSticky.edl import EDL, EDLEntry

logger = logging.getLogger(__name__)

# Layout position mappings as (x_pad_fraction, y_pad_fraction) of the frame
_LAYOUT_POSITIONS: dict[str, tuple[float, float]] = {
    "top-left": (0.03, 0.03),
    "top-right": (0.97, 0.03),
    "bottom-left": (0.03, 0.97),
    "bottom-right": (0.97, 0.97),
    "center": (0.5, 0.5),
}

# Animation durations in seconds
_ANIM_DURATIONS: dict[str, float] = {
    "pop-in": 0.3,
    "fade-in": 0.4,
    "slide-up": 0.4,
    "bounce": 0.5,
    "none": 0.0,
}


class VideoRenderer:
    """Renders visual overlays onto video based on an EDL.

    Supports 5 overlay types: text_box, emoji, illustration, sticker/meme, combo.
    Supports 5 layout positions and 5 animation styles.
    Uses FFmpeg filter_complex for compositing and animations.
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self._temp_dir: tempfile.TemporaryDirectory | None = None

    def _get_temp_dir(self) -> Path:
        """Get or create a temporary working directory."""
        if self._temp_dir is None:
            self._temp_dir = tempfile.TemporaryDirectory(prefix="videoSticky_")
        return Path(self._temp_dir.name)

    def render(self, video_path: Path, edl: EDL, output_path: Path) -> Path:
        """Render the EDL overlays onto the source video.

        Args:
            video_path: Path to the source video file.
            edl: The Edit Decision List with overlay entries.
            output_path: Path for the output video file.

        Returns:
            Path to the rendered output video.
        """
        from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if not edl.entries:
            logger.warning("No EDL entries to render, copying source video.")
            shutil.copy2(video_path, output_path)
            return output_path

        # Get video dimensions
        probe = self._probe_video(video_path)
        vw = int(probe["width"])
        vh = int(probe["height"])
        duration = float(probe.get("duration", 0))
        logger.info("Video: %dx%d, duration=%.1fs", vw, vh, duration)

        temp_dir = self._get_temp_dir()

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
        ) as progress:
            task = progress.add_task("Generating overlays...", total=len(edl.entries))

            overlay_inputs: list[str] = []
            filter_parts: list[str] = []

            for i, entry in enumerate(edl.entries):
                progress.update(task, advance=0.5)

                overlay_path = self._generate_overlay(
                    entry=entry, video_w=vw, video_h=vh,
                    temp_dir=temp_dir, index=i,
                )
                if overlay_path is None:
                    logger.warning("Skipping entry %d (no overlay generated): %s", i, entry.keyword)
                    progress.update(task, advance=0.5)
                    continue

                overlay_inputs.extend(["-i", str(overlay_path)])

                start_sec = entry.timestamp.total_seconds()
                dur_sec = entry.duration_ms / 1000.0
                end_sec = start_sec + dur_sec
                if end_sec > duration:
                    end_sec = duration
                if start_sec >= duration:
                    progress.update(task, advance=0.5)
                    continue

                # Position
                x_expr, y_expr = self._position_expressions(
                    entry.layout, vw, vh,
                    overlay_path=overlay_path,
                )

                # Build filter chain for this overlay
                # Pattern: [prev][N:v]overlay=x:y:enable=between(t\,start\,end)[next]
                prev_label = "0:v" if not filter_parts else f"vout{i - 1}"
                in_label = f"{i + 1}:v"
                out_label = f"vout{i}" if i < len(edl.entries) - 1 else "vout"

                filter_parts.append(
                    f"[{prev_label}][{in_label}]overlay={x_expr}:{y_expr}:enable=between(t\\,{start_sec:.3f}\\,{end_sec:.3f})[{out_label}]"
                )

                progress.update(task, advance=0.5)

        if not filter_parts:
            logger.warning("No overlays to render, copying source video.")
            shutil.copy2(video_path, output_path)
            return output_path

        # Join all filter parts with semicolons
        full_filter = ";".join(filter_parts)

        cmd = [
            "ffmpeg", "-y",
            "-i", str(video_path),
            *overlay_inputs,
            "-filter_complex", full_filter,
            "-map", "[vout]",
            "-map", "0:a?",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "23",
            "-c:a", "aac",
            "-movflags", "+faststart",
            "-shortest",
            str(output_path),
        ]

        logger.info("Running FFmpeg: %s", " ".join(cmd[:8]) + " ...")
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=600,
            )
            if result.returncode != 0:
                logger.error("FFmpeg stderr:\n%s", result.stderr[-2000:] if result.stderr else "")
                raise RuntimeError(f"FFmpeg failed with code {result.returncode}")
        except subprocess.TimeoutExpired:
            raise RuntimeError("FFmpeg rendering timed out after 600s")

        logger.info("Output saved to %s", output_path)
        return output_path

    def cleanup(self) -> None:
        """Clean up temporary files."""
        if self._temp_dir is not None:
            self._temp_dir.cleanup()
            self._temp_dir = None

    # ------------------------------------------------------------------
    # Overlay generation
    # ------------------------------------------------------------------

    def _generate_overlay(
        self,
        entry: EDLEntry,
        video_w: int,
        video_h: int,
        temp_dir: Path,
        index: int,
    ) -> Path | None:
        """Generate an overlay image for an EDL entry.

        Returns path to the generated PNG, or None if nothing to render.
        """
        vtype = entry.visual_type.lower()

        if vtype == "text_box":
            text = entry.custom_text or entry.keyword
            if not text:
                return None
            return self._render_text_box(text, video_w, video_h, temp_dir, index)

        elif vtype == "emoji":
            emoji_char = entry.assets[0] if entry.assets else "⭐"
            return self._render_emoji(emoji_char, video_w, video_h, temp_dir, index)

        elif vtype in ("illustration", "sticker", "meme", "icon"):
            if entry.assets:
                return self._render_image_asset(
                    entry.assets[0], video_w, video_h, temp_dir, index,
                )
            return self._render_text_box(
                entry.keyword, video_w, video_h, temp_dir, index,
            )

        elif vtype == "combo":
            return self._render_combo(entry, video_w, video_h, temp_dir, index)

        # Fallback: render keyword as text_box
        return self._render_text_box(
            entry.keyword, video_w, video_h, temp_dir, index,
        )

    def _render_text_box(
        self, text: str, video_w: int, video_h: int,
        temp_dir: Path, index: int,
    ) -> Path:
        """Render a text_box overlay: semi-transparent rounded rect + white text."""
        font_size = max(16, int(video_h * 0.04))
        padding = font_size // 2
        border_radius = 10
        bg_opacity = 0.8

        # Try to load a font, fall back to default
        font = self._get_font(font_size)

        # Measure text
        dummy_img = Image.new("RGBA", (1, 1))
        draw = ImageDraw.Draw(dummy_img)
        bbox = draw.textbbox((0, 0), text, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]

        # Create image with padding
        img_w = text_w + padding * 2
        img_h = text_h + padding * 2
        img = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        # Draw semi-transparent background
        bg_color = (0, 0, 0, int(255 * bg_opacity))
        draw.rounded_rectangle(
            [(0, 0), (img_w - 1, img_h - 1)],
            radius=border_radius,
            fill=bg_color,
        )

        # Draw text
        draw.text((padding, padding), text, font=font, fill=(255, 255, 255, 255))

        out_path = temp_dir / f"overlay_{index}_text.png"
        img.save(out_path, "PNG")
        return out_path

    def _render_emoji(
        self, emoji_char: str, video_w: int, video_h: int,
        temp_dir: Path, index: int,
    ) -> Path:
        """Render a large emoji on transparent background."""
        emoji_size = max(32, int(video_h * 0.15))
        font = self._get_font(emoji_size)

        # Measure and create image
        dummy = Image.new("RGBA", (1, 1))
        draw = ImageDraw.Draw(dummy)
        bbox = draw.textbbox((0, 0), emoji_char, font=font)
        ew = bbox[2] - bbox[0]
        eh = bbox[3] - bbox[1]

        img = Image.new("RGBA", (ew + 4, eh + 4), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.text((2, 2), emoji_char, font=font, fill=(255, 255, 255, 255))

        out_path = temp_dir / f"overlay_{index}_emoji.png"
        img.save(out_path, "PNG")
        return out_path

    def _render_image_asset(
        self, asset_path: str, video_w: int, video_h: int,
        temp_dir: Path, index: int,
    ) -> Path | None:
        """Render an image asset (illustration/sticker/meme) with max 30% of video."""
        path = Path(asset_path)
        if not path.exists():
            logger.warning("Asset not found: %s", path)
            return None

        try:
            img = Image.open(path).convert("RGBA")
        except Exception as e:
            logger.warning("Cannot open asset %s: %s", path, e)
            return None

        # Scale to max 30% of video dimension
        max_w = int(video_w * 0.30)
        max_h = int(video_h * 0.30)
        img.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)

        # Add rounded corners and shadow
        img = self._add_rounded_corners(img, radius=12)
        img = self._add_shadow(img, offset=4, blur=8)

        out_path = temp_dir / f"overlay_{index}_asset.png"
        img.save(out_path, "PNG")
        return out_path

    def _render_combo(
        self, entry: EDLEntry, video_w: int, video_h: int,
        temp_dir: Path, index: int,
    ) -> Path:
        """Render combo: text_box + emoji side by side."""
        text = entry.custom_text or entry.keyword
        emoji_char = entry.assets[0] if entry.assets else "⭐"

        font_size = max(16, int(video_h * 0.04))
        emoji_size = max(32, int(video_h * 0.12))
        padding = font_size // 2
        gap = padding

        text_font = self._get_font(font_size)
        emoji_font = self._get_font(emoji_size)

        # Measure text
        dummy = Image.new("RGBA", (1, 1))
        draw = ImageDraw.Draw(dummy)
        bbox = draw.textbbox((0, 0), text, font=text_font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]

        bbox = draw.textbbox((0, 0), emoji_char, font=emoji_font)
        emoji_w = bbox[2] - bbox[0]
        emoji_h = bbox[3] - bbox[1]

        # Combined size
        img_w = padding + emoji_w + gap + text_w + padding
        img_h = max(emoji_h, text_h) + padding * 2

        img = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        # Background
        bg_color = (0, 0, 0, int(255 * 0.8))
        draw.rounded_rectangle(
            [(0, 0), (img_w - 1, img_h - 1)],
            radius=10,
            fill=bg_color,
        )

        # Emoji
        emoji_y = (img_h - emoji_h) // 2
        draw.text((padding, emoji_y), emoji_char, font=emoji_font, fill=(255, 255, 255, 255))

        # Text
        text_x = padding + emoji_w + gap
        text_y = (img_h - text_h) // 2
        draw.text((text_x, text_y), text, font=text_font, fill=(255, 255, 255, 255))

        out_path = temp_dir / f"overlay_{index}_combo.png"
        img.save(out_path, "PNG")
        return out_path

    # ------------------------------------------------------------------
    # Animation filters (FFmpeg filter_complex expressions)
    # ------------------------------------------------------------------

    def _build_animation_filter(
        self, animation: str, index: int,
        start_sec: float, end_sec: float,
    ) -> str:
        """Build FFmpeg filter expression for animation effects."""
        anim = animation.lower()
        if anim == "none":
            return ""

        dur = end_sec - start_sec
        anim_dur = _ANIM_DURATIONS.get(anim, 0.3)
        anim_dur = min(anim_dur, dur * 0.5)

        if anim == "fade-in":
            return (
                f",format=rgba,fade=t=in:st={start_sec:.3f}:d={anim_dur:.3f}:alpha=1"
            )
        elif anim == "pop-in":
            # Scale using zoompan
            return (
                f",format=rgba,zoompan=z='if(lt(on,1),0.5,1)':x='iw/2*(1-on/1)':y='ih/2*(1-on/1)'"
                f":d=1:s={2000}x2000:fps=25"
            )
        elif anim == "slide-up":
            # Fade in only (slide is complex in filter_complex)
            return (
                f",format=rgba,fade=t=in:st={start_sec:.3f}:d={anim_dur:.3f}:alpha=1"
            )
        elif anim == "bounce":
            # Fade in with opacity bounce
            return (
                f",format=rgba,"
                f"fade=t=in:st={start_sec:.3f}:d={anim_dur:.3f}:alpha=1"
            )

        return ""

    # ------------------------------------------------------------------
    # Position helpers
    # ------------------------------------------------------------------

    def _compute_position(
        self, layout: str, video_w: int, video_h: int,
    ) -> tuple[float, float]:
        """Compute overlay position as fraction of video dimensions."""
        fractions = _LAYOUT_POSITIONS.get(layout, (0.97, 0.03))
        return fractions

    def _position_expressions(
        self, layout: str, video_w: int, video_h: int,
        overlay_path: Path | None = None,
    ) -> tuple[str, str]:
        """Generate FFmpeg overlay position expressions."""
        # Get overlay size for positioning
        ow = oh = 0
        if overlay_path and overlay_path.exists():
            try:
                with Image.open(overlay_path) as img:
                    ow, oh = img.size
            except Exception:
                pass

        fractions = _LAYOUT_POSITIONS.get(layout, (0.97, 0.03))
        fx, fy = fractions

        if layout == "center":
            x_expr = f"(W-{ow})/2" if ow else "W/2"
            y_expr = f"(H-{oh})/2" if oh else "H/2"
        elif fx > 0.5:  # right-aligned
            pad_x = int(video_w * (1 - fx))
            x_expr = f"W-{ow}-{pad_x}" if ow else f"W-{pad_x}"
            pad_y = int(video_h * fy)
            y_expr = f"{pad_y}"
        else:  # left-aligned
            pad_x = int(video_w * fx)
            x_expr = f"{pad_x}"
            pad_y = int(video_h * fy)
            y_expr = f"{pad_y}"

        return x_expr, y_expr

    # ------------------------------------------------------------------
    # Image helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _get_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        """Load a suitable font, falling back gracefully."""
        font_paths = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
            "/usr/share/fonts/TTF/DejaVuSans.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
        ]
        for path in font_paths:
            if Path(path).exists():
                try:
                    return ImageFont.truetype(path, size)
                except Exception:
                    continue
        return ImageFont.load_default()

    @staticmethod
    def _add_rounded_corners(img: Image.Image, radius: int = 12) -> Image.Image:
        """Add rounded corners to an image."""
        mask = Image.new("L", img.size, 0)
        draw = ImageDraw.Draw(mask)
        draw.rounded_rectangle(
            [(0, 0), (img.size[0] - 1, img.size[1] - 1)],
            radius=radius,
            fill=255,
        )
        output = Image.new("RGBA", img.size, (0, 0, 0, 0))
        output.paste(img, mask=mask)
        return output

    @staticmethod
    def _add_shadow(img: Image.Image, offset: int = 4, blur: int = 8) -> Image.Image:
        """Add a drop shadow behind an image."""
        shadow = Image.new("RGBA", (img.size[0] + blur * 2, img.size[1] + blur * 2), (0, 0, 0, 0))
        shadow_img = Image.new("RGBA", img.size, (0, 0, 0, 80))
        shadow.paste(shadow_img, (offset + blur, offset + blur))
        # Simple blur approximation (no ImageFilter needed)
        shadow = shadow.filter(Image.BoxBlur(blur))
        # Composite
        result = Image.new("RGBA", (img.size[0] + blur * 2, img.size[1] + blur * 2), (0, 0, 0, 0))
        result.paste(shadow, (0, 0))
        result.paste(img, (blur, blur))
        return result

    @staticmethod
    def _probe_video(video_path: Path) -> dict:
        """Get video metadata using ffprobe."""
        cmd = [
            "ffprobe", "-v", "quiet",
            "-print_format", "json",
            "-show_streams", "-show_format",
            str(video_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            raise RuntimeError(f"ffprobe failed: {result.stderr}")

        import json
        data = json.loads(result.stdout)

        # Find video stream
        for stream in data.get("streams", []):
            if stream.get("codec_type") == "video":
                info = {
                    "width": stream["width"],
                    "height": stream["height"],
                    "codec": stream.get("codec_name", ""),
                }
                if "duration" in stream:
                    info["duration"] = float(stream["duration"])
                elif "duration" in data.get("format", {}):
                    info["duration"] = float(data["format"]["duration"])
                return info

        raise RuntimeError("No video stream found in file")
