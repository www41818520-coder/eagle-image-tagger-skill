# Eagle MCP write procedure

## Discover and inspect

Use Eagle MCP folder tools to resolve the folder ID. Then use:

- `item_count({folders:[folderId]})` for the total;
- `item_get({folders:[folderId], limit:1, fullDetails:true})` to inspect a file path;
- `item_get({ids:[...], fullDetails:true})` for pilot verification.

Derive the local library images directory from an item's path ending in:

```text
<library-name>.eagle.library\images\<item-id>.info\<file>
```

## Group additive writes

Read finalized JSONL records shaped as:

```json
{"id":"ITEM_ID","final_tags":["风格_现代","材质_玻璃幕墙"]}
```

Normalize each group key with a sorted copy of `final_tags`. Collect IDs sharing the same key and call:

```text
item_add_tags({ids: group.ids, tags: group.tags})
```

Do not use a full item update for tags because it may replace existing tags.

## Pilot

1. Write ten items.
2. Retrieve the same ten with full details.
3. Confirm:
   - every expected standardized tag exists;
   - pre-existing tags remain;
   - folder membership and names are unchanged.

## Full write

- Use bounded concurrency, typically 8.
- Treat additive writes as idempotent.
- Record failed groups and retry only those groups.
- Avoid printing complete item payloads unless diagnosing a failure.

## Verification

Select representative high-, medium-, and low-frequency final tags. For each tag:

```text
item_count({folders:[folderId], tags:[tag]})
```

Compare the result with the local final-summary frequency. Exact agreement provides stronger evidence than a success response alone.
