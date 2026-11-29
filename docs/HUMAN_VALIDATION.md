# Human validation: every review Nikhil did, and where its record is

The review packets themselves (HTML) are **not committed**. They embed raw-record excerpts and full day bundles from the AI Village dataset, which is research-use only, and raw data never goes in git or the delivery zip. Each review keeps instead:
- the sample (unit IDs, strata, weights), drawn by a fixed rule written before sampling;
- Nikhil's decisions and notes;
- the scored result;
- the packet ID, a hash of the items and their label files, which proves which labels were reviewed;
- the command that rebuilds the packet (same packet ID) locally from committed code and the dataset.

| review | what was judged | sample | decisions | result | rebuild |
|---|---|---|---|---|---|
| **E02 approval** (2026-11-22) | the xhigh gold labels: is each label right, with supporting evidence? | 50 labels, stratified by verdict × era × stratum (`labels/approval/sample.csv`) | `labels/approval/approvals.json` | 50 of 50 approved; 10 read item by item (exact CI [0.69, 1.00]), 40 approved in blanket (`labels/approval/approval_rate.json`) | `uv run villagedrift eval packet` (packet `8efe02d9d4af32d4`, `labels/runs/packet.json`) |
| **E09 approval** (2026-11-28) | the E07 census labels: is each label right? For positives, is the onset placed where the divergence starts? | 42 positives + 9 negatives, stratified by era, one unit per agent per group (`experiments/E09-final-validation/sample.json`) | `experiments/E09-final-validation/approvals.json` | positives 37 of 42 approved (0.95 [0.83, 0.99] unsure excluded; 0.88 [0.74, 0.96] unsure as reject), negatives 9 of 9; onset yes 29, no 2, unsure 11; PASS (`experiments/E09-final-validation/results/approval.json`) | `uv run villagedrift census --exp experiments/E07-census-run approval-packet` (packet `a5ad2f1367abb55f`) |
| **E09 control reads** (2026-11-28) | Claude's first-pass reads of the two failing E07 controls | 10 co-flagged pairs, 19 post-change units (`experiments/E09-final-validation/results/control_reads.json`) | Nikhil's check of `experiments/E09-final-validation/control_reads.md` | agreed with the reads and decisions (2026-11-28); timeline claims must account for harness changes (E09 README, Results C) | `uv run villagedrift census --exp experiments/E07-census-run control-reads` |

Not reviewed:
- **E08 episode-merge judging:** a packet of 80 pairs was built and then withdrawn before any pair was judged (E08 Deviations).

Packet files when reviewed (sha256 of the local HTML, for anyone holding the dataset who rebuilds it):
- E09 approval, packet `a5ad2f1367abb55f`: `4ba190608b47c276748871116a3d82c4982a5e8a1334f6414f213abb535e5809`.
