# Approval packet

`packet.html` is the static review packet for E02's approval sample (`experiments/E02-eval-set`). Open it in a browser, mark each item approve / reject / unsure with a note, then click **Download approvals.json** and save it as `labels/approval/approvals.json`.

It embeds raw-record excerpts and full day bundles, so it is gitignored. Rebuild it from the frozen labels with `uv run villagedrift eval packet`. The sampled items are in `labels/approval/sample.csv`.
