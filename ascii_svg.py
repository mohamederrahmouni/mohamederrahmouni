#!/usr/bin/env python3
"""
ascii_svg.py — turn an image into a self-typing ASCII-art SVG.

Usage:
    python3 ascii_svg.py                 # auto-detect image in ~/Downloads/ascii
    python3 ascii_svg.py path/to/img.jpg  # use a specific image instead
    python3 ascii_svg.py -w 120           # override character width (default 100)

Workflow:
    1. Make sure a folder ~/Downloads/ascii exists (this script creates it
       if missing).
    2. Drop any image into it (jpg/png/bmp/gif/webp/tiff).
    3. Run this script with no arguments.
    4. It finds the image, converts it to ASCII, and writes an animated
       SVG (<imagename>_ascii.svg) into the same folder.

The SVG uses only SMIL (<animate>/<set>) so it "types itself" out line by
line — including when embedded in a GitHub README via
![alt](path/to/file_ascii.svg) or <img src="...">.

Dependencies: Pillow only.
"""

import argparse
import sys
from pathlib import Path

from PIL import Image

# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

DEFAULT_WIDTH_CHARS = 100      # ~100 characters wide
CHAR_ASPECT = 0.55             # width/height correction so ASCII isn't stretched
ROW_DURATION = 0.12            # seconds each row takes to "type" itself
CELL_W = 9                     # px per character cell (layout grid, not true font metrics)
CELL_H = 18
PADDING = 20                   # px margin around the art

BG_COLOR = "#0d1117"           # dark background
FG_COLOR = "#c9d1d9"           # light monospace text
CURSOR_COLOR = "#7ee787"       # bright accent for the typing cursor
FONT_STACK = "SFMono-Regular, Consolas, 'Liberation Mono', Menlo, monospace"

# Dark -> light ramp. Index 0 = darkest pixel = densest glyph.
# Last entry is a space, so the brightest pixels become blank space
# and let the dark background show through cleanly.
RAMP = "@#%*+=-:. "

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".tiff", ".tif"}


# --------------------------------------------------------------------------
# Image -> ASCII grid
# --------------------------------------------------------------------------

def image_to_ascii_rows(image_path: Path, width_chars: int) -> list[str]:
    img = Image.open(image_path).convert("L")  # grayscale
    orig_w, orig_h = img.size

    cols = width_chars
    rows = max(1, int((orig_h / orig_w) * cols * CHAR_ASPECT))

    small = img.resize((cols, rows), Image.LANCZOS)
    pixels = small.load()

    ramp_len = len(RAMP)
    lines = []
    for y in range(rows):
        chars = []
        for x in range(cols):
            brightness = pixels[x, y]  # 0 (black) .. 255 (white)
            idx = min(ramp_len - 1, (brightness * ramp_len) // 256)
            chars.append(RAMP[idx])
        lines.append("".join(chars))
    return lines


# --------------------------------------------------------------------------
# ASCII grid -> animated SVG
# --------------------------------------------------------------------------

def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_svg(rows: list[str]) -> str:
    n_rows = len(rows)
    n_cols = max(len(r) for r in rows) if rows else 0

    svg_w = n_cols * CELL_W + PADDING * 2
    svg_h = n_rows * CELL_H + PADDING * 2
    row_w = n_cols * CELL_W

    total_duration = n_rows * ROW_DURATION

    parts = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{svg_w}" height="{svg_h}" viewBox="0 0 {svg_w} {svg_h}">'
    )
    parts.append(f'<rect x="0" y="0" width="{svg_w}" height="{svg_h}" fill="{BG_COLOR}"/>')
    parts.append(
        f'<style>text{{font-family:{FONT_STACK};font-size:{CELL_H * 0.82:.1f}px;'
        f'fill:{FG_COLOR};}}</style>'
    )

    defs = ["<defs>"]
    rows_markup = []

    for i, row_text in enumerate(rows):
        cell_top = PADDING + i * CELL_H
        baseline = cell_top + CELL_H * 0.78
        begin = i * ROW_DURATION

        clip_id = f"clip{i}"
        defs.append(
            f'<clipPath id="{clip_id}">'
            f'<rect x="{PADDING}" y="{cell_top}" width="0" height="{CELL_H}">'
            f'<animate attributeName="width" from="0" to="{row_w}" '
            f'begin="{begin:.3f}s" dur="{ROW_DURATION:.3f}s" '
            f'fill="freeze" calcMode="linear"/>'
            f'</rect>'
            f'</clipPath>'
        )

        text_content = _esc(row_text) if row_text.strip() else "&#160;" * len(row_text)
        rows_markup.append(
            f'<g clip-path="url(#{clip_id})">'
            f'<text x="{PADDING}" y="{baseline:.1f}" xml:space="preserve" '
            f'textLength="{row_w}" lengthAdjust="spacingAndGlyphs">{text_content}</text>'
            f'</g>'
        )

    defs.append("</defs>")
    parts.extend(defs)
    parts.extend(rows_markup)

    # --- typing cursor: sweeps left->right per row, jumps down per row,
    #     then fades out once typing is complete (freeze on the finished art).
    cursor_parts = [f'<rect x="{PADDING}" y="{PADDING}" width="{CELL_W}" height="{CELL_H * 0.85:.1f}" '
                     f'fill="{CURSOR_COLOR}">']
    for i in range(n_rows):
        cell_top = PADDING + i * CELL_H
        begin = i * ROW_DURATION
        cursor_parts.append(
            f'<animate attributeName="x" from="{PADDING}" to="{PADDING + row_w}" '
            f'begin="{begin:.3f}s" dur="{ROW_DURATION:.3f}s" fill="freeze" calcMode="linear"/>'
        )
        cursor_parts.append(
            f'<set attributeName="y" to="{cell_top}" begin="{begin:.3f}s"/>'
        )
    # gentle blink while typing
    cursor_parts.append(
        f'<animate attributeName="opacity" values="1;0.3;1" dur="0.6s" '
        f'begin="0s" end="{total_duration:.3f}s" repeatCount="indefinite"/>'
    )
    # fade out once the whole thing has been typed -> frozen final art
    cursor_parts.append(
        f'<animate attributeName="opacity" from="1" to="0" '
        f'begin="{total_duration:.3f}s" dur="0.4s" fill="freeze"/>'
    )
    cursor_parts.append("</rect>")
    parts.append("".join(cursor_parts))

    parts.append("</svg>")
    return "\n".join(parts)


# --------------------------------------------------------------------------
# File discovery / CLI
# --------------------------------------------------------------------------

def find_ascii_folder() -> Path:
    folder = Path.home() / "Downloads" / "ascii"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def auto_detect_image(folder: Path) -> Path | None:
    candidates = [
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS
    ]
    if not candidates:
        return None
    # most recently modified = the one just dropped in
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def main():
    parser = argparse.ArgumentParser(description="Convert an image into a self-typing ASCII SVG.")
    parser.add_argument("image", nargs="?", help="Path to an image (optional; auto-detects if omitted)")
    parser.add_argument("-w", "--width", type=int, default=DEFAULT_WIDTH_CHARS,
                         help=f"ASCII width in characters (default {DEFAULT_WIDTH_CHARS})")
    args = parser.parse_args()

    folder = find_ascii_folder()

    if args.image:
        image_path = Path(args.image).expanduser().resolve()
        if not image_path.exists():
            sys.exit(f"Image not found: {image_path}")
    else:
        image_path = auto_detect_image(folder)
        if image_path is None:
            print(f"No image found in {folder}")
            print("Drop an image in there (jpg/png/bmp/gif/webp/tiff) and run this script again.")
            sys.exit(1)
        print(f"Auto-detected: {image_path.name}")

    rows = image_to_ascii_rows(image_path, args.width)
    svg = build_svg(rows)

    out_path = image_path.with_name(image_path.stem + "_ascii.svg")
    out_path.write_text(svg, encoding="utf-8")

    print(f"Saved: {out_path}")
    print(f"Grid: {len(rows[0]) if rows else 0} x {len(rows)} characters")


if __name__ == "__main__":
    main()
