#!/usr/bin/env python3
"""Select a compact, consistently ordered final tag set."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path


PREFIX_TO_CATEGORY = {
    "类型_": "type",
    "空间_": "space",
    "风格_": "style",
    "形态_": "form",
    "材质_": "material",
    "视角_": "view",
    "场景_": "scene",
    "光线_": "light",
}
PRIMARY_ORDER = [
    "type",
    "space",
    "style",
    "form",
    "material",
    "view",
    "scene",
    "light",
]
EXTRA_ORDER = [
    ("material", 1),
    ("space", 1),
    ("style", 1),
    ("scene", 1),
    ("form", 1),
    ("material", 2),
]


def category_for(tag: str) -> str | None:
    for prefix, category in PREFIX_TO_CATEGORY.items():
        if tag.startswith(prefix):
            return category
    return None


def finalize(tags: list[str], max_tags: int) -> list[str]:
    grouped = {category: [] for category in PRIMARY_ORDER}
    for tag in tags:
        category = category_for(tag)
        if category and tag not in grouped[category]:
            grouped[category].append(tag)

    selected = [
        grouped[category][0]
        for category in PRIMARY_ORDER
        if grouped[category]
    ]
    for category, index in EXTRA_ORDER:
        if len(selected) >= max_tags:
            break
        values = grouped[category]
        if len(values) > index and values[index] not in selected:
            selected.append(values[index])
    return selected[:max_tags]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("source_jsonl", type=Path)
    parser.add_argument("output_jsonl", type=Path)
    parser.add_argument("--max-tags", type=int, default=10)
    args = parser.parse_args()
    if args.max_tags < 1:
        raise ValueError("--max-tags must be positive")

    output_records = []
    with args.source_jsonl.open("r", encoding="utf-8") as stream:
        for line in stream:
            record = json.loads(line)
            if record.get("status") != "ok":
                continue
            output_records.append(
                {
                    "id": record["id"],
                    "name": record.get("name", ""),
                    "existing_tags": record.get("existing_tags", []),
                    "final_tags": finalize(
                        record.get("suggested_tags", []),
                        args.max_tags,
                    ),
                    "all_candidate_tags": record.get("suggested_tags", []),
                    "prompt_tokens": record.get("prompt_tokens", 0),
                    "output_tokens": record.get("output_tokens", 0),
                    "elapsed_seconds": record.get("elapsed_seconds", 0),
                }
            )

    args.output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with args.output_jsonl.open("w", encoding="utf-8") as stream:
        for record in output_records:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")

    tag_distribution = Counter(
        len(record["final_tags"]) for record in output_records
    )
    frequency = Counter(
        tag for record in output_records for tag in record["final_tags"]
    )
    low_tag_records = [
        {
            "id": record["id"],
            "name": record["name"],
            "tag_count": len(record["final_tags"]),
            "final_tags": record["final_tags"],
        }
        for record in output_records
        if len(record["final_tags"]) < 6
    ]
    total = len(output_records)
    summary = {
        "record_count": total,
        "minimum_tags": min(
            (len(record["final_tags"]) for record in output_records),
            default=0,
        ),
        "maximum_tags": max(
            (len(record["final_tags"]) for record in output_records),
            default=0,
        ),
        "average_tags": round(
            sum(len(record["final_tags"]) for record in output_records)
            / max(total, 1),
            3,
        ),
        "tag_count_distribution": dict(sorted(tag_distribution.items())),
        "top_tags": frequency.most_common(60),
        "low_tag_records": low_tag_records,
        "prompt_tokens": sum(
            record["prompt_tokens"] for record in output_records
        ),
        "output_tokens": sum(
            record["output_tokens"] for record in output_records
        ),
        "elapsed_seconds": round(
            sum(record["elapsed_seconds"] for record in output_records),
            3,
        ),
    }
    summary_path = args.output_jsonl.with_suffix(".summary.json")
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
