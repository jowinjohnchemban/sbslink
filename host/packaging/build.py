"""Build standalone sbslink executables with PyInstaller.

    pip install pyinstaller
    python packaging/build.py            # from host/

Output: host/dist/sbslink-gui[.exe] (windowed) and host/dist/sbslink[.exe] (console).
Used by .github/workflows/release.yml; also works locally on Windows and Linux.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import PyInstaller.__main__

HERE = Path(__file__).resolve().parent
HOST = HERE.parent
sys.path.insert(0, str(HOST))
from sbslink import __version__  # noqa: E402

DIST = Path(os.environ.get("SBSLINK_DIST", HOST / "dist"))  # override if an old exe is running

VERSION_INFO = """\
VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'SBSLink contributors'),
      StringStruct('FileDescription', '{desc}'),
      StringStruct('FileVersion', '{v}'),
      StringStruct('InternalName', '{name}'),
      StringStruct('LegalCopyright', 'Copyright (c) 2026 SBSLink contributors. MIT License.'),
      StringStruct('OriginalFilename', '{name}.exe'),
      StringStruct('ProductName', 'SBSLink'),
      StringStruct('ProductVersion', '{v}'),
      StringStruct('Comments', 'Talk to any smart battery BMS over SMBus. https://github.com/jowinjohnchemban/sbslink')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def version_file(name: str, desc: str) -> Path:
    nums = [int(x) for x in __version__.split(".")[:3] if x.isdigit()]
    t = tuple((nums + [0, 0, 0, 0])[:4])
    path = HOST / "build" / f"{name}-version.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(VERSION_INFO.format(t=t, v=__version__, name=name, desc=desc), encoding="utf-8")
    return path


def build(script: str, name: str, windowed: bool, desc: str) -> None:
    args = [
        str(HERE / script),
        "--name", name,
        "--onefile",
        "--noconfirm",
        "--clean",
        "--paths", str(HOST),
        "--collect-submodules", "sbslink",
        "--collect-data", "sbslink",           # GUI icon (sbslink/assets)
        "--icon", str(HERE / "sbslink.ico"),
        "--version-file", str(version_file(name, desc)),
        "--distpath", str(DIST),
        "--workpath", str(HOST / "build" / name),
        "--specpath", str(HOST / "build"),
    ]
    if windowed:
        args.append("--windowed")
    PyInstaller.__main__.run(args)


if __name__ == "__main__":
    build("sbslink_gui.py", "sbslink-gui", windowed=True, desc="SBSLink - smart battery BMS tool")
    build("sbslink_cli.py", "sbslink", windowed=False, desc="SBSLink command-line tool")
    print("Built:", *sorted(p.name for p in DIST.iterdir()), file=sys.stderr)
