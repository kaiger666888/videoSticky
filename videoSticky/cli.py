"""CLI entry point for videoSticky using Click framework."""

from pathlib import Path

import click
from rich.console import Console

from videoSticky import __version__
from videoSticky.config import Config

console = Console()


def _resolve_video_path(ctx: click.Context, video: Path | None) -> Path:
    """Resolve video path from argument or config."""
    if video is not None:
        return video.resolve()
    cfg: Config = ctx.obj["config"]
    if cfg.video_path:
        return Path(cfg.video_path).resolve()
    console.print("[red]Error:[/red] No video path provided. Use --video or set it in config.")
    raise SystemExit(1)


def _resolve_srt_path(ctx: click.Context, srt: Path | None) -> Path:
    """Resolve SRT path from argument or config."""
    if srt is not None:
        return srt.resolve()
    cfg: Config = ctx.obj["config"]
    if cfg.srt_path:
        return Path(cfg.srt_path).resolve()
    console.print("[red]Error:[/red] No SRT path provided. Use --srt or set it in config.")
    raise SystemExit(1)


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
    """videoSticky — Enrich videos with contextual visual stickers.

    Analyzes SRT subtitles, matches keywords to visual assets,
    and renders overlay stickers onto your video.
    """
    ctx.ensure_object(dict)
    ctx.obj["config"] = Config.load(config_file=config)


@main.command()
@click.option("--video", "-v", type=click.Path(exists=True, path_type=Path), default=None,
              help="Path to the source video file.")
@click.option("--srt", "-s", type=click.Path(exists=True, path_type=Path), default=None,
              help="Path to the SRT subtitle file.")
@click.option("--output", "-o", type=click.Path(path_type=Path), default=None,
              help="Output video path. Defaults to <input>_stickied.mp4.")
@click.pass_context
def run(ctx: click.Context, video: Path | None, srt: Path | None, output: Path | None) -> None:
    """Run the full pipeline: parse SRT, extract keywords, render stickers."""
    from videoSticky.parser import SRTParser
    from videoSticky.agent import KeywordAgent
    from videoSticky.assets import AssetManager
    from videoSticky.renderer import VideoRenderer

    cfg: Config = ctx.obj["config"]
    video_path = _resolve_video_path(ctx, video)
    srt_path = _resolve_srt_path(ctx, srt)

    if output is None:
        output = video_path.with_stem(video_path.stem + "_stickied").with_suffix(".mp4")

    console.print(f"[bold green]Loading SRT:[/bold green] {srt_path}")
    parser = SRTParser()
    entries = parser.parse(srt_path)
    console.print(f"  Parsed {len(entries)} subtitle entries.")

    console.print("[bold green]Extracting keywords...[/bold green]")
    agent = KeywordAgent(config=cfg)
    edl = agent.analyze(entries)
    console.print(f"  Generated {len(edl.entries)} EDL entries.")

    console.print("[bold green]Resolving assets...[/bold green]")
    asset_mgr = AssetManager(config=cfg)
    asset_mgr.resolve(edl)

    console.print(f"[bold green]Rendering video...[/bold green] -> {output}")
    renderer = VideoRenderer(config=cfg)
    renderer.render(video_path, edl, output)
    console.print(f"[bold green]Done![/bold green] Output saved to {output}")


@main.command()
@click.option("--video", "-v", type=click.Path(exists=True, path_type=Path), default=None,
              help="Path to the source video file.")
@click.option("--srt", "-s", type=click.Path(exists=True, path_type=Path), default=None,
              help="Path to the SRT subtitle file.")
@click.option("--host", default="127.0.0.1", help="Preview server host.")
@click.option("--port", default=8765, type=int, help="Preview server port.")
@click.pass_context
def preview(ctx: click.Context, video: Path | None, srt: Path | None,
            host: str, port: int) -> None:
    """Launch an interactive preview server for the EDL."""
    from videoSticky.parser import SRTParser
    from videoSticky.agent import KeywordAgent
    from videoSticky.assets import AssetManager
    from videoSticky.preview import PreviewServer

    cfg: Config = ctx.obj["config"]
    video_path = _resolve_video_path(ctx, video)
    srt_path = _resolve_srt_path(ctx, srt)

    parser = SRTParser()
    entries = parser.parse(srt_path)
    agent = KeywordAgent(config=cfg)
    edl = agent.analyze(entries)
    asset_mgr = AssetManager(config=cfg)
    asset_mgr.resolve(edl)

    console.print(f"[bold green]Starting preview server[/bold green] at http://{host}:{port}")
    server = PreviewServer(config=cfg)
    server.serve(video_path, edl, host=host, port=port)


@main.command()
@click.argument("directory", type=click.Path(path_type=Path), default=".")
def init(directory: Path) -> None:
    """Initialize a new videoSticky project in DIRECTORY.

    Creates a .videoSticky.yaml config file and asset directories.
    """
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
        console.print(f"  Created directory: {asset_dir}")

    output_dir = target / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    console.print(f"  Created directory: {output_dir}")

    console.print("[bold green]Project initialized![/bold green]")


if __name__ == "__main__":
    main()
