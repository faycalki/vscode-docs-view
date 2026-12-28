"""Expand the versioned reference snapshot for development and release packaging."""
from pathlib import Path
import zipfile

root = Path(__file__).resolve().parents[1] / "reference"
with zipfile.ZipFile(root / "bundled.zip") as archive:
    for old in (root / "data").glob("*.gz"):  # A pack can have fewer parts than it had before.
        if old.name not in archive.namelist():
            old.unlink()
    archive.extractall(root / "data")
