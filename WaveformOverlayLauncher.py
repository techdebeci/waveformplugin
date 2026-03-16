#!/usr/bin/env python3
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from WaveformOverlayGenerator import (
    APP_TITLE,
    DEFAULT_COLOR,
    DEFAULT_MODE,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_SCALE,
    RenderSettings,
    _build_ffmpeg_command,
    _build_output_path,
    _choose_path,
    _find_ffmpeg,
    _import_into_media_pool,
    _import_resolve_script_module,
    _infer_defaults,
    _normalize_color,
    _open_folder,
    _safe_float,
    _safe_int,
    _truncate_log,
)


def _try_load_resolve_project() -> tuple[object | None, object | None, str | None]:
    dvr_script = _import_resolve_script_module()
    if dvr_script is None or not hasattr(dvr_script, "scriptapp"):
        return (
            None,
            None,
            "Could not load DaVinci Resolve's Python API. Running in standalone mode instead.",
        )

    resolve = dvr_script.scriptapp("Resolve")
    if resolve is None:
        return (
            None,
            None,
            "Could not connect to a running DaVinci Resolve session. "
            "Running in standalone mode instead.",
        )

    project_manager = resolve.GetProjectManager()
    project = project_manager.GetCurrentProject() if project_manager is not None else None
    return resolve, project, None


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate a waveform overlay clip and import it into the current DaVinci Resolve project."
    )
    parser.add_argument("--audio", help="Path to the audio file to visualize.")
    parser.add_argument("--output-dir", help="Folder for the generated waveform clip.")
    parser.add_argument("--width", help="Output width in pixels.")
    parser.add_argument("--height", help="Output height in pixels.")
    parser.add_argument("--fps", help="Output frame rate.")
    parser.add_argument("--color", default=DEFAULT_COLOR, help="Waveform color as a 6-digit hex value, for example 00E5FF.")
    parser.add_argument("--mode", default=DEFAULT_MODE, choices=["cline", "line", "p2p", "point"], help="ffmpeg showwaves mode.")
    parser.add_argument("--scale", default=DEFAULT_SCALE, choices=["sqrt", "lin", "log", "cbrt"], help="ffmpeg showwaves scale.")
    parser.add_argument("--include-audio", action="store_true", help="Include the source audio in the generated clip.")
    parser.add_argument("--no-import", action="store_true", help="Do not import the generated clip back into Resolve.")
    parser.add_argument("--no-open-folder", action="store_true", help="Do not open the output folder after render.")
    return parser.parse_args()


def _resolve_audio_path(raw_path: str | None) -> Path:
    if raw_path:
        audio_path = Path(raw_path).expanduser()
    else:
        chosen = _choose_path("file", "Select an audio file")
        if not chosen:
            raise RuntimeError("No audio file was selected.")
        audio_path = Path(chosen).expanduser()

    if not audio_path.exists():
        raise RuntimeError(f"Audio file does not exist: {audio_path}")
    return audio_path


def _resolve_output_dir(raw_path: str | None) -> Path:
    if raw_path:
        return Path(raw_path).expanduser()
    return DEFAULT_OUTPUT_DIR


def _build_settings(project: object | None, args: argparse.Namespace) -> RenderSettings:
    default_width, default_height, default_fps = _infer_defaults(project)
    width = _safe_int(args.width, "Width") if args.width else default_width
    height = _safe_int(args.height, "Height") if args.height else default_height
    fps = _safe_float(args.fps, "FPS") if args.fps else default_fps

    return RenderSettings(
        audio_path=_resolve_audio_path(args.audio),
        output_dir=_resolve_output_dir(args.output_dir),
        width=width,
        height=height,
        fps=fps,
        color=_normalize_color(args.color),
        mode=args.mode,
        scale=args.scale,
        auto_import=not args.no_import,
        include_audio=args.include_audio,
        open_folder=not args.no_open_folder,
    )


def main() -> int:
    try:
        resolve, project, resolve_message = _try_load_resolve_project()
        if resolve_message:
            print(resolve_message)
            print("The waveform clip will still be rendered, but you may need to import it into Resolve manually.")
        elif project is not None:
            try:
                print(f"Connected to Resolve project: {project.GetName()}")
            except Exception:
                print("Connected to Resolve.")

        settings = _build_settings(project, _parse_args())

        ffmpeg_bin = _find_ffmpeg()
        if ffmpeg_bin is None:
            raise RuntimeError("ffmpeg was not found. Install it with: brew install ffmpeg")

        settings.output_dir.mkdir(parents=True, exist_ok=True)
        output_path = _build_output_path(settings)
        command = _build_ffmpeg_command(ffmpeg_bin, settings, output_path)

        print(f"Using ffmpeg: {ffmpeg_bin}")
        print(f"Rendering waveform video to: {output_path}")
        completed = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

        if completed.returncode != 0:
            raise RuntimeError(_truncate_log(completed.stdout or "ffmpeg failed without producing output."))

        if not output_path.exists():
            raise RuntimeError("ffmpeg completed but no output file was created.")

        print(f"Render finished: {output_path.name}")

        if settings.auto_import and project is not None:
            print(_import_into_media_pool(project, output_path))
        elif settings.auto_import:
            print("Resolve was not connected, so the clip was rendered but not imported. Import the .mov into Resolve manually.")

        if settings.open_folder:
            _open_folder(settings.output_dir)

        return 0
    except Exception as exc:
        print(f"{APP_TITLE}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())