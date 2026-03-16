#!/usr/bin/env python3
from __future__ import annotations

import importlib
import os
import platform
import re
import shutil
import subprocess
import sys
import traceback
from dataclasses import dataclass
from datetime import datetime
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
SCRIPT_FILENAME = "WaveformOverlayGenerator.py"
MAC_RESOLVE_API_MODULES = (
    "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting/Modules",
)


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


def _build_output_path(settings: RenderSettings) -> Path:
    stem = settings.audio_path.stem.strip() or "audio"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return settings.output_dir / f"{stem}_waveform_{stamp}.mov"


def _build_ffmpeg_command(ffmpeg_bin: str, settings: RenderSettings, output_path: Path) -> list[str]:
    filter_complex = (
        f"color=c=black@0.0:s={settings.width}x{settings.height}:r={settings.fps},format=rgba[bg];"
        f"[0:a]aformat=channel_layouts=mono,showwaves=s={settings.width}x{settings.height}:mode={settings.mode}:"
        f"rate={settings.fps}:scale={settings.scale}:colors={settings.color},"
        f"format=rgba,colorkey=0x000000:0.015:0.0[wave];"
        f"[bg][wave]overlay=shortest=1:format=auto,format=rgba[v]"
    )
    command = [
        ffmpeg_bin,
        "-hide_banner",
        "-y",
        "-i",
        str(settings.audio_path),
        "-filter_complex",
        filter_complex,
        "-map",
        "[v]",
        "-c:v",
        "qtrle",
        "-pix_fmt",
        "argb",
    ]

    if settings.include_audio:
        command.extend(["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k"])
    else:
        command.append("-an")

    command.append(str(output_path))
    return command


def _import_into_media_pool(project: Optional[object], output_path: Path) -> str:
    if project is None:
        return "No active project was available, so the clip was generated but not imported."

    media_pool = project.GetMediaPool()
    if media_pool is None:
        return "The clip was generated, but Resolve did not expose a Media Pool for import."

    try:
        imported = media_pool.ImportMedia([str(output_path)])
    except Exception as exc:
        return f"The clip was generated, but import failed: {exc}"

    if imported:
        return "Generated clip imported into the current project's Media Pool."
    return "The clip was generated, but Resolve returned no imported Media Pool items."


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
                        self.ui.CheckBox({"ID": "includeAudio", "Text": "Include audio in generated clip", "Checked": False}),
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
            import_message = _import_into_media_pool(self.context.project, output_path)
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