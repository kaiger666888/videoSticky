"""Preview server for videoSticky.

Provides a lightweight HTTP server that serves an interactive preview
of the EDL overlaid on the video, allowing users to review and adjust
sticker placements before final rendering.
"""

from __future__ import annotations

import json
import logging
import threading
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from videoSticky.config import Config
from videoSticky.edl import EDL

logger = logging.getLogger(__name__)


class PreviewHandler(SimpleHTTPRequestHandler):
    """HTTP request handler that serves the preview UI and EDL data."""

    _edl_data: dict[str, Any] = {}
    _video_path: str = ""
    _video_url: str = ""

    def do_GET(self) -> None:
        """Handle GET requests for preview data and UI."""
        parsed = urlparse(self.path)

        if parsed.path == "/api/edl":
            self._serve_json(self._edl_data)
        elif parsed.path == "/api/video-info":
            self._serve_json({
                "video_path": self._video_path,
                "video_url": self._video_url,
                "status": "ready",
            })
        elif parsed.path in ("/", "/index.html"):
            self._serve_html()
        else:
            self.send_error(404, "Not Found")

    def _serve_json(self, data: dict[str, Any]) -> None:
        """Serve a JSON response."""
        body = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _serve_html(self) -> None:
        """Serve the interactive preview HTML page."""
        html = _PREVIEW_HTML
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        """Redirect logs to Python logging."""
        logger.debug(format, *args)


class PreviewServer:
    """Serves an interactive preview of the EDL overlaid on a video.

    Launches a local HTTP server with a browser-based UI that displays
    all EDL entries on a timeline with editable properties.

    Usage:
        server = PreviewServer(config)
        url = server.start(video_path, edl, port=8765)
        # ... user interacts ...
        server.stop()
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self._server: HTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(
        self,
        video_path: Path,
        edl: EDL,
        host: str | None = None,
        port: int | None = None,
    ) -> str:
        """Start the preview server in a background thread.

        Args:
            video_path: Path to the source video file.
            edl: The Edit Decision List to preview.
            host: Bind address (defaults to config.preview.host).
            port: Port number (defaults to config.preview.port).

        Returns:
            URL string where the preview is accessible.
        """
        host = host or self.config.preview.host
        port = port or self.config.preview.port

        # Inject EDL data into the handler class
        PreviewHandler._edl_data = edl.to_dict()
        PreviewHandler._video_path = str(video_path)
        PreviewHandler._video_url = f"/video/{video_path.name}"

        self._server = HTTPServer((host, port), PreviewHandler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

        url = f"http://{host}:{port}"
        logger.info("Preview server started at %s", url)
        return url

    def stop(self) -> None:
        """Stop the preview server."""
        if self._server is not None:
            self._server.shutdown()
            self._server = None
            logger.info("Preview server stopped.")

    def serve(
        self,
        video_path: Path,
        edl: EDL,
        host: str = "127.0.0.1",
        port: int = 8765,
    ) -> None:
        """Start the preview server in foreground (blocking).

        Press Ctrl+C to stop.

        Args:
            video_path: Path to the source video file.
            edl: The Edit Decision List to preview.
            host: Bind address for the server.
            port: Port number for the server.
        """
        PreviewHandler._edl_data = edl.to_dict()
        PreviewHandler._video_path = str(video_path)
        PreviewHandler._video_url = f"/video/{video_path.name}"

        server = HTTPServer((host, port), PreviewHandler)
        url = f"http://{host}:{port}"
        logger.info("Preview server running at %s", url)
        print(f"\n  🎬 videoSticky Preview")
        print(f"  📍 {url}")
        print(f"  Press Ctrl+C to stop.\n")

        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n  Shutting down preview server.")
            server.shutdown()


# ---------------------------------------------------------------------------
# Inline HTML template (no external dependencies)
# ---------------------------------------------------------------------------

_PREVIEW_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>videoSticky Preview</title>
  <style>
    :root {
      --bg-primary: #0d1117;
      --bg-secondary: #161b22;
      --bg-tertiary: #21262d;
      --border: #30363d;
      --text-primary: #e6edf3;
      --text-secondary: #8b949e;
      --accent: #f85149;
      --accent-hover: #da3633;
      --blue: #58a6ff;
      --green: #3fb950;
      --purple: #bc8cff;
      --orange: #d29922;
      --pink: #f778ba;
    }

    * { margin: 0; padding: 0; box-sizing: border-box; }

    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
      background: var(--bg-primary);
      color: var(--text-primary);
      height: 100vh;
      display: flex;
      flex-direction: column;
    }

    /* Header */
    .header {
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 12px 20px;
      background: var(--bg-secondary);
      border-bottom: 1px solid var(--border);
    }
    .header h1 { font-size: 18px; font-weight: 600; }
    .header h1 span { color: var(--accent); }
    .header .badge {
      font-size: 11px;
      padding: 2px 8px;
      border-radius: 12px;
      background: var(--bg-tertiary);
      color: var(--text-secondary);
    }

    /* Main layout */
    .main { display: flex; flex: 1; overflow: hidden; }

    /* Left panel: video + timeline */
    .left-panel {
      flex: 1;
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }

    /* Video player area */
    .video-area {
      flex: 1;
      display: flex;
      align-items: center;
      justify-content: center;
      background: #000;
      min-height: 300px;
      position: relative;
    }
    .video-area video {
      max-width: 100%;
      max-height: 100%;
    }
    .video-placeholder {
      color: var(--text-secondary);
      text-align: center;
      padding: 40px;
    }
    .video-placeholder .icon { font-size: 48px; margin-bottom: 12px; }

    /* Timeline */
    .timeline-area {
      background: var(--bg-secondary);
      border-top: 1px solid var(--border);
      padding: 16px 20px;
    }
    .timeline-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 12px;
    }
    .timeline-header h3 { font-size: 14px; font-weight: 600; }
    .timeline-legend {
      display: flex;
      gap: 12px;
      font-size: 11px;
      color: var(--text-secondary);
    }
    .timeline-legend .dot {
      display: inline-block;
      width: 8px;
      height: 8px;
      border-radius: 50%;
      margin-right: 4px;
      vertical-align: middle;
    }

    .timeline-track {
      position: relative;
      height: 60px;
      background: var(--bg-tertiary);
      border-radius: 6px;
      overflow-x: auto;
      cursor: pointer;
    }
    .timeline-marker {
      position: absolute;
      top: 50%;
      transform: translateY(-50%);
      height: 32px;
      border-radius: 4px;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 10px;
      font-weight: 600;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      padding: 0 6px;
      transition: opacity 0.2s, transform 0.2s;
      opacity: 0.85;
    }
    .timeline-marker:hover {
      opacity: 1;
      transform: translateY(-50%) scale(1.05);
      z-index: 10;
    }
    .timeline-marker.active {
      opacity: 1;
      box-shadow: 0 0 0 2px #fff;
    }

    /* Time ruler */
    .timeline-ruler {
      position: relative;
      height: 20px;
      margin-top: 4px;
    }
    .ruler-mark {
      position: absolute;
      font-size: 10px;
      color: var(--text-secondary);
      transform: translateX(-50%);
    }

    /* Color types */
    .type-text_box { background: var(--blue); }
    .type-emoji { background: var(--green); }
    .type-illustration { background: var(--purple); }
    .type-sticker { background: var(--orange); }
    .type-meme { background: var(--pink); }
    .type-combo { background: linear-gradient(90deg, var(--green), var(--blue)); }
    .type-icon { background: var(--text-secondary); }

    /* Right panel: detail */
    .right-panel {
      width: 320px;
      background: var(--bg-secondary);
      border-left: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }
    .panel-header {
      padding: 16px;
      border-bottom: 1px solid var(--border);
    }
    .panel-header h3 { font-size: 14px; font-weight: 600; }

    .entry-list {
      flex: 1;
      overflow-y: auto;
      padding: 8px;
    }
    .entry-item {
      background: var(--bg-tertiary);
      border-radius: 6px;
      padding: 10px 12px;
      margin-bottom: 6px;
      cursor: pointer;
      transition: background 0.15s;
      border-left: 3px solid transparent;
    }
    .entry-item:hover { background: #2d333b; }
    .entry-item.active {
      border-left-color: var(--accent);
      background: #2d333b;
    }
    .entry-item .keyword {
      font-size: 14px;
      font-weight: 600;
      margin-bottom: 4px;
    }
    .entry-item .meta {
      font-size: 11px;
      color: var(--text-secondary);
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }
    .entry-item .meta .tag {
      padding: 1px 6px;
      border-radius: 3px;
      background: rgba(255,255,255,0.06);
    }

    /* Detail panel */
    .detail-panel {
      border-top: 1px solid var(--border);
      padding: 16px;
      max-height: 300px;
      overflow-y: auto;
    }
    .detail-panel h4 { font-size: 13px; margin-bottom: 12px; color: var(--text-secondary); }
    .detail-field {
      margin-bottom: 10px;
    }
    .detail-field label {
      display: block;
      font-size: 11px;
      color: var(--text-secondary);
      margin-bottom: 4px;
      text-transform: uppercase;
      letter-spacing: 0.5px;
    }
    .detail-field input,
    .detail-field select {
      width: 100%;
      padding: 6px 10px;
      border-radius: 4px;
      border: 1px solid var(--border);
      background: var(--bg-primary);
      color: var(--text-primary);
      font-size: 13px;
    }
    .detail-field input:focus,
    .detail-field select:focus {
      outline: none;
      border-color: var(--blue);
    }

    /* Responsive */
    @media (max-width: 768px) {
      .main { flex-direction: column; }
      .right-panel { width: 100%; max-height: 40vh; }
    }
  </style>
</head>
<body>

<div class="header">
  <h1>🎬 <span>videoSticky</span> Preview</h1>
  <span class="badge" id="entry-count">0 entries</span>
</div>

<div class="main">
  <div class="left-panel">
    <div class="video-area">
      <video id="video-player" controls>
        <source src="" type="video/mp4">
      </video>
      <div class="video-placeholder" id="placeholder" style="display:none;">
        <div class="icon">🎥</div>
        <p>Load a video file to preview</p>
      </div>
    </div>

    <div class="timeline-area">
      <div class="timeline-header">
        <h3>Timeline</h3>
        <div class="timeline-legend">
          <span><span class="dot" style="background:var(--blue)"></span>text_box</span>
          <span><span class="dot" style="background:var(--green)"></span>emoji</span>
          <span><span class="dot" style="background:var(--purple)"></span>illustration</span>
          <span><span class="dot" style="background:var(--orange)"></span>sticker</span>
          <span><span class="dot" style="background:var(--pink)"></span>meme</span>
        </div>
      </div>
      <div class="timeline-track" id="timeline-track"></div>
      <div class="timeline-ruler" id="timeline-ruler"></div>
    </div>
  </div>

  <div class="right-panel">
    <div class="panel-header">
      <h3>📋 Overlay Entries</h3>
    </div>
    <div class="entry-list" id="entry-list"></div>
    <div class="detail-panel" id="detail-panel">
      <p style="color:var(--text-secondary);font-size:13px;">Click an entry to view details</p>
    </div>
  </div>
</div>

<script>
  let edlData = { entries: [] };
  let activeEntryIndex = -1;
  let videoDuration = 0;

  const video = document.getElementById('video-player');

  // Load EDL data
  fetch('/api/edl')
    .then(r => r.json())
    .then(data => {
      edlData = data;
      document.getElementById('entry-count').textContent =
        (data.entries || []).length + ' entries';
      renderEntries(data.entries || []);
      if (videoDuration > 0) renderTimeline(data.entries || []);
    })
    .catch(err => console.error('Failed to load EDL:', err));

  // Video metadata
  video.addEventListener('loadedmetadata', () => {
    videoDuration = video.duration;
    if (edlData.entries) renderTimeline(edlData.entries);
  });

  video.addEventListener('timeupdate', () => {
    highlightCurrentEntry();
  });

  function renderEntries(entries) {
    const list = document.getElementById('entry-list');
    list.innerHTML = entries.map((e, i) => {
      const ts = e.timestamp || '00:00:00,000';
      const typeClass = 'type-' + (e.visual_type || 'sticker');
      return '<div class="entry-item" onclick="selectEntry(' + i + ')" id="entry-' + i + '">' +
        '<div class="keyword">' + escapeHtml(e.keyword || '') + '</div>' +
        '<div class="meta">' +
          '<span class="tag">' + escapeHtml(ts) + '</span>' +
          '<span class="tag ' + typeClass + '">' + escapeHtml(e.visual_type || 'sticker') + '</span>' +
          '<span class="tag">' + escapeHtml(e.layout || '') + '</span>' +
          '<span class="tag">' + escapeHtml(e.animation || '') + '</span>' +
        '</div>' +
      '</div>';
    }).join('');
  }

  function renderTimeline(entries) {
    const track = document.getElementById('timeline-track');
    const ruler = document.getElementById('timeline-ruler');

    if (!entries.length || !videoDuration) return;

    track.innerHTML = entries.map((e, i) => {
      const start = parseTime(e.timestamp);
      const end = parseTime(e.end_timestamp);
      const left = (start / videoDuration) * 100;
      const width = Math.max(2, ((end - start) / videoDuration) * 100);
      const typeClass = 'type-' + (e.visual_type || 'sticker');
      return '<div class="timeline-marker ' + typeClass + '" ' +
        'style="left:' + left + '%;width:' + width + '%" ' +
        'onclick="seekTo(' + start + ');selectEntry(' + i + ')" ' +
        'id="marker-' + i + '" title="' + escapeHtml(e.keyword) + '">' +
        escapeHtml(e.keyword) + '</div>';
    }).join('');

    // Ruler
    const marks = 10;
    ruler.innerHTML = '';
    for (let i = 0; i <= marks; i++) {
      const t = (videoDuration * i / marks);
      const left = (i / marks) * 100;
      ruler.innerHTML += '<span class="ruler-mark" style="left:' + left + '%">' +
        formatTime(t) + '</span>';
    }
  }

  function selectEntry(index) {
    activeEntryIndex = index;
    const entry = edlData.entries[index];

    // Highlight in list
    document.querySelectorAll('.entry-item').forEach(el => el.classList.remove('active'));
    document.querySelectorAll('.timeline-marker').forEach(el => el.classList.remove('active'));
    const el = document.getElementById('entry-' + index);
    const mk = document.getElementById('marker-' + index);
    if (el) { el.classList.add('active'); el.scrollIntoView({ block: 'nearest' }); }
    if (mk) mk.classList.add('active');

    // Seek video
    seekTo(parseTime(entry.timestamp));

    // Show detail
    const panel = document.getElementById('detail-panel');
    panel.innerHTML =
      '<h4>Entry #' + (index + 1) + '</h4>' +
      '<div class="detail-field"><label>Keyword</label><input value="' + escapeHtml(entry.keyword) + '" readonly></div>' +
      '<div class="detail-field"><label>Visual Type</label><input value="' + escapeHtml(entry.visual_type) + '" readonly></div>' +
      '<div class="detail-field"><label>Timestamp</label><input value="' + escapeHtml(entry.timestamp) + ' → ' + escapeHtml(entry.end_timestamp) + '" readonly></div>' +
      '<div class="detail-field"><label>Duration</label><input value="' + entry.duration_ms + ' ms" readonly></div>' +
      '<div class="detail-field"><label>Layout</label><input value="' + escapeHtml(entry.layout) + '" readonly></div>' +
      '<div class="detail-field"><label>Animation</label><input value="' + escapeHtml(entry.animation) + '" readonly></div>' +
      '<div class="detail-field"><label>Assets</label><input value="' + escapeHtml((entry.assets || []).join(', ') || 'none') + '" readonly></div>' +
      '<div class="detail-field"><label>Custom Text</label><input value="' + escapeHtml(entry.custom_text || '') + '" readonly></div>';
  }

  function seekTo(seconds) {
    if (video.duration && seconds >= 0 && seconds <= video.duration) {
      video.currentTime = seconds;
    }
  }

  function highlightCurrentEntry() {
    const t = video.currentTime;
    for (let i = 0; i < edlData.entries.length; i++) {
      const e = edlData.entries[i];
      const start = parseTime(e.timestamp);
      const end = parseTime(e.end_timestamp);
      if (t >= start && t <= end && i !== activeEntryIndex) {
        selectEntry(i);
        return;
      }
    }
  }

  // Time helpers
  function parseTime(str) {
    if (!str) return 0;
    const parts = str.replace(',', '.').split(':');
    if (parts.length === 3) {
      return parseInt(parts[0]) * 3600 + parseInt(parts[1]) * 60 + parseFloat(parts[2]);
    }
    if (parts.length === 2) {
      return parseInt(parts[0]) * 60 + parseFloat(parts[1]);
    }
    return parseFloat(str) || 0;
  }

  function formatTime(sec) {
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = Math.floor(sec % 60);
    if (h > 0) return h + ':' + pad(m) + ':' + pad(s);
    return m + ':' + pad(s);
  }

  function pad(n) { return n < 10 ? '0' + n : '' + n; }

  function escapeHtml(str) {
    if (!str) return '';
    return str.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  }
</script>

</body>
</html>"""
