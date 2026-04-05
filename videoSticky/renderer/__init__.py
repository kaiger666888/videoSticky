"""
Renderer sub-package for video composition.

Takes an EDL (Edit Decision List) and composes visual overlays
onto the source video, producing the final enriched output.
"""

from videoSticky.renderer.video_renderer import VideoRenderer

__all__ = ["VideoRenderer"]
