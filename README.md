# Waveform Overlay Generator for DaVinci Resolve 20

This project generates transparent waveform video overlays from any audio file, including the case where your video clip has no embedded audio and the sound lives in a separate file.

The main workflow is a standalone macOS launcher that opens a file picker, renders a transparent waveform `.mov` with `ffmpeg`, and lets you import that file into DaVinci Resolve manually. On systems where DaVinci Resolve scripting is available, the project can also connect to Resolve directly, but that is optional.

## What it does

- Generates a transparent `.mov` waveform clip from a separate audio file.
- Works even when DaVinci Resolve does not expose scripting menus.
- Lets you choose the waveform size, frame rate, color, mode, and scale.
- Can include or exclude the audio track in the generated clip.
- Can import the generated clip back into the current Resolve project when Resolve scripting is available.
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
4. Terminal starts and begins rendering the waveform clip.
5. Do not close Terminal while it is rendering.
6. The job is complete only when you see a line like:

```text
Render finished: Ep0_waveform_20260316_144705.mov
```

7. Until you see `Render finished: ...`, wait.
8. After that, the output folder should open automatically.
9. Import the generated `.mov` file into DaVinci Resolve manually.
10. Place the waveform clip on a video track above your footage.
11. Keep your original audio on the timeline underneath.

## What You Will See

If Resolve scripting is not available on your build, you may see this message:

```text
Could not connect to a running DaVinci Resolve session. Running in standalone mode instead.
The waveform clip will still be rendered, but you may need to import it into Resolve manually.
```

That is fine. It means the render is still working, but the final clip will need to be imported into Resolve by hand.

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

This does the same thing as the `.command` launcher: it lets you select the audio file, renders the waveform clip, and leaves you with a `.mov` that you import into Resolve manually.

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
- The generated video codec is QuickTime Animation (`qtrle`) with alpha, which Resolve imports reliably but can create fairly large files.
- QuickTime Player may refuse to open the generated `.mov` even when DaVinci Resolve imports and plays it correctly.
- This project does not currently auto-place the generated clip on the timeline; you position it where you want after import.
- The workflow confirmed in practice is: run `LaunchWaveformOverlay.command`, wait for `Render finished: ...`, then import the generated `.mov` into Resolve manually.

## Next improvements

- Auto-place the imported waveform clip on a dedicated top video track at the playhead.
- Add presets for bars, mirrored waveforms, and channel-separated stereo styles.
- Add an option to composite directly over a selected video clip.