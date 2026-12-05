"""Write the release notes for a version, taken from CHANGELOG.md.

Usage:  python scripts/release_notes.py v1.1.0 notes.md
Exits with an error if CHANGELOG.md has no section for that version.
"""
import re
import sys
from pathlib import Path

version, out_path = sys.argv[1], sys.argv[2]
changelog = (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text(
    encoding="utf-8"
)
m = re.search(
    rf"^## {re.escape(version)}\s*$(.*?)(?=^## |\Z)", changelog, re.M | re.S
)
if not m:
    sys.exit(f"CHANGELOG.md has no '## {version}' section")

notes = (
    "### Download\n"
    "- **`Paste.Downloader.exe`** — standalone Windows executable, "
    "no Python needed\n\n" + m.group(1).strip() + "\n"
)
Path(out_path).write_text(notes, encoding="utf-8")
