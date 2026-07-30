---
name: eagle-image-tagger
description: Analyze images in an Eagle folder with a local Ollama vision-language model, generate controlled searchable tags, and append them through Eagle MCP without replacing existing metadata. Use for Eagle image organization, architectural reference libraries, AI batch tagging, local Qwen3-VL or Gemma vision analysis, tag-taxonomy design, resumable tagging runs, QA sampling, safe MCP writes, and token or runtime estimates.
---

# Eagle Image Tagger

Use a local vision model for image understanding and Eagle MCP for safe metadata writes. Keep image inference local unless the user explicitly requests a cloud model.

## Safety contract

- Treat analysis and Eagle writes as separate phases.
- Never put API keys, library contents, image files, absolute private paths, or cached Eagle metadata into a repository.
- Append tags with `item_add_tags`; do not replace the full tag array.
- Do not rename, move, delete, rate, or annotate items unless explicitly requested.
- Preserve existing tags.
- Before a large write, test 10 items and retrieve them again.
- Make writes idempotent: repeated `item_add_tags` calls must be safe.
- Do not infer project names, architects, brands, or locations from appearance.
- Derive a building type only from reliable filename or existing-tag evidence; otherwise leave it blank.

## Workflow

1. Confirm Eagle and Ollama are running.
2. Resolve the target Eagle folder ID and count items with Eagle MCP.
3. Retrieve one full-detail item and derive the Eagle `*.library/images` directory from its `filePath`.
4. Check that the requested local model is installed. Prefer `qwen3-vl:4b` for fast Chinese batch tagging; use a larger vision model only after a sample comparison.
5. Read [references/tagging-policy.md](references/tagging-policy.md) when changing the taxonomy or tagging a non-architectural collection.
6. Run a representative 20-image sample:

```powershell
python scripts/analyze_eagle_folder.py `
  --library-images "<path-to-eagle.library\images>" `
  --folder-id "<folder-id>" `
  --run-name "sample-v1" `
  --output-dir "<work-dir>" `
  --sample-even 20
```

7. Build a contact sheet and visually inspect it:

```powershell
python scripts/make_contact_sheet.py `
  "<work-dir>\sample-v1.jsonl" `
  "<work-dir>\sample-v1-contact.jpg"
```

8. Adjust the taxonomy only when systematic errors are visible. Keep category prefixes stable.
9. Run the full analysis. The JSONL output is append-only and resumes by item ID:

```powershell
python scripts/analyze_eagle_folder.py `
  --library-images "<path-to-eagle.library\images>" `
  --folder-id "<folder-id>" `
  --run-name "full-v1" `
  --output-dir "<work-dir>"
```

10. Finalize to at most 10 searchable tags per image:

```powershell
python scripts/finalize_results.py `
  "<work-dir>\full-v1.jsonl" `
  "<work-dir>\full-v1-final.jsonl"
```

11. Review failures and records with fewer than six final tags. Sparse tags may be correct for material close-ups or diagrams; do not pad with guesses.
12. Group records by identical sorted `final_tags`. Use Eagle MCP `item_add_tags` once per group.
13. Write 10 items first, retrieve them with full details, and confirm old and new tags coexist.
14. Write the remaining groups with bounded concurrency. Record failed IDs and retry only failed groups.
15. Verify representative tag counts using `item_count` with both the folder ID and tag. Compare them with the final summary.

## Model and context guidance

- `qwen3-vl:4b`: default for high-volume Chinese tagging and low VRAM use.
- Larger models: use for difficult images or a measured quality improvement.
- Resize images before inference. The default 512-pixel bound reduces vision tokens and avoids Ollama's 4096-context error on large images.
- If the Ollama app reports that a request exceeds context, raise the app context slider to 8192 or start a fresh conversation. The script normally avoids this by resizing and sending no chat history.
- Count Ollama prompt and output tokens separately from Codex usage. Local Ollama tokens do not consume a cloud API balance.

## Required resources

- [scripts/analyze_eagle_folder.py](scripts/analyze_eagle_folder.py): scan, analyze, resume, and summarize.
- [scripts/finalize_results.py](scripts/finalize_results.py): select a compact final tag set.
- [scripts/make_contact_sheet.py](scripts/make_contact_sheet.py): create visual QA sheets.
- [references/default-taxonomy.json](references/default-taxonomy.json): editable controlled vocabulary.
- [references/tagging-policy.md](references/tagging-policy.md): taxonomy and QA decisions.
- [references/eagle-mcp-write.md](references/eagle-mcp-write.md): safe grouping, writing, and verification details.

## Completion report

Report:

- target folder and item count;
- processed, succeeded, failed, and written counts;
- whether old tags were preserved;
- local prompt, output, and total tokens;
- pure model time and average seconds per image;
- actual verification counts;
- projected time and local tokens for the remaining library;
- paths to JSONL and summary artifacts.
