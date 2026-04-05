"""
Agent sub-package for keyword extraction and analysis.

Contains the keyword analysis engine that processes parsed subtitle
entries and produces an Edit Decision List (EDL) of visual overlays.
"""

from videoSticky.agent.keyword_agent import KeywordAgent

__all__ = ["KeywordAgent"]
