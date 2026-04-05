# videoSticky

A Python CLI tool that enriches videos with contextual visual stickers, emoji, icons, and illustrations based on SRT subtitle keyword analysis.

## Overview

videoSticky analyzes your video's subtitle file, extracts meaningful keywords from each timed entry, and automatically overlays matching visual assets onto the video. It produces an Edit Decision List (EDL) that maps timestamps to visual elements, then renders the final composited video.

```
SRT Subtitles → Keyword Extraction → Asset Resolution → EDL Generation → Video Rendering
```

## Features

- **SRT Parsing** — Robust parsing of SubRip (.srt) files with fallback regex parser
- **Keyword Extraction** — Smart keyword identification with stop-word filtering
- **Asset Library** — JSON-based asset mapping with filesystem fallback search
- **Visual Types** — Supports emoji, icons, illustrations, and stickers
- **EDL Pipeline** — Structured Edit Decision List with timing, layout, and animation
- **Video Rendering** — MoviePy-based compositing with positioning and animation
- **Live Preview** — Browser-based interactive preview server for EDL review
- **Layered Config** — Global, project, and CLI-level configuration with merge priority

## Installation

```bash
pip install -e .
```

Or with development dependencies:

```bash
pip install -e ".[dev]"
```

## Quick Start

### 1. Initialize a project

```bash
videoSticky init ./my-project
```

This creates a `.videoSticky.yaml` config file and asset directories.

### 2. Run the full pipeline

```bash
videoSticky run --video input.mp4 --srt subtitles.srt --output output.mp4
```

### 3. Preview the EDL interactively

```bash
videoSticky preview --video input.mp4 --srt subtitles.srt
```

Opens a browser-based preview at `http://127.0.0.1:8765`.

## Configuration

videoSticky uses a layered configuration system (lowest to highest priority):

| Priority | Location | Description |
|----------|----------|-------------|
| 1 (low) | `~/.videoSticky/config.yaml` | Global user config |
| 2 | `.videoSticky.yaml` (cwd) | Project-level config |
| 3 (high) | `--config FILE` | Explicit CLI config |

See `config.example.yaml` for all available options.

## Project Structure

```
videoSticky/
├── pyproject.toml          # Build configuration (hatchling)
├── README.md
├── config.example.yaml     # Example configuration
├── requirements.txt        # Python dependencies
├── videoSticky/
│   ├── __init__.py
│   ├── cli.py              # Click CLI (run, preview, init)
│   ├── config.py           # Layered YAML configuration
│   ├── edl.py              # EDL data models (Pydantic)
│   ├── parser/
│   │   ├── __init__.py
│   │   └── srt_parser.py   # SRT subtitle parser
│   ├── agent/
│   │   ├── __init__.py
│   │   └── keyword_agent.py  # Keyword extraction agent
│   ├── assets/
│   │   ├── __init__.py
│   │   ├── manager.py      # Asset library manager
│   │   ├── library.json    # Keyword-to-asset mappings
│   │   ├── emoji/          # Emoji assets
│   │   ├── icons/          # Icon assets
│   │   ├── illustrations/  # Illustration assets
│   │   └── stickers/       # Sticker assets
│   ├── renderer/
│   │   ├── __init__.py
│   │   └── video_renderer.py  # MoviePy video compositor
│   └── preview/
│       ├── __init__.py
│       └── server.py       # HTTP preview server
└── tests/
    └── test_srt_parser.py  # Parser unit tests
```

## EDL Data Model

The Edit Decision List is the core data structure that drives the rendering pipeline:

```python
EDLEntry:
  timestamp: timedelta        # When the overlay starts
  end_timestamp: timedelta    # When the overlay ends
  keyword: str                # Trigger keyword
  visual_type: str            # emoji | icon | illustration | sticker
  assets: list[str]           # Resolved asset file paths
  layout: str                 # Screen position (top-right, bottom-left, etc.)
  animation: str              # fade-in | pop | bounce | slide-in
  duration_ms: int            # Display duration in milliseconds
  custom_text: str | None     # Optional custom text overlay
```

## Running Tests

```bash
pytest
```

With coverage:

```bash
pytest --cov=videoSticky
```

## License

MIT
