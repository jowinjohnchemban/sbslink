"""Build standalone sbslink executables with PyInstaller.

    pip install pyinstaller
    python packaging/build.py            # from host/

Output: host/dist/sbslink-gui[.exe] (windowed) and host/dist/sbslink[.exe] (console).
Used by .github/workflows/release.yml; also works locally on Windows and Linux.
"""

from __future__ import annotations

import sys
from pathlib import Path

import PyInstaller.__main__

HERE = Path(__file__).resolve().parent
HOST = HERE.parent


def build(script: str, name: str, windowed: bool) -> None:
    args = [
        str(HERE / script),
        "--name", name,
        "--onefile",
        "--noconfirm",
        "--clean",
        "--paths", str(HOST),
        "--collect-submodules", "sbslink",
        "--distpath", str(HOST / "dist"),
        "--workpath", str(HOST / "build" / name),
        "--specpath", str(HOST / "build"),
    ]
    if windowed:
        args.append("--windowed")
    PyInstaller.__main__.run(args)


if __name__ == "__main__":
    build("sbslink_gui.py", "sbslink-gui", windowed=True)
    build("sbslink_cli.py", "sbslink", windowed=False)
    print("Built:", *sorted(p.name for p in (HOST / "dist").iterdir()), file=sys.stderr)
