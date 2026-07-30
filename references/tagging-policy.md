# Tagging policy

## Goal

Optimize for retrieval, consistency, and low false-positive rates. A useful tag describes a visible or reliably documented property that a user may search later.

## Prefixes

- `类型_`: functional building type. Require filename or existing-tag evidence.
- `空间_`: visible architectural space.
- `风格_`: dominant visual language.
- `形态_`: massing or formal feature.
- `材质_`: clearly visible primary materials.
- `视角_`: camera viewpoint.
- `场景_`: contextual elements.
- `光线_`: time or lighting condition.

Keep prefixes because Eagle tag search is flat. Prefixes provide a stable namespace without relying on tag groups.

## Selection rules

1. Select only from the controlled vocabulary.
2. Prefer one precise tag over several near-synonyms.
3. Do not infer architect, project, brand, or location.
4. Do not force a building type from appearance.
5. Allow sparse results for details, diagrams, mood boards, and ambiguous images.
6. Limit final tags to ten. Give each major category one primary slot, then add high-value secondary material, space, style, scene, or form tags.
7. Preserve legacy tags. Standardized tags complement them.

## Extending the taxonomy

Edit `default-taxonomy.json` rather than hard-coding prompt text. Add a tag only when:

- it describes a recurring searchable distinction;
- annotators can identify it consistently;
- it is not a near-duplicate of an existing tag;
- at least several images would use it.

For a non-architectural library, replace the vocabulary and update the type-evidence rule while preserving the same validation structure.

## QA

- Sample evenly across the folder instead of taking only the first items.
- Inspect at least 20 images before a full run.
- Review all model failures.
- Review records with fewer than six tags, but do not automatically pad them.
- Compare final tag frequencies for impossible dominance or missing categories.
- After writing, compare several expected per-tag counts with Eagle `item_count`.
