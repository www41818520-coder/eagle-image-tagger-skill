#!/usr/bin/env python3
"""Analyze images in one Eagle folder with a local Ollama vision model.

This script only produces JSONL candidates. It never writes to Eagle.
"""

from __future__ import annotations

import argparse
import base64
import json
import time
from collections import Counter
from io import BytesIO
from pathlib import Path
from typing import Any

import requests
from PIL import Image


DEFAULT_TAXONOMY = (
    Path(__file__).resolve().parent.parent
    / "references"
    / "default-taxonomy.json"
)
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}


def load_config(path: Path) -> dict[str, Any]:
    config = json.loads(path.read_text(encoding="utf-8"))
    required = {
        "taxonomy",
        "category_limits",
        "category_prefix",
        "legacy_type_map",
    }
    missing = required.difference(config)
    if missing:
        raise ValueError(f"Taxonomy is missing keys: {sorted(missing)}")
    return config


def build_prompt(
    name: str,
    existing_tags: list[str],
    config: dict[str, Any],
) -> str:
    rows = []
    for category, tags in config["taxonomy"].items():
        minimum, maximum = config["category_limits"][category]
        limit = str(maximum) if minimum == maximum else f"{minimum}-{maximum}"
        rows.append(f"{category}（{limit}）：{','.join(tags)}")

    output = {
        **{category: [] for category in config["taxonomy"]},
        "uncertain": [],
    }
    return "\n".join(
        [
            "你是视觉资料管理员。识别图片并生成用于 Eagle 检索的规范标签。",
            "只能从给定词表选择，绝对不得创造新标签。",
            "类型只有在文件名或旧标签有可靠证据时才选；仅凭外观不得猜测。",
            "若旧标签已明确类型，必须沿用，不得改成其他类型。",
            "除类型外，旧标签仅作辅助，视觉内容优先。",
            "相近概念只选最准确的一个；不确定则留空。",
            f"文件名：{name}",
            f"旧标签：{json.dumps(existing_tags, ensure_ascii=False)}",
            *rows,
            "严格输出 JSON 对象，各字段为标签数组，不要解释：",
            json.dumps(output, ensure_ascii=False, separators=(",", ":")),
        ]
    )


def load_folder_items(
    library_images: Path,
    folder_id: str,
    cache_path: Path,
    refresh: bool,
) -> list[dict[str, Any]]:
    if cache_path.exists() and not refresh:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(cached, list):
            return cached

    items: list[dict[str, Any]] = []
    for metadata_path in library_images.glob("*.info/metadata.json"):
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if folder_id not in metadata.get("folders", []):
            continue
        metadata["_info_dir"] = str(metadata_path.parent)
        items.append(metadata)

    items.sort(key=lambda item: (item.get("btime", 0), item.get("id", "")))
    cache_path.write_text(
        json.dumps(items, ensure_ascii=False),
        encoding="utf-8",
    )
    return items


def find_preview(item: dict[str, Any]) -> Path:
    info_dir = Path(item["_info_dir"])
    thumbnails = sorted(info_dir.glob("*_thumbnail.*"))
    if thumbnails:
        return thumbnails[0]

    expected = info_dir / f"{item.get('name', '')}.{item.get('ext', '')}"
    if expected.exists():
        return expected

    candidates = sorted(
        path
        for path in info_dir.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )
    if candidates:
        return candidates[0]
    raise FileNotFoundError(f"No readable image in {info_dir}")


def image_as_base64(path: Path, image_size: int) -> str:
    with Image.open(path) as source:
        source.seek(0)
        image = source.convert("RGB")
        image.thumbnail(
            (image_size, image_size),
            Image.Resampling.LANCZOS,
        )
        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=88, optimize=True)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def parse_model_json(message: dict[str, Any]) -> dict[str, Any]:
    raw = message.get("content") or message.get("thinking") or ""
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.removeprefix("```json").removeprefix("```")
        raw = raw.removesuffix("```").strip()
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("Model response is not a JSON object")
    return parsed


def validate_tags(
    parsed: dict[str, Any],
    name: str,
    existing_tags: list[str],
    config: dict[str, Any],
) -> tuple[list[str], list[str]]:
    tags: list[str] = []
    notes: list[str] = []
    taxonomy = config["taxonomy"]

    for category in taxonomy:
        raw_values = parsed.get(category, [])
        if not isinstance(raw_values, list):
            raw_values = []
            notes.append(f"{category}:not_array")

        allowed = set(taxonomy[category])
        valid: list[str] = []
        for value in raw_values:
            if not isinstance(value, str):
                continue
            normalized = value
            if normalized not in allowed:
                normalized = f"{config['category_prefix'][category]}_{value}"
            if normalized in allowed and normalized not in valid:
                valid.append(normalized)
                if normalized != value:
                    notes.append(f"normalized:{value}")
            else:
                notes.append(f"rejected:{value}")

        minimum, maximum = config["category_limits"][category]
        if len(valid) > maximum:
            notes.append(f"{category}:trimmed")
            valid = valid[:maximum]
        if len(valid) < minimum:
            notes.append(f"{category}:missing")
        tags.extend(valid)

    context = [*existing_tags, name]
    mapped_type = None
    legacy_type_map = config["legacy_type_map"]
    for keyword in sorted(legacy_type_map, key=len, reverse=True):
        if any(keyword in value for value in context):
            mapped_type = legacy_type_map[keyword]
            break

    tags = [tag for tag in tags if not tag.startswith("类型_")]
    if mapped_type:
        tags.insert(0, mapped_type)
        notes.append("type:forced_from_context")
    else:
        notes.append("type:removed_without_context")
    return tags, notes


def analyze_item(
    item: dict[str, Any],
    config: dict[str, Any],
    model: str,
    ollama_url: str,
    image_size: int,
    timeout: int,
) -> dict[str, Any]:
    preview = find_preview(item)
    payload = {
        "model": model,
        "stream": False,
        "think": False,
        "messages": [
            {
                "role": "user",
                "content": build_prompt(
                    item.get("name", ""),
                    item.get("tags", []),
                    config,
                ),
                "images": [image_as_base64(preview, image_size)],
            }
        ],
        "format": "json",
        "options": {"temperature": 0, "seed": 42},
    }

    started = time.perf_counter()
    response = requests.post(ollama_url, json=payload, timeout=timeout)
    elapsed = time.perf_counter() - started
    response.raise_for_status()
    result = response.json()
    parsed = parse_model_json(result["message"])
    tags, notes = validate_tags(
        parsed,
        item.get("name", ""),
        item.get("tags", []),
        config,
    )
    return {
        "id": item["id"],
        "name": item.get("name", ""),
        "ext": item.get("ext", ""),
        "existing_tags": item.get("tags", []),
        "suggested_tags": tags,
        "validation_notes": notes,
        "preview_path": str(preview),
        "elapsed_seconds": round(elapsed, 3),
        "prompt_tokens": result.get("prompt_eval_count", 0),
        "output_tokens": result.get("eval_count", 0),
        "model_total_duration_ns": result.get("total_duration", 0),
    }


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records = []
    with path.open("r", encoding="utf-8") as stream:
        for line in stream:
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def select_even(items: list[dict[str, Any]], count: int) -> list[dict[str, Any]]:
    count = min(count, len(items))
    if count <= 0:
        return []
    if count == 1:
        return [items[len(items) // 2]]
    indexes = {
        round(index * (len(items) - 1) / (count - 1))
        for index in range(count)
    }
    return [items[index] for index in sorted(indexes)]


def write_summary(
    results_path: Path,
    folder_id: str,
    model: str,
    total_items: int,
) -> Path:
    records = load_records(results_path)
    successful = [record for record in records if record.get("status") == "ok"]
    failed = [record for record in records if record.get("status") == "error"]
    tag_counts = Counter(
        tag for record in successful for tag in record.get("suggested_tags", [])
    )
    elapsed = sum(record.get("elapsed_seconds", 0) for record in successful)
    summary = {
        "model": model,
        "target_folder_id": folder_id,
        "folder_item_count": total_items,
        "processed_ok": len(successful),
        "processed_error": len(failed),
        "prompt_tokens": sum(
            record.get("prompt_tokens", 0) for record in successful
        ),
        "output_tokens": sum(
            record.get("output_tokens", 0) for record in successful
        ),
        "elapsed_seconds": round(elapsed, 3),
        "average_seconds_per_item": round(
            elapsed / max(len(successful), 1),
            3,
        ),
        "top_tags": tag_counts.most_common(60),
        "failed_ids": [record.get("id") for record in failed],
    }
    summary_path = results_path.with_suffix(".summary.json")
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return summary_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--library-images", required=True, type=Path)
    parser.add_argument("--folder-id", required=True)
    parser.add_argument("--run-name", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--model", default="qwen3-vl:4b")
    parser.add_argument(
        "--ollama-url",
        default="http://127.0.0.1:11434/api/chat",
    )
    parser.add_argument("--taxonomy", type=Path, default=DEFAULT_TAXONOMY)
    parser.add_argument("--image-size", type=int, default=512)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--sample-even", type=int, default=0)
    parser.add_argument("--refresh-cache", action="store_true")
    parser.add_argument("--visible", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.library_images.is_dir():
        raise NotADirectoryError(args.library_images)
    if args.image_size < 128:
        raise ValueError("--image-size must be at least 128")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    results_path = args.output_dir / f"{args.run_name}.jsonl"
    cache_path = args.output_dir / f"folder-items-{args.folder_id}.json"
    config = load_config(args.taxonomy)
    items = load_folder_items(
        args.library_images,
        args.folder_id,
        cache_path,
        args.refresh_cache,
    )
    completed = {
        record["id"]
        for record in load_records(results_path)
        if record.get("status") == "ok" and record.get("id")
    }
    pending = [item for item in items if item.get("id") not in completed]
    if args.sample_even:
        pending = select_even(pending, args.sample_even)
    elif args.limit:
        pending = pending[: args.limit]

    start_event = {
        "event": "start",
        "folder_items": len(items),
        "already_completed": len(completed),
        "to_process": len(pending),
        "model": args.model,
        "results_path": str(results_path),
    }
    print(json.dumps(start_event, ensure_ascii=False), flush=True)

    for index, item in enumerate(pending, start=1):
        try:
            record = analyze_item(
                item,
                config,
                args.model,
                args.ollama_url,
                args.image_size,
                args.timeout,
            )
            record["status"] = "ok"
        except Exception as exc:
            record = {
                "status": "error",
                "id": item.get("id"),
                "name": item.get("name", ""),
                "error": f"{type(exc).__name__}: {exc}",
            }
        append_jsonl(results_path, record)
        progress = {
            "event": "progress",
            "index": index,
            "total": len(pending),
            "id": item.get("id"),
            "status": record["status"],
            "seconds": record.get("elapsed_seconds"),
            "tag_count": len(record.get("suggested_tags", [])),
        }
        print(json.dumps(progress, ensure_ascii=False), flush=True)
        if args.visible:
            print(
                f"[{index:04d}/{len(pending):04d}] "
                f"{record['status'].upper():5s} "
                f"{record.get('elapsed_seconds', '-')}s "
                f"{item.get('name', '')}",
                flush=True,
            )

    summary_path = write_summary(
        results_path,
        args.folder_id,
        args.model,
        len(items),
    )
    print(
        json.dumps(
            {"event": "complete", "summary_path": str(summary_path)},
            ensure_ascii=False,
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
