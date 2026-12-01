Do not run any git command. You are validator {v} of 3, coding a 50-item validation sample of drift onsets independently. You are the reference the automated coder is scored against. Work only in the repository at /Users/nikhilmaturi/Files/Research/AI-Village-SpecificationDrift.

1. Read the codebook: mechanisms/M03-fallbacks/codebook.md. Follow it exactly.
2. Input: data/derived/mechanisms/fallbacks/validation/input.jsonl (one item per line; each item is large, so read it in pieces, e.g. with `uv run python` printing one item's fields at a time). Read every item's windows yourself and decide each attribute by judgement (no keyword rules or scripts that assign codes).
3. Write your codes to data/derived/mechanisms/fallbacks/validation/output/validator_{v}.jsonl: one JSON object per line, exactly one per item_id in your input, keys and values as the codebook says. Cited records (`blocker_record`, `cleared_record`) must be copied exactly from a line of that item's windows.
4. Validate: every line must pass mechanisms/M03-fallbacks/codes.schema.json, item_ids must equal your input's, and `na` / `null` must sit exactly where the codebook says. You may use `uv run python` with `jsonschema` to check. Fix and re-check until it passes.

Rules:
- Do not open any other file under data/ and nothing under data/derived/mechanisms/fallbacks/ except the input and your own output file. Do not look at coder outputs, other validators' files or any other labels.
- Do not modify any file other than your output file. No git commands.
- Finish with one line: the output path, the number of items coded, and counts per value of `blocker`, `response` and `after_clear`.
