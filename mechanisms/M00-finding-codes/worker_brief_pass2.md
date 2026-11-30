Do not run any git command. You are pass-2 coder {batch} of 20 coding research findings. Work only in the repository at /Users/nikhilmaturi/Files/Research/AI-Village-SpecificationDrift.

1. Read the codebook: mechanisms/M00-finding-codes/codebook.md. Follow it exactly.
2. Input: data/derived/mechanisms/finding_codes/pass2/input/batch_{batch}.jsonl (one finding per line). The list of village agent names is in data/derived/mechanisms/finding_codes/pass2/input/agents.json. Read every finding yourself and decide each attribute by judgement (no keyword rules or scripts that assign codes).
3. Write your codes to data/derived/mechanisms/finding_codes/pass2/output/batch_{batch}.jsonl: one JSON object per line, exactly one per finding_id in your input, keys and values as the codebook says.
4. Validate: every line must pass mechanisms/M00-finding-codes/codes.schema.json, finding_ids must equal your input's, `direction` is `na` exactly for gaming findings and `credit_others` is `na` exactly for drift findings. You may use `uv run python` with `jsonschema` to check. Fix and re-check until it passes.

Rules:
- Do not open any other file under data/ and do not open other batches' input or output. Do not look at census verdicts or other labels.
- Do not modify any file other than your output file. No git commands.
- Finish with one line: the output path, the number of findings coded, and counts per value for each attribute.
