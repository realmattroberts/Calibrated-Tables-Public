"""Regenerate the bundled TTF fonts from the woff2 files already in assets/fonts.

    python scripts/make_brand_assets.py

The app icon and logo marks in assets/ are the files the build ships.
"""
from pathlib import Path

from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"

for woff in (ASSETS / "fonts").glob("*.woff2"):
    font = TTFont(woff)
    font.flavor = None
    font.save(woff.with_suffix(".ttf"))
    print("font", woff.with_suffix(".ttf").name)
