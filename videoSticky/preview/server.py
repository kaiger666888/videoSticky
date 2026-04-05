"""Preview server for videoSticky.

Provides a lightweight HTTP server that serves an interactive preview
of the EDL overlaid on the video, allowing users to review and adjust
sticker placements before final rendering.
"""

from __future__ import annotations

import json
import logging
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from typing import Any

from videoSticky.config import Config
from videoSticky.edl import EDL

logger = logging.getLogger(__name__)


class PreviewHandler(SimpleHTTPRequestHandler):
    """HTTP request handler that serves the preview UI and EDL data."""

    _edl_data: dict[str, Any] = {}
    _video_path: str = ""

    def do_GET(self) -> None:
        """Handle GET requests for preview data and UI."""
        if self.path == "/api/edl":
            self._serve_json(self._edl_data)
        elif self.path == "/api/video-info":
            self._serve_json({
                "video_path": self._video_path,
                "status": "ready",
            })
        elif self.path == "/" or self.path == "/index.html":
            self._serve_html()
        else:
            self.send_error(404, "Not Found")

    def _serve_json(self, data: dict[str, Any]) -> None:
        """Serve a JSON response."""
        body = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _serve_html(self) -> None:
        """Serve the interactive preview HTML page."""
        html = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>videoSticky Preview</title>
  <style>
    * { margin: 0; padding: 0; box-sizing: border-box; }
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
           background: #1a1a2e; color: #eee; }
    .header { padding: 16px 24px; background: #16213e; border-bottom: 1px solid #0f3460; }
    .header h1 { font-size: 20px; color: #e94560; }
    .container { display: flex; height: calc(100vh - 60px); }
    .timeline { width: 70%; padding: 20px; overflow-y: auto; }
    .sidebar { width: 30%; padding: 20px; background: #16213e;
               border-left: 1px solid #0f3460; overflow-y: auto; }
    .entry { background: #0f3460; border-radius: 8px; padding: 12px 16px;
             margin-bottom: 10px; cursor: pointer; transition: background 0.2s; }
    .entry:hover { background: #1a4a8a; }
    .entry.active { border-left: 3px solid #e94560; }
    .entry .time { font-size: 12px; color: #aaa; }
    .entry .keyword { font-size: 16px; font-weight: bold; color: #e94560; }
    .entry .type { font-size: 12px; color: #53a8b6; }
    .detail label { display: block; margin-bottom: 8px; font-size: 13px; color: #aaa; }
    .detail input, .detail select { width: 100%; padding: 6px 10px; border-radius: 4px;
                                     border: 1px solid #0f3460; background: #1a1a2e; color: #eee; }
    .btn { background: #e94560; color: #fff; border: none; padding: 8px 16px;
           border-radius: 4px; cursor: pointer; margin-top: 12px; }
    .btn:hover { background: #c73652; }
  </style>
</head>
<body>
  <div class="header"><h1>videoSticky Preview</h1></div>
  <div class="container">
    <div class="timeline" id="timeline"></div>
    <div class="sidebar">
      <h2 style="margin-bottom:16px">Entry Details</h2>
      <div class="detail" id="detail">
        <p style="color:#aaa">Click an entry to view details</p>
      </div>
    </div>
  </div>
  <script>
    let edlData = {};
    fetch('/api/edl')
      .then(r => r.json())
      .then(data => {
        edlData = data;
        renderTimeline(data.entries || []);
      })
      .catch(err => console.error('Failed to load EDL:', err));

    function renderTimeline(entries) {
      const tl = document.getElementById('timeline');
      tl.innerHTML = entries.map((e, i) =>
        '<div class="entry" onclick="showDetail(' + i + ')" id="entry-' + i + '">' +
        '<div class="time">' + e.timestamp + ' → ' + e.end_timestamp + '</div>' +
        '<div class="keyword">' + e.keyword + '</div>' +
        '<div class="type">' + e.visual_type + ' · ' + e.layout + ' · ' + e.animation + '</div>' +
        '</div>'
      ).join('');
    }

    function showDetail(index) {
      const entry = edlData.entries[index];
      document.querySelectorAll('.entry').forEach(el => el.classList.remove('active'));
      document.getElementById('entry-' + index).classList.add('active');
      document.getElementById('detail').innerHTML =
        '<label>Keyword<input value="' + entry.keyword + '" readonly></label>' +
        '<label>Visual Type<select>' +
          ['sticker','emoji','icon','illustration'].map(t =>
            '<option' + (t === entry.visual_type ? ' selected' : '') + '>' + t + '</option>'
          ).join('') +
        '</select></label>' +
        '<label>Layout<select>' +
          ['top-right','top-left','bottom-right','bottom-left','top-center','bottom-center'].map(t =>
            '<option' + (t === entry.layout ? ' selected' : '') + '>' + t + '</option>'
          ).join('') +
        '</select></label>' +
        '<label>Animation<select>' +
          ['fade-in','pop','bounce','slide-in'].map(t =>
            '<option' + (t === entry.animation ? ' selected' : '') + '>' + t + '</option>'
          ).join('') +
        '</select></label>' +
        '<label>Duration (ms)<input type="number" value="' + entry.duration_ms + '"></label>' +
        '<label>Assets<div>' + (entry.assets.join(', ') || 'none') + '</div></label>' +
        '<button class="btn" onclick="alert(\'Export not yet connected\')">Export EDL</button>';
    }
  </script>
</body>
</html>"""
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        """Redirect logs to Python logging."""
        logger.info(format, *args)


class PreviewServer:
    """Serves an interactive preview of the EDL overlaid on a video.

    Launches a local HTTP server with a browser-based UI that displays
    all EDL entries on a timeline with editable properties.
    """

    def __init__(self, config: Config) -> None:
        self.config = config

    def serve(self, video_path: Path, edl: EDL, host: str = "127.0.0.1", port: int = 8765) -> None:
        """Start the preview server.

        Args:
            video_path: Path to the source video file.
            edl: The Edit Decision List to preview.
            host: Bind address for the server.
            port: Port number for the server.
        """
        # Inject EDL data into the handler class
        PreviewHandler._edl_data = edl.to_dict()
        PreviewHandler._video_path = str(video_path)

        server = HTTPServer((host, port), PreviewHandler)
        logger.info("Preview server running at http://%s:%d", host, port)
        print(f"Preview server running at http://{host}:{port}")
        print("Press Ctrl+C to stop.")

        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nShutting down preview server.")
            server.shutdown()
