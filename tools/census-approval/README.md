# Census approval packet (E09 B)

`packet.html` is the static review packet for E09's human approval sample (`experiments/E09-final-validation`): 42 final positives and 9 final negatives from the E07 census. Open it in a browser and mark each item approve / reject / unsure. For each positive, also answer the onset check (yes / no / unsure) and add a note for any reject, unsure or "no". Then click **Download approvals.json** and save it as `experiments/E09-final-validation/approvals.json`.

It embeds raw-record excerpts and day bundles, so it is gitignored. Rebuild it with `uv run villagedrift census --exp experiments/E07-census-run approval-packet`. The sampled items are in `experiments/E09-final-validation/sample.json`. All human reviews are listed in `docs/HUMAN_VALIDATION.md`.
