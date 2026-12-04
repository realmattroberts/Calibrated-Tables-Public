"""Fail if the packaged folder contains a network library or asks for admin.

    python scripts/check_dist.py

Run after PyInstaller. Looks at file names in dist/ and at the exe bytes for
the embedded manifest (asInvoker, never requireAdministrator).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "Calibrated Tables"
EXE = DIST / "Calibrated Tables.exe"

# Substrings of collected file names. Qt6Network.dll is a network stack even
# if no Python code imports it; _socket.pyd / _ssl.pyd are the stdlib sockets.
FORBIDDEN = (
    "qt6network",
    "qt6websockets",
    "qt6webengine",
    "qt6webchannel",
    "_socket.pyd",
    "_ssl.pyd",
    "libssl",
    "libcrypto",
    "winhttp",
    "wininet",
)


def main() -> int:
    if not EXE.is_file():
        print(f"missing {EXE}", file=sys.stderr)
        return 1
    bad = []
    for path in DIST.rglob("*"):
        if not path.is_file():
            continue
        name = path.name.lower()
        if any(tok in name for tok in FORBIDDEN):
            bad.append(str(path.relative_to(DIST)))
    blob = EXE.read_bytes()

    def embedded(text: str) -> bool:
        return text.encode("ascii") in blob or text.encode("utf-16le") in blob

    if embedded("requireAdministrator"):
        bad.append("exe manifest requests requireAdministrator")
    if not embedded("asInvoker"):
        bad.append("exe manifest does not request asInvoker")
    if bad:
        print("dist check failed:", file=sys.stderr)
        for item in bad:
            print(" ", item, file=sys.stderr)
        return 1
    print(f"dist check ok ({EXE})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
