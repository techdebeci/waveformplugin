#!/usr/bin/env python3
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from WaveformOverlayGenerator import (
    APP_TITLE,
    COMPOSITE_CURRENT_CLIP,
    COMPOSITE_NONE,
    COMPOSITE_VIDEO_FILE,
    DEFAULT_COLOR,
    DEFAULT_MODE,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_PRESET,
    DEFAULT_SCALE,
    DEFAULT_TRACK_NAME,
    PRESET_BARS,
    PRESET_CHOICES,
    PRESET_CUSTOM,
    PRESET_LINE,
    PRESET_MIRRORED,
    PRESET_STEREO_SPLIT,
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
    _place_imported_clip,
    _probe_media,
    _resolve_current_video_clip_path,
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
        description="Generate waveform overlays or composites from audio and optionally place them into the current DaVinci Resolve timeline."
    )
    parser.add_argument("--audio", help="Path to the audio file to visualize.")
    parser.add_argument("--output-dir", help="Folder for the generated waveform clip.")
    parser.add_argument("--width", help="Output width in pixels.")
    parser.add_argument("--height", help="Output height in pixels.")
    parser.add_argument("--fps", help="Output frame rate.")
    parser.add_argument("--color", default=DEFAULT_COLOR, help="Waveform color as a 6-digit hex value, for example 00E5FF.")
    parser.add_argument("--mode", default=DEFAULT_MODE, choices=["cline", "line", "p2p", "point"], help="ffmpeg showwaves mode used when --preset custom is selected.")
    parser.add_argument("--scale", default=DEFAULT_SCALE, choices=["sqrt", "lin", "log", "cbrt"], help="ffmpeg showwaves scale.")
    parser.add_argument("--preset", choices=PRESET_CHOICES, help="Waveform style preset.")
    parser.add_argument("--auto-place", action="store_true", help="Place the imported result on a dedicated top video track at the current playhead.")
    parser.add_argument("--track-name", default=DEFAULT_TRACK_NAME, help="Timeline track name used for auto-placement.")

    audio_group = parser.add_mutually_exclusive_group()
    audio_group.add_argument("--include-audio", dest="include_audio", action="store_true", help="Include the selected audio in the generated clip.")
    audio_group.add_argument("--no-audio", dest="include_audio", action="store_false", help="Create a silent output clip.")

    parser.add_argument("--no-import", action="store_true", help="Do not import the generated clip back into Resolve.")
    parser.add_argument("--no-open-folder", action="store_true", help="Do not open the output folder after render.")
    parser.add_argument("--no-prompts", action="store_true", help="Use defaults and command-line flags only. Skip interactive preset/composite prompts.")

    composite_group = parser.add_mutually_exclusive_group()
    composite_group.add_argument("--composite-video", help="Path to a video file to composite the waveform over.")
    composite_group.add_argument("--composite-current-clip", action="store_true", help="Composite the waveform over the current Resolve video clip under the playhead.")

    parser.set_defaults(include_audio=None)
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


def _interactive_enabled(args: argparse.Namespace) -> bool:
    return sys.stdin.isatty() and not args.no_prompts


def _prompt_choice(prompt: str, options: list[tuple[str, str]], default_index: int = 0) -> str:
    print(prompt)
    for index, (_value, label) in enumerate(options, start=1):
        default_marker = " (default)" if index - 1 == default_index else ""
        print(f"  {index}. {label}{default_marker}")

    try:
        raw = input(f"Choose 1-{len(options)} [{default_index + 1}]: ").strip()
    except EOFError:
        raw = ""

    if not raw:
        return options[default_index][0]

    try:
        selected_index = int(raw) - 1
    except ValueError as exc:
        raise RuntimeError("Please enter one of the listed numbers.") from exc

    if selected_index < 0 or selected_index >= len(options):
        raise RuntimeError("Selected option is out of range.")

    return options[selected_index][0]


def _prompt_yes_no(prompt: str, default: bool = False) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    try:
        raw = input(f"{prompt} {suffix}: ").strip().lower()
    except EOFError:
        raw = ""

    if not raw:
        return default
    if raw in {"y", "yes"}:
        return True
    if raw in {"n", "no"}:
        return False
    raise RuntimeError("Please answer yes or no.")


def _resolve_preset(args: argparse.Namespace) -> str:
    if args.preset:
        return args.preset
    if not _interactive_enabled(args):
        return DEFAULT_PRESET

    options = [
        (PRESET_MIRRORED, "Mirrored waveform"),
        (PRESET_LINE, "Single line waveform"),
        (PRESET_BARS, "Bars style waveform"),
        (PRESET_STEREO_SPLIT, "Stereo split waveform"),
        (PRESET_CUSTOM, f"Custom ffmpeg mode ({args.mode})"),
    ]
    return _prompt_choice("Select a waveform style:", options, default_index=0)


def _resolve_composite_source(project: object | None, args: argparse.Namespace) -> tuple[str, Path | None, str | None]:
    if args.composite_video:
        video_path = Path(args.composite_video).expanduser()
        if not video_path.exists():
            raise RuntimeError(f"Composite video file does not exist: {video_path}")
        return COMPOSITE_VIDEO_FILE, video_path, f"Using composite source video: {video_path.name}"

    if args.composite_current_clip:
        video_path, message = _resolve_current_video_clip_path(project)
        if video_path is None:
            raise RuntimeError(message)
        return COMPOSITE_CURRENT_CLIP, video_path, message

    if not _interactive_enabled(args):
        return COMPOSITE_NONE, None, None

    options = [
        (COMPOSITE_NONE, "Transparent waveform overlay only"),
        (COMPOSITE_VIDEO_FILE, "Composite over a video file"),
    ]
    default_index = 0
    if project is not None:
        options.append((COMPOSITE_CURRENT_CLIP, "Composite over the current Resolve clip under the playhead"))

    composite_mode = _prompt_choice("Choose the output type:", options, default_index=default_index)
    if composite_mode == COMPOSITE_NONE:
        return COMPOSITE_NONE, None, None

    if composite_mode == COMPOSITE_VIDEO_FILE:
        chosen = _choose_path("file", "Select a video file to composite over")
        if not chosen:
            raise RuntimeError("No composite video file was selected.")
        video_path = Path(chosen).expanduser()
        if not video_path.exists():
            raise RuntimeError(f"Composite video file does not exist: {video_path}")
        return COMPOSITE_VIDEO_FILE, video_path, f"Using composite source video: {video_path.name}"

    video_path, message = _resolve_current_video_clip_path(project)
    if video_path is None:
        raise RuntimeError(message)
    return COMPOSITE_CURRENT_CLIP, video_path, message


def _resolve_auto_place(project: object | None, args: argparse.Namespace, auto_import: bool) -> bool:
    if args.auto_place and not auto_import:
        raise RuntimeError("--auto-place requires Resolve import. Remove --no-import or omit --auto-place.")

    if args.auto_place:
        return True

    if project is None or not auto_import or not _interactive_enabled(args):
        return False

    return _prompt_yes_no("Auto-place the imported result on a dedicated top video track at the playhead?", default=False)


def _resolve_include_audio(args: argparse.Namespace) -> bool:
    if args.include_audio is not None:
        return bool(args.include_audio)

    if not _interactive_enabled(args):
        return True

    return _prompt_yes_no("Keep the selected audio in the output clip?", default=True)


def _build_settings(project: object | None, args: argparse.Namespace) -> RenderSettings:
    audio_path = _resolve_audio_path(args.audio)
    output_dir = _resolve_output_dir(args.output_dir)
    preset = _resolve_preset(args)
    composite_mode, composite_video_path, composite_message = _resolve_composite_source(project, args)

    default_width, default_height, default_fps = _infer_defaults(project)
    width = _safe_int(args.width, "Width") if args.width else default_width
    height = _safe_int(args.height, "Height") if args.height else default_height
    fps = _safe_float(args.fps, "FPS") if args.fps else default_fps
    auto_import = not args.no_import
    auto_place = _resolve_auto_place(project, args, auto_import)
    include_audio = _resolve_include_audio(args)

    if composite_video_path is not None:
        media_info = _probe_media(composite_video_path)
        if not args.width and int(media_info["width"]) > 0:
            width = int(media_info["width"])
        if not args.height and int(media_info["height"]) > 0:
            height = int(media_info["height"])
        if not args.fps and float(media_info["fps"]) > 0:
            fps = float(media_info["fps"])

    if composite_message:
        print(composite_message)

    return RenderSettings(
        audio_path=audio_path,
        output_dir=output_dir,
        width=width,
        height=height,
        fps=fps,
        color=_normalize_color(args.color),
        mode=args.mode,
        scale=args.scale,
        auto_import=auto_import,
        include_audio=include_audio,
        open_folder=not args.no_open_folder,
        preset=preset,
        auto_place=auto_place,
        track_name=args.track_name,
        composite_mode=composite_mode,
        composite_video_path=composite_video_path,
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
        print(f"Preset: {settings.preset}")
        if settings.composite_mode == COMPOSITE_VIDEO_FILE and settings.composite_video_path is not None:
            print(f"Composite mode: external video ({settings.composite_video_path})")
        elif settings.composite_mode == COMPOSITE_CURRENT_CLIP and settings.composite_video_path is not None:
            print(f"Composite mode: current Resolve clip ({settings.composite_video_path})")
        else:
            print("Composite mode: transparent overlay")
        print(f"Audio: {'included' if settings.include_audio else 'silent output'}")
        if settings.auto_place:
            print(f"Auto-placement enabled on track: {settings.track_name}")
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
            import_message, imported_item = _import_into_media_pool(project, output_path)
            print(import_message)
            if settings.auto_place:
                print(_place_imported_clip(project, imported_item, output_path, settings))
        elif settings.auto_import:
            print("Resolve was not connected, so the clip was rendered but not imported. Import the .mov into Resolve manually.")
            if settings.auto_place:
                print("Auto-placement was requested, but Resolve is not connected, so placement was skipped.")

        if settings.open_folder:
            _open_folder(settings.output_dir)

        return 0
    except Exception as exc:
        print(f"{APP_TITLE}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())