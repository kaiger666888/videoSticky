"""CLI entry point for videoSticky using Click framework."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from videoSticky import __version__
from videoSticky.config import Config

console = Console()


def _load_config(config_file: Path | None) -> Config:
    """Load configuration from file or defaults."""
    return Config.load(config_file=config_file)


@click.group()
@click.version_option(version=__version__, prog_name="videoSticky")
@click.option(
    "--config", "-c",
    type=click.Path(exists=True, path_type=Path),
    default=None,
    help="Path to a custom configuration file.",
)
@click.pass_context
def main(ctx: click.Context, config: Path | None) -> None:
    """🎬 videoSticky — Enrich videos with contextual visual stickers.

    Analyzes SRT subtitles, matches keywords to visual assets,
    and renders overlay stickers onto your video.
    """
    ctx.ensure_object(dict)
    ctx.obj["config"] = _load_config(config)


# ---------------------------------------------------------------------------
# run command
# ---------------------------------------------------------------------------

@main.command()
@click.argument("video", type=click.Path(exists=True, path_type=Path))
@click.option("--srt", type=click.Path(exists=True, path_type=Path), required=True,
              help="Path to the SRT subtitle file.")
@click.option("--output", "-o", type=click.Path(path_type=Path), default=None,
              help="Output video path. Defaults to <input>_stickied.mp4.")
@click.option("--model", "-m", default="default",
              help="LLM model for keyword analysis.")
@click.option("--assets-dir", type=click.Path(path_type=Path), default=None,
              help="Custom assets directory.")
@click.option("--preview/--no-preview", default=False,
              help="Launch preview server after rendering.")
@click.option("--dry-run", is_flag=True, default=False,
              help="Generate EDL only, skip rendering.")
@click.option("--no-llm", is_flag=True, default=False,
              help="Use rule-based analysis without LLM.")
@click.option("--edl-output", type=click.Path(path_type=Path), default=None,
              help="Save EDL JSON to this path.")
@click.option("--verbose", "-v", is_flag=True, default=False,
              help="Enable verbose logging.")
@click.pass_context
def run(
    ctx: click.Context,
    video: Path,
    srt: Path,
    output: Path | None,
    model: str,
    assets_dir: Path | None,
    preview: bool,
    dry_run: bool,
    no_llm: bool,
    edl_output: Path | None,
    verbose: bool,
) -> None:
    """Run the full pipeline: parse SRT → keywords → EDL → render."""
    import logging
    if verbose:
        logging.basicConfig(level=logging.DEBUG, format="%(name)s: %(message)s")

    cfg: Config = ctx.obj["config"]
    video_path = video.resolve()
    srt_path = srt.resolve()

    if output is None:
        output = video_path.with_stem(video_path.stem + "_stickied").with_suffix(".mp4")
    output = Path(output)

    # Step 1: Parse SRT
    console.print(f"[bold cyan]📥 Parsing SRT:[/bold cyan] {srt_path}")
    from videoSticky.parser import parse_srt
    entries = parse_srt(srt_path)
    console.print(f"   Parsed [green]{len(entries)}[/green] subtitle entries.")

    # Step 2: Build timeline
    timeline = [
        {"start": str(e.start_time), "end": str(e.end_time), "text": e.text}
        for e in entries
    ]

    # Step 3: Analyze keywords → EDL
    console.print("[bold cyan]🔍 Analyzing keywords...[/bold cyan]")
    from videoSticky.agent import KeywordAgent
    agent = KeywordAgent(model=model, config=cfg)

    if no_llm:
        edl_entries = agent.analyze_timeline(timeline)
    else:
        edl_entries = agent.analyze_timeline(timeline)

    from videoSticky.edl import EDL
    edl = EDL(video_path=str(video_path), srt_path=str(srt_path))
    for entry in edl_entries:
        edl.add_entry(entry)
    console.print(f"   Generated [green]{len(edl.entries)}[/green] EDL entries.")

    # Save EDL JSON
    if edl_output:
        edl_output = Path(edl_output)
        edl_output.parent.mkdir(parents=True, exist_ok=True)
        edl_output.write_text(
            json.dumps(edl.to_dict(), indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        console.print(f"   EDL saved to [green]{edl_output}[/green]")

    # Print EDL summary
    _print_edl_summary(edl)

    if dry_run:
        console.print("[bold yellow]⏭️  Dry run — skipping rendering.[/bold yellow]")
        return

    # Step 4: Resolve assets
    console.print("[bold cyan]🎨 Resolving assets...[/bold cyan]")
    from videoSticky.assets import AssetManager
    if assets_dir:
        asset_mgr = AssetManager(
            search_dirs=[str(assets_dir / d) for d in ("emoji", "icons", "illustrations", "stickers")]
            if assets_dir.exists() else None,
        )
    else:
        asset_mgr = AssetManager(config=cfg)
    asset_mgr.resolve_edl(edl)

    # Step 5: Render
    console.print(f"[bold cyan]🎬 Rendering video...[/bold cyan] → {output}")
    from videoSticky.renderer import VideoRenderer
    renderer = VideoRenderer(config=cfg)
    try:
        result_path = renderer.render(video_path, edl, output)
        console.print(f"[bold green]✅ Done![/bold green] Output: [bold]{result_path}[/bold]")
    finally:
        renderer.cleanup()

    # Step 6: Preview (optional)
    if preview:
        console.print("[bold cyan]👀 Launching preview server...[/bold cyan]")
        from videoSticky.preview import PreviewServer
        server = PreviewServer(config=cfg)
        url = server.start(video_path, edl)
        console.print(f"   Preview: [bold blue]{url}[/bold blue]")
        console.print("   Press Ctrl+C to stop.")


# ---------------------------------------------------------------------------
# preview command
# ---------------------------------------------------------------------------

@main.command()
@click.argument("video", type=click.Path(exists=True, path_type=Path))
@click.option("--edl", "edl_json", type=click.Path(exists=True, path_type=Path), required=True,
              help="Path to the EDL JSON file.")
@click.option("--port", type=int, default=None,
              help="Preview server port (default: from config or 8765).")
@click.option("--host", default=None,
              help="Preview server host (default: 127.0.0.1).")
@click.pass_context
def preview(
    ctx: click.Context,
    video: Path,
    edl_json: Path,
    port: int | None,
    host: str | None,
) -> None:
    """Launch an interactive preview server for an EDL."""
    cfg: Config = ctx.obj["config"]

    edl_data = json.loads(edl_json.read_text(encoding="utf-8"))
    from videoSticky.edl import EDL
    edl = EDL.from_dict(edl_data)

    console.print(f"[bold cyan]👀 Starting preview server[/bold cyan]")
    from videoSticky.preview import PreviewServer
    server = PreviewServer(config=cfg)
    server.serve(video.resolve(), edl, host=host or cfg.preview.host, port=port or cfg.preview.port)


# ---------------------------------------------------------------------------
# init command
# ---------------------------------------------------------------------------

@main.command()
@click.argument("directory", type=click.Path(path_type=Path), default=".")
def init(directory: Path) -> None:
    """Initialize a new videoSticky project in DIRECTORY."""
    target = directory.resolve()
    target.mkdir(parents=True, exist_ok=True)

    config_path = target / ".videoSticky.yaml"
    if config_path.exists():
        console.print(f"[yellow]Config already exists:[/yellow] {config_path}")
        return

    config_content = """\
# videoSticky project configuration
video_path: null
srt_path: null
output_dir: ./output

keywords:
  min_length: 2
  max_per_entry: 3
  ignore_list: []

assets:
  library: ./assets/library.json
  search_paths:
    - ./assets/emoji
    - ./assets/icons
    - ./assets/illustrations
    - ./assets/stickers

rendering:
  default_duration_ms: 2000
  max_stickers_per_frame: 3
  resolution:
    width: 1920
    height: 1080
  sticker_size:
    width: 120
    height: 120

preview:
  host: 127.0.0.1
  port: 8765
"""
    config_path.write_text(config_content, encoding="utf-8")
    console.print(f"[bold green]Created:[/bold green] {config_path}")

    for subdir in ("emoji", "icons", "illustrations", "stickers"):
        asset_dir = target / "assets" / subdir
        asset_dir.mkdir(parents=True, exist_ok=True)
        console.print(f"  📁 {asset_dir}")

    console.print("[bold green]✅ Project initialized![/bold green]")


# ---------------------------------------------------------------------------
# assets command
# ---------------------------------------------------------------------------

@main.command()
@click.option("--list", "list_assets", is_flag=True, default=False,
              help="List all available assets.")
@click.option("--add", type=click.Path(path_type=Path), default=None,
              help="Add a new asset file.")
@click.option("--keyword", default=None,
              help="Keyword for the new asset (used with --add).")
@click.option("--type", "visual_type", default="sticker",
              help="Visual type for the new asset (used with --add).")
@click.option("--search", default=None,
              help="Search assets by keyword.")
@click.option("--categories", is_flag=True, default=False,
              help="List asset categories.")
@click.pass_context
def assets(
    ctx: click.Context,
    list_assets: bool,
    add: Path | None,
    keyword: str | None,
    visual_type: str,
    search: str | None,
    categories: bool,
) -> None:
    """Manage visual assets."""
    cfg: Config = ctx.obj["config"]
    from videoSticky.assets import AssetManager
    mgr = AssetManager(config=cfg)

    if categories:
        table = Table(title="Asset Categories")
        table.add_column("Category", style="cyan")
        table.add_column("Count", justify="right")
        table.add_column("Description", style="dim")
        cats = {
            "emoji": "Unicode emoji characters",
            "illustration": "Vector illustrations",
            "sticker": "Decorative sticker images",
            "meme": "Meme template images",
            "icon": "Icon graphics",
            "text_box": "Text overlay templates",
        }
        for cat, desc in cats.items():
            table.add_row(cat, "—", desc)
        console.print(table)
        return

    if search:
        results = mgr.search(search, limit=20)
        if not results:
            console.print("[yellow]No assets found for:[/yellow] " + search)
            return
        table = Table(title=f"Search results for '{search}'")
        table.add_column("#", justify="right", style="dim")
        table.add_column("Keyword", style="cyan")
        table.add_column("Type")
        table.add_column("Source", style="dim")
        for i, ref in enumerate(results, 1):
            table.add_row(str(i), ref.keyword, ref.visual_type, ref.source)
        console.print(table)
        return

    if add and keyword:
        if not add.exists():
            console.print(f"[red]File not found:[/red] {add}")
            raise SystemExit(1)
        ref = mgr.add_asset(keyword, str(add), visual_type)
        console.print(f"[green]Added asset:[/green] {ref.keyword} → {ref.path} ({ref.visual_type})")
        return

    # Default: list all
    table = Table(title="Asset Library")
    table.add_column("Keyword", style="cyan")
    table.add_column("Type")
    table.add_column("Path/Value", style="dim")
    table.add_column("Source")

    seen: set[str] = set()
    # Show emoji
    emoji_results = mgr.search("", limit=50)
    for ref in emoji_results:
        if ref.keyword not in seen:
            seen.add(ref.keyword)
            display = ref.path if ref.source != "emoji" else ref.path
            table.add_row(ref.keyword, ref.visual_type, display[:50], ref.source)

    console.print(table)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _print_edl_summary(edl: "EDL") -> None:
    """Print a summary table of the EDL entries."""
    if not edl.entries:
        return

    table = Table(title="EDL Summary")
    table.add_column("#", justify="right", style="dim", width=3)
    table.add_column("Time", style="dim")
    table.add_column("Keyword", style="cyan")
    table.add_column("Type")
    table.add_column("Layout")
    table.add_column("Animation")
    table.add_column("Duration", justify="right")

    for i, entry in enumerate(edl.entries[:30], 1):
        table.add_row(
            str(i),
            str(entry.timestamp).split(".")[0],
            entry.keyword[:20],
            entry.visual_type,
            entry.layout,
            entry.animation,
            f"{entry.duration_ms}ms",
        )

    if len(edl.entries) > 30:
        table.add_row("...", "...", f"+{len(edl.entries) - 30} more", "", "", "", "")

    console.print(table)


if __name__ == "__main__":
    main()
