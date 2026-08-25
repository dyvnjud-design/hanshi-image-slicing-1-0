#!/usr/bin/env python3
"""Slice a vertically stacked activity page into named JPEG modules."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from PIL import Image


def parse_modules(value: str, source_height: int) -> list[tuple[str, int, int]]:
    modules: list[tuple[str, int, int]] = []
    previous_bottom = 0
    for item in value.split(","):
        parts = item.strip().rsplit(":", 2)
        if len(parts) != 3:
            raise ValueError(f"Invalid module: {item!r}. Expected name:top:bottom.")
        name, top_text, bottom_text = parts
        if not name:
            raise ValueError("Module names cannot be empty.")
        try:
            top, bottom = int(top_text), int(bottom_text)
        except ValueError as exc:
            raise ValueError(f"Module coordinates must be integers: {item!r}") from exc
        if top < 0 or bottom <= top or bottom > source_height:
            raise ValueError(f"Module range outside source image: {item!r}")
        if modules and top < previous_bottom:
            raise ValueError(f"Module ranges overlap or are out of order: {item!r}")
        modules.append((name, top, bottom))
        previous_bottom = bottom
    if not modules:
        raise ValueError("At least one module is required.")
    return modules


def safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", name).strip(" .")
    if not cleaned:
        raise ValueError(f"Module name cannot become an empty filename: {name!r}")
    return cleaned


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Source page image")
    parser.add_argument("--output-dir", required=True, type=Path, help="New output directory")
    parser.add_argument("--modules", required=True, help="Comma-separated name:top:bottom ranges in source coordinates")
    parser.add_argument("--width", type=int, default=1125, help="Target page width (default: 1125)")
    parser.add_argument("--quality", type=int, default=80, help="JPEG quality 1-95 (default: 80)")
    args = parser.parse_args()

    if args.width <= 0:
        parser.error("--width must be positive")
    if not 1 <= args.quality <= 95:
        parser.error("--quality must be between 1 and 95")
    if not args.input.is_file():
        parser.error(f"Input file does not exist: {args.input}")
    if args.output_dir.exists():
        parser.error(f"Refusing to overwrite existing output directory: {args.output_dir}")

    with Image.open(args.input) as opened:
        source = opened.convert("RGB")
    source_width, source_height = source.size
    modules = parse_modules(args.modules, source_height)

    scale = args.width / source_width
    if source_width != args.width:
        target_height = round(source_height * scale)
        page = source.resize((args.width, target_height), Image.Resampling.LANCZOS)
    else:
        page = source
    _, target_height = page.size

    scaled_modules: list[tuple[str, int, int]] = []
    for name, top, bottom in modules:
        scaled_top = max(0, min(round(top * scale), target_height))
        scaled_bottom = max(scaled_top + 1, min(round(bottom * scale), target_height))
        scaled_modules.append((name, scaled_top, scaled_bottom))

    # Exclude the hero module so its key visual does not bias the background color.
    background_start = scaled_modules[0][2] if len(scaled_modules) > 1 else 0
    sample = page.crop((0, background_start, args.width, target_height))
    reduced_sample = sample.resize((min(args.width, 375), max(1, min(sample.height, 1200))))
    pixels = reduced_sample.get_flattened_data() if hasattr(reduced_sample, "get_flattened_data") else reduced_sample.getdata()
    background_rgb, _ = Counter(pixels).most_common(1)[0]

    args.output_dir.mkdir(parents=True, exist_ok=False)
    outputs = []
    for index, (name, top, bottom) in enumerate(scaled_modules, start=1):
        output_path = args.output_dir / f"{index:02d}-{safe_filename(name)}.jpeg"
        page.crop((0, top, args.width, bottom)).save(
            output_path, "JPEG", quality=args.quality, subsampling=2, optimize=True
        )
        with Image.open(output_path) as exported:
            outputs.append({"name": name, "path": str(output_path), "width": exported.width, "height": exported.height, "format": exported.format})

    result = {
        "source": str(args.input),
        "source_size": [source_width, source_height],
        "target_width": args.width,
        "jpeg_quality": args.quality,
        "background_hex": "#{:02X}{:02X}{:02X}".format(*background_rgb),
        "background_rgb": list(background_rgb),
        "outputs": outputs,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        raise SystemExit(2)
