#!/usr/bin/env python3
"""Create a contact sheet for visual QA of analysis records."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def load_records(path: Path, limit: int) -> list[dict]:
    records = []
    with path.open("r", encoding="utf-8") as stream:
        for line in stream:
            record = json.loads(line)
            if record.get("status") == "ok":
                records.append(record)
            if len(records) >= limit:
                break
    return records


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("results_jsonl", type=Path)
    parser.add_argument("output_image", type=Path)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--columns", type=int, default=4)
    args = parser.parse_args()

    records = load_records(args.results_jsonl, args.limit)
    if not records:
        raise ValueError("No successful records found")

    cell_width = 500
    cell_height = 360
    image_height = 280
    rows = (len(records) + args.columns - 1) // args.columns
    sheet = Image.new(
        "RGB",
        (args.columns * cell_width, rows * cell_height),
        "white",
    )
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=16)

    for index, record in enumerate(records):
        row, column = divmod(index, args.columns)
        left = column * cell_width
        top = row * cell_height
        with Image.open(record["preview_path"]) as source:
            image = source.convert("RGB")
            image.thumbnail(
                (cell_width - 16, image_height - 16),
                Image.Resampling.LANCZOS,
            )
        image_left = left + (cell_width - image.width) // 2
        image_top = top + 8 + (image_height - 16 - image.height) // 2
        sheet.paste(image, (image_left, image_top))
        text = (
            f"{index + 1:02d}  {record['id']}\n"
            f"{record.get('name', '')[:42]}"
        )
        draw.multiline_text(
            (left + 8, top + image_height),
            text,
            fill="black",
            font=font,
        )
        draw.rectangle(
            (left, top, left + cell_width - 1, top + cell_height - 1),
            outline="#888888",
            width=1,
        )

    args.output_image.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(args.output_image, format="JPEG", quality=90)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
