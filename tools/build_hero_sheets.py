#!/usr/bin/env python3
"""Build transparent produce cut-out sheets for the homepage hero."""

import argparse
from io import BytesIO
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = ROOT / "tools" / "hero_src"
OUTPUT_ROOT = ROOT / "static" / "images" / "hero"
PREVIEW_ROOT = ROOT / "tools" / "hero_previews"
PRODUCE = ("tomato", "mango", "spinach", "brinjal")
SHEET_SIZE = 2048
CELL_SIZE = SHEET_SIZE // 2
MAX_WEBP_BYTES = 600 * 1024
SUPPORTED_SUFFIXES = {".jpg", ".jpeg", ".png"}


def _alpha_bounds(image):
    alpha = np.asarray(image.getchannel("A"))
    ys, xs = np.nonzero(alpha)
    if not len(xs):
        raise ValueError("the image contains no visible pixels")
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def _remove_background(image, path):
    alpha_min, _ = image.getchannel("A").getextrema()
    if path.suffix.lower() == ".png" and alpha_min < 255:
        return image

    try:
        from rembg import remove
    except ImportError as error:
        raise RuntimeError(
            f"{path.name} has no transparency. Install optional rembg or provide "
            "an already-transparent PNG."
        ) from error

    result = remove(image)
    if isinstance(result, bytes):
        result = Image.open(BytesIO(result))
    elif isinstance(result, np.ndarray):
        result = Image.fromarray(result)
    if not isinstance(result, Image.Image):
        raise TypeError(f"rembg returned an unsupported image type for {path.name}")
    return result.convert("RGBA")


def _prepare_photo(path, max_item_size):
    with Image.open(path) as source:
        image = source.convert("RGBA")
    image = _remove_background(image, path)
    left, top, right, bottom = _alpha_bounds(image)
    image = image.crop((left, top, right, bottom))
    image.thumbnail((max_item_size, max_item_size), Image.Resampling.LANCZOS)
    return image


def _sheet_item_bounds(sheet, cell_index):
    cell_x = (cell_index % 2) * CELL_SIZE
    cell_y = (cell_index // 2) * CELL_SIZE
    alpha = np.asarray(sheet.crop((cell_x, cell_y, cell_x + CELL_SIZE, cell_y + CELL_SIZE)).getchannel("A"))
    ys, xs = np.nonzero(alpha)
    if not len(xs):
        raise ValueError(f"sheet cell {cell_index + 1} is empty")
    left, top = int(xs.min()) + cell_x, int(ys.min()) + cell_y
    right, bottom = int(xs.max()) + 1 + cell_x, int(ys.max()) + 1 + cell_y
    return [left, top, right - left, bottom - top]


def _write_webp(sheet, output_path):
    encoded = BytesIO()
    quality_used = 85
    for quality in (85, 82, 80, 78, 75, 72, 70, 65, 60):
        encoded.seek(0)
        encoded.truncate()
        sheet.save(encoded, format="WEBP", quality=quality, method=6)
        quality_used = quality
        if encoded.tell() <= MAX_WEBP_BYTES:
            break
    output_path.write_bytes(encoded.getvalue())
    return output_path.stat().st_size, quality_used


def _write_preview(sheet, path):
    checker = Image.new("RGBA", sheet.size, "#f5f5f5")
    draw = ImageDraw.Draw(checker)
    square = 64
    for y in range(0, SHEET_SIZE, square):
        for x in range(0, SHEET_SIZE, square):
            if (x // square + y // square) % 2:
                draw.rectangle((x, y, x + square - 1, y + square - 1), fill="#d9d9d9")
    checker.alpha_composite(sheet)
    path.parent.mkdir(parents=True, exist_ok=True)
    checker.convert("RGB").save(path, format="PNG", optimize=True)


def build_sheet(name, preview):
    source_dir = SOURCE_ROOT / name
    photos = sorted(
        (path for path in source_dir.iterdir() if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES),
        key=lambda path: path.name.casefold(),
    )
    if len(photos) != 4:
        raise ValueError(
            f"{source_dir} must contain exactly four .jpg, .jpeg or .png files "
            f"(found {len(photos)}). Files sort by name; the first is the hero item."
        )

    sheet = Image.new("RGBA", (SHEET_SIZE, SHEET_SIZE), (0, 0, 0, 0))
    item_bounds = []
    for index, photo in enumerate(photos):
        padding = 56 if index == 0 else 144
        max_item_size = CELL_SIZE - padding * 2
        item = _prepare_photo(photo, max_item_size)
        cell_x = (index % 2) * CELL_SIZE
        cell_y = (index // 2) * CELL_SIZE
        x = cell_x + (CELL_SIZE - item.width) // 2
        y = cell_y + (CELL_SIZE - item.height) // 2
        sheet.alpha_composite(item, (x, y))
        item_bounds.append(_sheet_item_bounds(sheet, index))

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    output_path = OUTPUT_ROOT / f"{name}.webp"
    size, quality = _write_webp(sheet, output_path)
    if size > MAX_WEBP_BYTES:
        print(f"Warning: {output_path.name} is {size / 1024:.1f} KiB; the 600 KiB target was not met.")
    print(f"{output_path.name}: {size / 1024:.1f} KiB (quality {quality})")

    if preview:
        preview_path = PREVIEW_ROOT / f"{name}.png"
        _write_preview(sheet, preview_path)
        print(f"Preview: {preview_path.relative_to(ROOT)}")

    return {"file": output_path.name, "items": item_bounds}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="write checkerboard PNG previews")
    args = parser.parse_args(argv)

    missing_dirs = [SOURCE_ROOT / name for name in PRODUCE if not (SOURCE_ROOT / name).is_dir()]
    if missing_dirs:
        print(
            "No hero source photos are configured. Add four licensed photos per folder under "
            "tools/hero_src/{tomato,mango,spinach,brinjal}/. Use transparent PNGs or install "
            "optional rembg; no images will be downloaded or generated.",
            file=sys.stderr,
        )
        return 1

    try:
        sheets = {name: build_sheet(name, args.preview) for name in PRODUCE}
    except (OSError, TypeError, ValueError, RuntimeError) as error:
        print(f"Could not build hero sheets: {error}", file=sys.stderr)
        return 1

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    metadata_path = OUTPUT_ROOT / "sheets.json"
    metadata_path.write_text(json.dumps(sheets, indent=2) + "\n", encoding="utf-8")
    print(f"Metadata: {metadata_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
