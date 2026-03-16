#!/usr/bin/env python3
from __future__ import annotations

import importlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import traceback
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Optional


APP_TITLE = "Waveform Overlay Generator"
DEFAULT_OUTPUT_DIR = Path.home() / "Movies" / "Resolve Waveform Renders"
DEFAULT_WIDTH = 1920
DEFAULT_HEIGHT = 540
DEFAULT_FPS = 30.0
DEFAULT_COLOR = "00E5FF"
DEFAULT_MODE = "cline"
DEFAULT_SCALE = "sqrt"
DEFAULT_PRESET = "mirrored"
DEFAULT_TRACK_NAME = "Waveform Overlay"
SCRIPT_FILENAME = "WaveformOverlayGenerator.py"
MAC_RESOLVE_API_MODULES = (
    "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting/Modules",
)
PRESET_CUSTOM = "custom"
PRESET_LINE = "line"
PRESET_MIRRORED = "mirrored"
PRESET_BARS = "bars"
PRESET_STEREO_SPLIT = "stereo-split"
PRESET_CHOICES = (
    PRESET_MIRRORED,
    PRESET_LINE,
    PRESET_BARS,
    PRESET_STEREO_SPLIT,
    PRESET_CUSTOM,
)
COMPOSITE_NONE = "none"
COMPOSITE_VIDEO_FILE = "video-file"
COMPOSITE_CURRENT_CLIP = "current-resolve-clip"


@dataclass
class ResolveContext:
    resolve: object
    project: Optional[object]
    fusion: object
    bmd: object


@dataclass
class RenderSettings:
    audio_path: Path
    output_dir: Path
    width: int
    height: int
    fps: float
    color: str
    mode: str
    scale: str
    auto_import: bool
    include_audio: bool
    open_folder: bool
    preset: str = DEFAULT_PRESET
    auto_place: bool = False
    track_name: str = DEFAULT_TRACK_NAME
    composite_mode: str = COMPOSITE_NONE
    composite_video_path: Optional[Path] = None


def _normalize_color(value: str) -> str:
    stripped = value.strip().lower()
    if stripped.startswith("#"):
        stripped = stripped[1:]
    if stripped.startswith("0x"):
        stripped = stripped[2:]
    if not re.fullmatch(r"[0-9a-f]{6}", stripped):
        raise ValueError("Waveform color must be a 6-digit hex value, for example 00E5FF.")
    return f"0x{stripped.upper()}"


def _safe_float(value: str, label: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ValueError(f"{label} must be a number.") from exc
    if parsed <= 0:
        raise ValueError(f"{label} must be greater than zero.")
    return parsed


def _safe_int(value: str, label: str) -> int:
    try:
        parsed = int(float(value))
    except ValueError as exc:
        raise ValueError(f"{label} must be an integer.") from exc
    if parsed <= 0:
        raise ValueError(f"{label} must be greater than zero.")
    return parsed


def _find_ffmpeg() -> Optional[str]:
    candidates = [
        os.environ.get("FFMPEG_BIN"),
        shutil.which("ffmpeg"),
        "/opt/homebrew/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def _find_ffprobe() -> Optional[str]:
    candidates = [
        shutil.which("ffprobe"),
        "/opt/homebrew/bin/ffprobe",
        "/usr/local/bin/ffprobe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def _truncate_log(text: str, line_limit: int = 30) -> str:
    lines = text.strip().splitlines()
    if len(lines) <= line_limit:
        return text.strip()
    return "\n".join(lines[-line_limit:])


def _import_resolve_script_module():
    try:
        return importlib.import_module("DaVinciResolveScript")
    except ImportError:
        for module_path in MAC_RESOLVE_API_MODULES:
            if module_path not in sys.path and Path(module_path).exists():
                sys.path.append(module_path)
        try:
            return importlib.import_module("DaVinciResolveScript")
        except ImportError:
            return None


def _load_resolve_context() -> ResolveContext:
    global_namespace = globals()
    resolve_obj = global_namespace.get("resolve")
    project_obj = global_namespace.get("project")
    bmd_obj = global_namespace.get("bmd")

    if resolve_obj is None:
        dvr_script = _import_resolve_script_module()
        if dvr_script is not None and hasattr(dvr_script, "scriptapp"):
            resolve_obj = dvr_script.scriptapp("Resolve")

    if resolve_obj is None:
        raise RuntimeError("This script must be launched from inside DaVinci Resolve.")

    if project_obj is None:
        project_manager = resolve_obj.GetProjectManager()
        if project_manager is not None:
            project_obj = project_manager.GetCurrentProject()

    if bmd_obj is None:
        raise RuntimeError("Resolve's UI runtime was not available. Launch the script from Resolve's Scripts menu.")

    fusion_obj = resolve_obj.Fusion()
    if fusion_obj is None:
        raise RuntimeError("Fusion scripting is not available in the current Resolve session.")

    return ResolveContext(resolve=resolve_obj, project=project_obj, fusion=fusion_obj, bmd=bmd_obj)


def _project_setting(project: Optional[object], key: str) -> Optional[str]:
    if project is None:
        return None
    try:
        value = project.GetSetting(key)
    except Exception:
        return None
    if value in (None, ""):
        return None
    return str(value)


def _infer_defaults(project: Optional[object]) -> tuple[int, int, float]:
    width_keys = ("timelineResolutionWidth", "timelineOutputResolutionWidth")
    height_keys = ("timelineResolutionHeight", "timelineOutputResolutionHeight")
    fps_keys = ("timelineFrameRate", "timelinePlaybackFrameRate")

    width = DEFAULT_WIDTH
    height = DEFAULT_HEIGHT
    fps = DEFAULT_FPS

    for key in width_keys:
        value = _project_setting(project, key)
        if value:
            try:
                width = int(float(value))
                break
            except ValueError:
                pass

    for key in height_keys:
        value = _project_setting(project, key)
        if value:
            try:
                height = max(180, int(float(value)) // 2)
                break
            except ValueError:
                pass

    for key in fps_keys:
        value = _project_setting(project, key)
        if value:
            try:
                fps = float(value.replace("DF", "").strip())
                break
            except ValueError:
                pass

    return width, height, fps


def _choose_path(kind: str, title: str) -> Optional[str]:
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.update_idletasks()
        if kind == "file":
            result = filedialog.askopenfilename(title=title)
        else:
            result = filedialog.askdirectory(title=title)
        root.destroy()
        return result or None
    except Exception:
        pass

    if platform.system() == "Darwin":
        if kind == "file":
            script = f'POSIX path of (choose file with prompt "{title}")'
        else:
            script = f'POSIX path of (choose folder with prompt "{title}")'
        completed = subprocess.run(
            ["osascript", "-e", script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if completed.returncode == 0:
            chosen = completed.stdout.strip()
            return chosen or None

    return None


def _open_folder(path: Path) -> None:
    system_name = platform.system()
    if system_name == "Darwin":
        subprocess.Popen(["open", str(path)])
    elif system_name == "Windows":
        os.startfile(str(path))
    else:
        subprocess.Popen(["xdg-open", str(path)])


def _parse_frame_rate(rate_text: str) -> float:
    try:
        return float(Fraction(rate_text))
    except (ValueError, ZeroDivisionError):
        return 0.0


def _probe_media(path: Path) -> dict[str, float | int]:
    ffprobe_bin = _find_ffprobe()
    if ffprobe_bin is None:
        raise RuntimeError("ffprobe was not found. Install ffmpeg so media probing is available.")

    completed = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            "-show_format",
            str(path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or f"Could not inspect media file: {path}")

    payload = json.loads(completed.stdout or "{}")
    streams = payload.get("streams", [])
    video_stream = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    format_info = payload.get("format", {})

    width = int(video_stream.get("width", 0)) if video_stream else 0
    height = int(video_stream.get("height", 0)) if video_stream else 0
    frame_rate_text = "0/1"
    if video_stream:
        frame_rate_text = video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate") or "0/1"
    fps = _parse_frame_rate(frame_rate_text)

    duration_text = "0"
    if video_stream and video_stream.get("duration"):
        duration_text = video_stream.get("duration")
    elif format_info.get("duration"):
        duration_text = format_info.get("duration")
    duration = float(duration_text)

    return {
        "width": width,
        "height": height,
        "fps": fps,
        "duration": duration,
        "frame_count": max(1, int(round(duration * fps))) if fps and duration else 1,
    }


def _secondary_color(primary_color: str) -> str:
    red = int(primary_color[2:4], 16)
    green = int(primary_color[4:6], 16)
    blue = int(primary_color[6:8], 16)
    return f"0x{255 - red:02X}{255 - green:02X}{255 - blue:02X}"


def _build_output_path(settings: RenderSettings) -> Path:
    stem = settings.audio_path.stem.strip() or "audio"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    purpose = "composite" if settings.composite_mode != COMPOSITE_NONE else "waveform"
    preset_token = settings.preset.replace("-", "_")
    return settings.output_dir / f"{stem}_{purpose}_{preset_token}_{stamp}.mov"


def _build_waveform_filter(settings: RenderSettings, audio_label: str = "0:a", output_label: str = "wave") -> str:
    if settings.preset == PRESET_STEREO_SPLIT:
        channel_layout = "stereo"
        mode = "cline"
        draw_mode = "full"
        colors = f"{settings.color}|{_secondary_color(settings.color)}"
        split_channels = ":split_channels=1"
    else:
        channel_layout = "mono"
        colors = settings.color
        split_channels = ""
        if settings.preset == PRESET_LINE:
            mode = "line"
            draw_mode = "full"
        elif settings.preset == PRESET_BARS:
            mode = "p2p"
            draw_mode = "full"
        elif settings.preset == PRESET_CUSTOM:
            mode = settings.mode
            draw_mode = "scale"
        else:
            mode = "cline"
            draw_mode = "full"

    return (
        f"[{audio_label}]aformat=channel_layouts={channel_layout},"
        f"showwaves=s={settings.width}x{settings.height}:mode={mode}:"
        f"rate={settings.fps}:scale={settings.scale}{split_channels}:"
        f"colors={colors}:draw={draw_mode},"
        f"format=rgba,colorkey=0x000000:0.015:0.0[{output_label}]"
    )


def _build_ffmpeg_command(ffmpeg_bin: str, settings: RenderSettings, output_path: Path) -> list[str]:
    command = [
        ffmpeg_bin,
        "-hide_banner",
        "-y",
        "-i",
        str(settings.audio_path),
    ]

    filters: list[str] = []
    waveform_filter = _build_waveform_filter(settings)

    if settings.composite_mode != COMPOSITE_NONE and settings.composite_video_path is not None:
        command.extend(["-i", str(settings.composite_video_path)])
        filters.append(
            f"[1:v]scale={settings.width}:{settings.height}:force_original_aspect_ratio=decrease,"
            f"pad={settings.width}:{settings.height}:(ow-iw)/2:(oh-ih)/2[base]"
        )
        filters.append(waveform_filter)
        filters.append("[base][wave]overlay=shortest=1:format=auto,format=yuv422p10le[v]")
    else:
        filters.append(f"color=c=black@0.0:s={settings.width}x{settings.height}:r={settings.fps},format=rgba[bg]")
        filters.append(waveform_filter)
        filters.append("[bg][wave]overlay=shortest=1:format=auto,format=rgba[v]")

    command.extend(["-filter_complex", ";".join(filters), "-map", "[v]"])

    if settings.include_audio:
        command.extend(["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k"])
    else:
        command.append("-an")

    if settings.composite_mode != COMPOSITE_NONE and settings.composite_video_path is not None:
        command.extend(["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le"])
    else:
        command.extend(["-c:v", "qtrle", "-pix_fmt", "argb"])

    command.append(str(output_path))
    return command


def _import_into_media_pool(project: Optional[object], output_path: Path) -> tuple[str, Optional[object]]:
    if project is None:
        return "No active project was available, so the clip was generated but not imported.", None

    media_pool = project.GetMediaPool()
    if media_pool is None:
        return "The clip was generated, but Resolve did not expose a Media Pool for import.", None

    try:
        imported = media_pool.ImportMedia([str(output_path)])
    except Exception as exc:
        return f"The clip was generated, but import failed: {exc}", None

    if imported:
        return "Generated clip imported into the current project's Media Pool.", imported[0]
    return "The clip was generated, but Resolve returned no imported Media Pool items.", None


def _timecode_to_frame_number(timecode: str, fps: float) -> int:
    normalized = timecode.strip()
    drop_frame = ";" in normalized or (abs(fps - 29.97) < 0.02) or (abs(fps - 59.94) < 0.02)
    fields = [int(field) for field in re.split(r"[:;]", normalized)]
    if len(fields) != 4:
        raise ValueError(f"Unsupported timecode format: {timecode}")

    hours, minutes, seconds, frames = fields
    nominal_fps = round(fps)
    total_minutes = hours * 60 + minutes
    total_frames = ((hours * 3600) + (minutes * 60) + seconds) * nominal_fps + frames

    if drop_frame:
        if nominal_fps == 30:
            dropped = 2 * (total_minutes - total_minutes // 10)
        elif nominal_fps == 60:
            dropped = 4 * (total_minutes - total_minutes // 10)
        else:
            dropped = 0
        total_frames -= dropped

    return total_frames


def _timeline_playhead_frame(project: object) -> int:
    timeline = project.GetCurrentTimeline()
    if timeline is None:
        raise RuntimeError("No current timeline is loaded.")

    fps = _infer_defaults(project)[2]
    current_timecode = timeline.GetCurrentTimecode()
    start_timecode = timeline.GetStartTimecode()
    start_frame = int(timeline.GetStartFrame())

    return start_frame + (
        _timecode_to_frame_number(current_timecode, fps) - _timecode_to_frame_number(start_timecode, fps)
    )


def _ensure_waveform_track(project: object, track_name: str) -> int:
    timeline = project.GetCurrentTimeline()
    if timeline is None:
        raise RuntimeError("No current timeline is loaded.")

    track_count = int(timeline.GetTrackCount("video"))
    for track_index in range(1, track_count + 1):
        try:
            if timeline.GetTrackName("video", track_index) == track_name:
                return track_index
        except Exception:
            continue

    if not timeline.AddTrack("video"):
        return max(1, track_count)

    track_count = int(timeline.GetTrackCount("video"))
    try:
        timeline.SetTrackName("video", track_count, track_name)
    except Exception:
        pass
    return track_count


def _place_imported_clip(project: Optional[object], media_pool_item: Optional[object], output_path: Path, settings: RenderSettings) -> str:
    if project is None or media_pool_item is None:
        return "Auto-placement skipped because Resolve did not expose a project or imported clip item."

    timeline = project.GetCurrentTimeline()
    if timeline is None:
        return "Auto-placement skipped because no current timeline is loaded."

    media_pool = project.GetMediaPool()
    if media_pool is None:
        return "Auto-placement skipped because Resolve did not expose the Media Pool."

    try:
        target_track = _ensure_waveform_track(project, settings.track_name)
        record_frame = _timeline_playhead_frame(project)
        media_info = _probe_media(output_path)
        frame_count = int(media_info["frame_count"])
        clip_info = {
            "mediaPoolItem": media_pool_item,
            "startFrame": 0,
            "endFrame": max(0, frame_count - 1),
            "recordFrame": record_frame,
            "trackIndex": target_track,
            "mediaType": 1,
        }
        appended = media_pool.AppendToTimeline([clip_info])
        if appended:
            return f"Placed the generated clip on video track {target_track} at the current playhead."
        return "Resolve imported the clip, but timeline placement returned no inserted timeline item."
    except Exception as exc:
        return f"Resolve imported the clip, but auto-placement failed: {exc}"


def _resolve_current_video_clip_path(project: Optional[object]) -> tuple[Optional[Path], str]:
    if project is None:
        return None, "Resolve is not connected, so there is no current timeline clip to composite over."

    timeline = project.GetCurrentTimeline()
    if timeline is None:
        return None, "No current timeline is loaded."

    try:
        timeline_item = timeline.GetCurrentVideoItem()
    except Exception as exc:
        return None, f"Resolve could not read the current video item: {exc}"

    if timeline_item is None:
        return None, "No current video clip was found under the playhead."

    try:
        media_pool_item = timeline_item.GetMediaPoolItem()
    except Exception as exc:
        return None, f"Resolve could not access the source media for the current clip: {exc}"

    if media_pool_item is None:
        return None, "The current timeline clip does not expose a Media Pool item."

    candidate_values: list[str] = []
    for fetcher in (media_pool_item.GetClipProperty, media_pool_item.GetMetadata):
        try:
            snapshot = fetcher()
        except Exception:
            snapshot = None
        if isinstance(snapshot, dict):
            for key, value in snapshot.items():
                if isinstance(value, str) and value and "path" in str(key).lower():
                    candidate_values.append(value)

    for value in candidate_values:
        candidate_path = Path(value).expanduser()
        if candidate_path.exists():
            return candidate_path, f"Using current Resolve clip: {candidate_path.name}"

    return None, "Could not determine a source file path for the current video clip under the playhead."


class WaveformOverlayApp:
    def __init__(self, context: ResolveContext) -> None:
        self.context = context
        self.ui = context.fusion.UIManager
        self.dispatcher = context.bmd.UIDispatcher(self.ui)
        self.window = self.dispatcher.AddWindow(
            {
                "ID": "waveformWindow",
                "WindowTitle": APP_TITLE,
                "Geometry": [120, 120, 860, 620],
            },
            self._build_layout(),
        )
        self.items = self.window.GetItems()
        self._seed_defaults()
        self._wire_events()

    def _build_layout(self):
        return self.ui.VGroup(
            {"ID": "root", "Spacing": 10},
            [
                self.ui.Label(
                    {
                        "ID": "title",
                        "Text": "<h2>Waveform Overlay Generator</h2><p>Generate a transparent waveform video from any audio file and import it back into Resolve.</p>",
                        "WordWrap": True,
                    }
                ),
                self.ui.Label({"Text": "Audio file"}),
                self.ui.HGroup(
                    {"Spacing": 8},
                    [
                        self.ui.LineEdit(
                            {
                                "ID": "audioPath",
                                "PlaceholderText": "Choose an audio file, even if the video itself is silent.",
                                "Weight": 1,
                            }
                        ),
                        self.ui.Button({"ID": "browseAudio", "Text": "Browse"}),
                    ],
                ),
                self.ui.Label({"Text": "Output folder"}),
                self.ui.HGroup(
                    {"Spacing": 8},
                    [
                        self.ui.LineEdit(
                            {
                                "ID": "outputDir",
                                "PlaceholderText": str(DEFAULT_OUTPUT_DIR),
                                "Weight": 1,
                            }
                        ),
                        self.ui.Button({"ID": "browseOutput", "Text": "Browse"}),
                        self.ui.Button({"ID": "openOutput", "Text": "Open"}),
                    ],
                ),
                self.ui.HGroup(
                    {"Spacing": 12},
                    [
                        self.ui.VGroup(
                            {"Weight": 1, "Spacing": 4},
                            [
                                self.ui.Label({"Text": "Width"}),
                                self.ui.LineEdit({"ID": "widthInput"}),
                            ],
                        ),
                        self.ui.VGroup(
                            {"Weight": 1, "Spacing": 4},
                            [
                                self.ui.Label({"Text": "Height"}),
                                self.ui.LineEdit({"ID": "heightInput"}),
                            ],
                        ),
                        self.ui.VGroup(
                            {"Weight": 1, "Spacing": 4},
                            [
                                self.ui.Label({"Text": "FPS"}),
                                self.ui.LineEdit({"ID": "fpsInput"}),
                            ],
                        ),
                        self.ui.VGroup(
                            {"Weight": 1, "Spacing": 4},
                            [
                                self.ui.Label({"Text": "Waveform color"}),
                                self.ui.LineEdit({"ID": "colorInput", "PlaceholderText": DEFAULT_COLOR}),
                            ],
                        ),
                    ],
                ),
                self.ui.HGroup(
                    {"Spacing": 12},
                    [
                        self.ui.VGroup(
                            {"Weight": 1, "Spacing": 4},
                            [
                                self.ui.Label({"Text": "Mode"}),
                                self.ui.ComboBox({"ID": "modeInput"}),
                            ],
                        ),
                        self.ui.VGroup(
                            {"Weight": 1, "Spacing": 4},
                            [
                                self.ui.Label({"Text": "Scale"}),
                                self.ui.ComboBox({"ID": "scaleInput"}),
                            ],
                        ),
                    ],
                ),
                self.ui.HGroup(
                    {"Spacing": 20},
                    [
                        self.ui.CheckBox({"ID": "autoImport", "Text": "Import into current project", "Checked": True}),
                        self.ui.CheckBox({"ID": "includeAudio", "Text": "Include audio in generated clip", "Checked": True}),
                        self.ui.CheckBox({"ID": "openFolderAfter", "Text": "Open output folder after render", "Checked": True}),
                    ],
                ),
                self.ui.HGroup(
                    {"Spacing": 8},
                    [
                        self.ui.Button({"ID": "generateButton", "Text": "Generate Waveform Video"}),
                        self.ui.Button({"ID": "closeButton", "Text": "Close"}),
                    ],
                ),
                self.ui.Label({"Text": "Status"}),
                self.ui.TextEdit(
                    {
                        "ID": "logOutput",
                        "ReadOnly": True,
                        "Weight": 1,
                        "PlaceholderText": "Render progress and errors will appear here.",
                    }
                ),
            ],
        )

    def _seed_defaults(self) -> None:
        width, height, fps = _infer_defaults(self.context.project)
        self.items["outputDir"].Text = str(DEFAULT_OUTPUT_DIR)
        self.items["widthInput"].Text = str(width)
        self.items["heightInput"].Text = str(height)
        self.items["fpsInput"].Text = f"{fps:g}"
        self.items["colorInput"].Text = DEFAULT_COLOR

        self.items["modeInput"].AddItems(["cline", "line", "p2p", "point"])
        self.items["modeInput"].CurrentText = DEFAULT_MODE
        self.items["scaleInput"].AddItems(["sqrt", "lin", "log", "cbrt"])
        self.items["scaleInput"].CurrentText = DEFAULT_SCALE

        project_name = "No active project"
        if self.context.project is not None:
            try:
                project_name = self.context.project.GetName()
            except Exception:
                pass
        self.log(f"Ready. Current project: {project_name}")
        self.log("Choose an audio file. The video can stay silent because the waveform is generated from the selected audio source.")

    def _wire_events(self) -> None:
        self.window.On["waveformWindow"].Close = self._on_close
        self.window.On["browseAudio"].Clicked = self._on_browse_audio
        self.window.On["browseOutput"].Clicked = self._on_browse_output
        self.window.On["openOutput"].Clicked = self._on_open_output
        self.window.On["generateButton"].Clicked = self._on_generate
        self.window.On["closeButton"].Clicked = self._on_close

    def log(self, message: str) -> None:
        self.items["logOutput"].Append(message)
        self.window.Update()
        self.window.Repaint()

    def _on_close(self, _event) -> None:
        self.dispatcher.ExitLoop()

    def _on_browse_audio(self, _event) -> None:
        chosen = _choose_path("file", "Select an audio file")
        if chosen:
            self.items["audioPath"].Text = chosen

    def _on_browse_output(self, _event) -> None:
        chosen = _choose_path("dir", "Select an output folder")
        if chosen:
            self.items["outputDir"].Text = chosen

    def _on_open_output(self, _event) -> None:
        output_dir = Path(self.items["outputDir"].Text.strip() or str(DEFAULT_OUTPUT_DIR)).expanduser()
        output_dir.mkdir(parents=True, exist_ok=True)
        _open_folder(output_dir)

    def _read_settings(self) -> RenderSettings:
        audio_text = self.items["audioPath"].Text.strip()
        if not audio_text:
            raise ValueError("Choose an audio file first.")

        audio_path = Path(audio_text).expanduser()
        if not audio_path.exists():
            raise ValueError(f"Audio file does not exist: {audio_path}")

        output_dir_text = self.items["outputDir"].Text.strip() or str(DEFAULT_OUTPUT_DIR)
        output_dir = Path(output_dir_text).expanduser()
        width = _safe_int(self.items["widthInput"].Text.strip(), "Width")
        height = _safe_int(self.items["heightInput"].Text.strip(), "Height")
        fps = _safe_float(self.items["fpsInput"].Text.strip(), "FPS")
        color = _normalize_color(self.items["colorInput"].Text.strip() or DEFAULT_COLOR)

        mode = self.items["modeInput"].CurrentText or DEFAULT_MODE
        scale = self.items["scaleInput"].CurrentText or DEFAULT_SCALE

        return RenderSettings(
            audio_path=audio_path,
            output_dir=output_dir,
            width=width,
            height=height,
            fps=fps,
            color=color,
            mode=mode,
            scale=scale,
            auto_import=bool(self.items["autoImport"].Checked),
            include_audio=bool(self.items["includeAudio"].Checked),
            open_folder=bool(self.items["openFolderAfter"].Checked),
            preset=DEFAULT_PRESET,
            auto_place=False,
            track_name=DEFAULT_TRACK_NAME,
            composite_mode=COMPOSITE_NONE,
            composite_video_path=None,
        )

    def _set_busy(self, busy: bool) -> None:
        self.items["generateButton"].Enabled = not busy
        self.items["browseAudio"].Enabled = not busy
        self.items["browseOutput"].Enabled = not busy
        self.items["openOutput"].Enabled = not busy
        self.window.Update()

    def _on_generate(self, _event) -> None:
        self._set_busy(True)
        try:
            self._generate_waveform()
        except Exception as exc:
            self.log(f"Error: {exc}")
            self.log(_truncate_log(traceback.format_exc()))
        finally:
            self._set_busy(False)

    def _generate_waveform(self) -> None:
        settings = self._read_settings()
        ffmpeg_bin = _find_ffmpeg()
        if ffmpeg_bin is None:
            raise RuntimeError("ffmpeg was not found. Install it first, for example with: brew install ffmpeg")

        settings.output_dir.mkdir(parents=True, exist_ok=True)
        output_path = _build_output_path(settings)
        command = _build_ffmpeg_command(ffmpeg_bin, settings, output_path)

        self.log(f"Using ffmpeg: {ffmpeg_bin}")
        self.log(f"Rendering waveform video to: {output_path}")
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

        self.log(f"Render finished: {output_path.name}")

        if settings.auto_import:
            import_message, _imported_item = _import_into_media_pool(self.context.project, output_path)
            self.log(import_message)

        if settings.open_folder:
            _open_folder(settings.output_dir)

    def run(self) -> None:
        self.window.Show()
        self.dispatcher.RunLoop()
        self.window.Hide()


def main() -> int:
    try:
        context = _load_resolve_context()
        app = WaveformOverlayApp(context)
        app.run()
        return 0
    except Exception as exc:
        print(f"{APP_TITLE}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())