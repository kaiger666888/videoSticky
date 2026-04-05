# videoSticky 🎬

**Subtitle-driven video visual enhancement CLI**

Analyze SRT subtitles, extract keywords, match them to visual assets (stickers, emoji, icons, illustrations), and render overlays onto your video.

## Features

- **SRT Parsing** — Parse SRT subtitle files into structured timeline segments
- **Smart Keyword Analysis** — TF-IDF + pattern matching for automatic keyword extraction
- **LLM Integration** — Optional LLM-powered analysis (with rule-based fallback)
- **Asset Library** — Built-in emoji map, illustration/sticker/icon indices with fuzzy matching
- **Video Rendering** — FFmpeg-powered compositing with animations (fade-in, pop-in, slide-up, bounce)
- **5 Overlay Types** — text_box, emoji, illustration, sticker/meme, combo
- **5 Layout Positions** — top-left, top-right, bottom-left, bottom-right, center
- **Interactive Preview** — Web-based preview with timeline, markers, and detail panel
- **CLI-first** — Full Click-based CLI with init, run, preview, and assets commands

## Requirements

- Python 3.10+
- FFmpeg (must be on PATH)
- Pillow

## Installation

```bash
# Clone the repo
git clone https://github.com/kaiger666888/videoSticky.git
cd videoSticky

# Install in editable mode
pip install -e .

# Or install dev dependencies
pip install -e ".[dev]"
```

## Quick Start

### 1. Initialize a project

```bash
videoSticky init ./my-project
cd my-project
```

### 2. Run the full pipeline

```bash
videoSticky run video.mp4 --srt subtitles.srt -o output.mp4
```

### 3. Preview the EDL

```bash
# After running with --edl-output
videoSticky preview video.mp4 --edl edl.json --port 8080
```

## CLI Reference

### `videoSticky run <video>`

Full pipeline: parse SRT → keywords → EDL → render.

```bash
videoSticky run video.mp4 --srt subtitles.srt [OPTIONS]

Options:
  -o, --output PATH      Output video path (default: <input>_stickied.mp4)
  -m, --model MODEL      LLM model for analysis (default: "default")
  --assets-dir PATH      Custom assets directory
  --preview              Launch preview server after rendering
  --dry-run              Generate EDL only, skip rendering
  --no-llm               Use rule-based analysis (no LLM)
  --edl-output PATH      Save EDL JSON to file
  -v, --verbose          Enable verbose logging
```

### `videoSticky preview <video>`

Launch interactive preview server.

```bash
videoSticky preview video.mp4 --edl edl.json [--port PORT] [--host HOST]
```

### `videoSticky init [directory]`

Initialize a new project with config and asset directories.

### `videoSticky assets`

Manage visual assets.

```bash
videoSticky assets --list              # List all assets
videoSticky assets --search "fire"     # Search assets
videoSticky assets --categories        # List categories
videoSticky assets --add image.png --keyword "fire" --type sticker
```

## Overlay Types

| Type | Description | Example |
|------|-------------|---------|
| `text_box` | Semi-transparent rounded rect + white text | Technical terms, data |
| `emoji` | Large emoji character | Emotional highlights |
| `illustration` | Vector illustration from library | Concepts, scenes |
| `sticker` | Decorative sticker image | Humor, emphasis |
| `meme` | Meme template image | Internet humor |
| `combo` | Text + emoji side by side | Combined emphasis |

## Animations

| Animation | Effect |
|-----------|--------|
| `fade-in` | Gradual opacity increase |
| `pop-in` | Scale from 50% to 100% |
| `slide-up` | Slide from below |
| `bounce` | Bounce effect |
| `none` | No animation |

## Architecture

```
videoSticky/
├── cli.py              # Click CLI entry point
├── config.py           # Pydantic configuration models
├── edl.py              # EDL data models (EDLEntry, EDL)
├── parser/             # SRT subtitle parsing
│   └── srt_parser.py
├── agent/              # Keyword extraction agent
│   └── keyword_agent.py
├── assets/             # Asset library management
│   ├── manager.py
│   ├── library.json
│   ├── emoji/
│   ├── illustrations/
│   ├── stickers/
│   └── icons/
├── renderer/           # Video rendering engine (FFmpeg)
│   └── video_renderer.py
└── preview/            # Interactive preview server
    └── server.py
```

## Development

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests
pytest tests/ -v

# Run specific test
pytest tests/test_renderer.py -v
pytest tests/test_integration.py -v
```

## License

MIT
