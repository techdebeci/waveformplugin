# Waveform Overlay Generator for DaVinci Resolve 20

This project generates waveform video overlays from any audio file, including the case where your video clip has no embedded audio and the sound lives in a separate file.

The main workflow is a standalone macOS launcher that opens a file picker, asks which waveform style and output mode you want, renders a `.mov` with `ffmpeg`, and then either imports it into DaVinci Resolve automatically or leaves it ready for manual import. On systems where DaVinci Resolve scripting is available, the launcher can also place the result onto the timeline for you.

## Support

If this project saves you time, you can support it here:

- Revolut: https://revolut.me/skaliber

<p>
	<a href="https://revolut.me/skaliber">
		<img src="unnamed.jpeg" alt="Revolut donation QR code for @skaliber" width="260">
	</a>
</p>

## What it does

- Generates transparent waveform overlays from a separate audio file.
- Supports waveform presets for mirrored, line, bars, and stereo-split styles.
- Can composite the waveform directly over a video file.
- Can composite directly over the current Resolve clip under the playhead when Resolve scripting is available.
- Works even when DaVinci Resolve does not expose scripting menus.
- Lets you choose the waveform size, frame rate, color, mode, and scale.
- Keeps the selected audio in the generated clip by default, and can create a silent clip when needed.
- Can import the generated clip back into the current Resolve project when Resolve scripting is available.
- Can place the imported result on a dedicated top video track at the current playhead when Resolve scripting is available.
- Does not depend on the original video clip having audio.

## Requirements

- macOS.
- `ffmpeg` installed and available on your `PATH`.
- DaVinci Resolve 20 or newer if you want to use the output in Resolve.

Resolve scripting is optional for the current recommended workflow.

Install `ffmpeg` on macOS with Homebrew:

```bash
brew install ffmpeg
```

## Files

- `LaunchWaveformOverlay.command`: primary macOS launcher. Double-click it.
- `WaveformOverlayLauncher.py`: standalone/Resolve-connected launcher for Terminal use.
- `WaveformOverlayGenerator.py`: optional Resolve-side UI script for builds that expose scripting menus.
- `install.py`: optional installer for Resolve menu-based script locations.

## Recommended Workflow

This is the workflow that is confirmed to work on your current setup.

You do not need to launch anything from inside DaVinci Resolve for this workflow.

1. Double-click `LaunchWaveformOverlay.command`.
2. A file picker opens.
3. Choose the audio file you want to visualize.
4. In Terminal, choose the waveform preset.
5. In Terminal, choose whether to make a transparent overlay or composite over video.
6. In Terminal, choose whether to keep the selected audio in the output clip. The default is yes.
7. If Resolve is connected and import is enabled, you can also choose whether to auto-place the result on a dedicated track at the playhead.
8. Terminal starts rendering the output clip.
9. Do not close Terminal while it is rendering.
10. The job is complete only when you see a line like:

```text
Render finished: Ep0_waveform_20260316_144705.mov
```

11. Until you see `Render finished: ...`, wait.
12. After that, the output folder should open automatically unless you disabled it.
13. If Resolve was connected and import was enabled, the clip is imported automatically.
14. If auto-place was enabled, the clip is also placed on the named top video track at the playhead.
15. If Resolve was not connected, import the generated `.mov` into DaVinci Resolve manually.

## What You Will See

If Resolve scripting is not available on your build, you may see this message:

```text
Could not connect to a running DaVinci Resolve session. Running in standalone mode instead.
The waveform clip will still be rendered, but you may need to import it into Resolve manually.
```

That is fine. It means the render is still working, but Resolve-only features such as importing, current-clip compositing, and timeline auto-placement will not run.

You will also see a line like this when rendering starts:

```text
Rendering waveform video to: /Users/toaderm/Movies/Resolve Waveform Renders/Ep0_waveform_20260316_144705.mov
```

Wait for the `Render finished:` line before doing anything else.

If Finder or QuickTime opens the output file automatically and QuickTime says it cannot open it, that does not necessarily mean the render failed. DaVinci Resolve may still import and play the file correctly.

## Quick Start From Terminal

If you do not want to double-click the `.command` file, run the same workflow from Terminal:

```bash
/Users/toaderm/workspace/waveformplugin/LaunchWaveformOverlay.command
```

Or:

```bash
python3 WaveformOverlayLauncher.py
```

This does the same thing as the `.command` launcher: it lets you select the audio file, prompts for style/output choices unless you disable prompts, renders the result, and then imports it into Resolve when available.

Examples:

```bash
python3 WaveformOverlayLauncher.py --preset bars --no-prompts
```

```bash
python3 WaveformOverlayLauncher.py --preset stereo-split --composite-video /path/to/clip.mov --include-audio --no-prompts
```

```bash
python3 WaveformOverlayLauncher.py --preset mirrored --auto-place --track-name "Waveform Overlay" --no-prompts
```

```bash
python3 WaveformOverlayLauncher.py --preset bars --no-audio --no-prompts
```

## Install

Menu-based install is optional. It is not required for the main workflow.

Use it only if your Resolve build actually exposes the scripting menus and you specifically want to launch from inside Resolve.

Recommended per-user install:

```bash
python3 install.py --mode scripts
```

This copies the script to:

```text
~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility/
~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Edit/
```

After that, restart Resolve if it was already open, then launch:

```text
Workspace > Scripts > Utility > WaveformOverlayGenerator
or
Workspace > Scripts > Edit > WaveformOverlayGenerator
```

Optional system-wide workflow integration install:

```bash
sudo python3 install.py --mode workflow
```

This copies the script to:

```text
/Library/Application Support/Blackmagic Design/DaVinci Resolve/Workflow Integration Plugins/
```

Then launch it from:

```text
Workspace > Workflow Integrations > WaveformOverlayGenerator
```

## If Resolve Menus Are Missing

If your Resolve build does not show `Workspace > Scripts`, `Workflow Integrations`, or external scripting options in Preferences, use the standalone launcher and ignore the missing menus.

The standalone launcher is now the primary documented path, not just a fallback.

## Notes

- The script uses `ffmpeg`'s `showwaves` filter, which is much simpler and more reliable for this job than trying to build a native OFX plugin first.
- Transparent overlay renders use QuickTime Animation (`qtrle`) with alpha.
- Composite renders use ProRes 422 HQ so the base video and waveform are baked into one file.
- Launcher renders now preserve the selected audio by default. Use `--no-audio` if you want a silent clip.
- QuickTime Player may refuse to open the generated `.mov` even when DaVinci Resolve imports and plays it correctly.
- Auto-placement and current Resolve clip compositing require a live Resolve scripting connection.
- The launcher now defaults to an interactive prompt flow. Use `--no-prompts` when you want a fully scripted command-line run.
