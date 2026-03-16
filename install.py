#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import stat
import shutil
import sys
from pathlib import Path


SCRIPT_NAME = "WaveformOverlayGenerator.py"
MAC_USER_SCRIPTS_ROOT = Path.home() / "Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts"
MAC_WORKFLOW_DIR = Path("/Library/Application Support/Blackmagic Design/DaVinci Resolve/Workflow Integration Plugins")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Install the Waveform Overlay Generator into DaVinci Resolve.")
    parser.add_argument(
        "--mode",
        choices=("scripts", "workflow"),
        default="scripts",
        help="Install into the per-user Scripts menu or the system Workflow Integrations folder.",
    )
    return parser.parse_args()


def _script_destinations(mode: str) -> list[Path]:
    if mode == "workflow":
        return [MAC_WORKFLOW_DIR]

    return [
        MAC_USER_SCRIPTS_ROOT / "Utility",
        MAC_USER_SCRIPTS_ROOT / "Edit",
    ]


def _make_executable(path: Path) -> None:
    current_mode = path.stat().st_mode
    path.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def main() -> int:
    args = parse_args()
    source = Path(__file__).with_name(SCRIPT_NAME)
    if not source.exists():
        print(f"Missing source script: {source}", file=sys.stderr)
        return 1

    destination_roots = _script_destinations(args.mode)

    try:
        installed_paths: list[Path] = []
        for destination_root in destination_roots:
            destination_root.mkdir(parents=True, exist_ok=True)
            destination = destination_root / SCRIPT_NAME
            shutil.copy2(source, destination)
            _make_executable(destination)
            installed_paths.append(destination)
    except PermissionError:
        print(
            f"Permission denied while writing to {destination_roots[0]}. "
            "Re-run with elevated privileges if you are installing into Workflow Integrations.",
            file=sys.stderr,
        )
        return 1

    for installed_path in installed_paths:
        print(f"Installed {SCRIPT_NAME} to {installed_path}")

    if args.mode == "scripts":
        print("Open DaVinci Resolve and run it from Workspace > Scripts > Edit or Workspace > Scripts > Utility.")
    else:
        print("Open DaVinci Resolve and run it from Workspace > Workflow Integrations.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())