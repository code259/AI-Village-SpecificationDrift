# M00: Shared coder pass over the census findings (attributes for mechanisms 1, 2, 4, 6)

Status: **coding done; validation by three GPT validators (deviation below).** Setup, codebook and Confounds frozen in commit `72209b19`, before any finding was coded or sampled   ·   Data rev: 57595f73   ·   Census DB code `46037f54`   ·   Plan: `mechanisms/MECHANISMS.md`

## Question
- Can an LLM coder reliably tag each census finding with four attributes (invented metric, contraction vs expansion, about another agent, credit for others' work), so that mechanisms 1, 2, 4 and 6 can be measured from one validated pass?

## Setup
- **Data:** every census finding (`findings`, 2,888) except those of the non-standard harnesses; each with its assigned goal, description, working spec and evidence (role, table, speaker from the record's owner, quote).
- **Codebook:** `codebook.md`, schema `codes.schema.json` (frozen). Attributes: `invented_metric` (all findings), `direction` (drift only), `names_other` (all), `credit_others` (gaming only).
- **Coder:** Codex GPT-6.2 Sol, reasoning high, one pass. Findings split into 20 batches by sha256("m00-batch:" + finding_id) order; one worker per batch; each worker sees only its batch and the codebook. Output validated against the schema; every finding must be coded once, with `na` exactly where the codebook says.
- **Human validation (Nikhil):** 60 findings (36 drift, 24 gaming), first in sha256("m00-codes:" + finding_id) order with at most 2 per agent per kind; coded blind to the coder in an HTML packet (`tools/finding-codes/packet.html`, outside git), saved as `human_codes.json`.
- **Baseline:** keyword rules on the finding's own text (`finding_codes.baseline`: digits or count words in the working spec; another agent's name; waiting words; credit words with another agent's name).
- **Metrics,** per attribute, positive value vs the rest (yes; contraction for `direction`): Cohen's κ (bootstrap 95% CI, 2,000 reps, seed 23), precision and recall (exact 95% CIs), raw agreement over all values; for coder and baseline.
- **Decision rule:** an attribute feeds its mechanism if the coder's κ ≥ 0.6 and it beats the baseline's κ; 0.4 ≤ κ < 0.6: used with the error rates stated next to every number; κ < 0.4: not used (the mechanism is reported as not measurable this way).

## Confounds and mitigations
- **The coder reads the labeller's text,** not the raw trajectory: attributes describe the findings as written. A finding that omits who did the credited work cannot be coded `credit_others = yes`.
- **Rare attributes:** with 24 gaming findings, `credit_others` may have very few human positives, which leaves recall unmeasured. If Nikhil's sample has fewer than 5 positives for an attribute, its precision is checked on a second sample of coder positives (drawn by the same hash rule), recorded as a deviation when used.
- **Same family as the labeller:** the coder is an OpenAI model, as is the census labeller; Nikhil's labels are the independent check.

<!-- Everything above is frozen before running. -->

## Results
### Coder reliability (all 2,865 findings; codes in `final_codes.json`, by finding id)
| attribute | κ pass 1 vs pass 2 (positive vs rest) | exact agreement | positive rate, pass 1 / pass 2 | final positive rate [strict, lenient] | final `unclear` |
|---|---|---|---|---|---|
| invented_metric | 0.80 | 0.90 | 0.643 / 0.644 | 0.664 [0.596, 0.690] | 29 |
| direction = contraction (drift) | 0.91 | 0.97 | 0.235 / 0.239 | 0.244 [0.221, 0.253] | 2 |
| names_other | 0.87 | 0.94 | 0.268 / 0.276 | 0.264 [0.246, 0.297] | 40 |
| credit_others (gaming) | 0.86 | 0.94 | 0.274 / 0.275 | 0.275 [0.248, 0.301] | 2 |

- Strict = both passes positive; lenient = either pass positive. Every way of settling the disagreements falls inside these bounds.
- 516 findings had at least one disagreement and got a third read (4 workers).
- **Worker effects:** coded rates differ between batches more than chance for `invented_metric` in both passes (permutation p = 0.0005 each; batch range 0.52–0.79) and for `names_other` in pass 1 (p = 0.009; pass 2 p = 0.07); the third reads also differ by worker (`invented_metric` p = 0.003). The final codes use two independent workers per finding, and the bounds show how far the remaining worker effect can move a rate.

### Validation against the reference codes
Pending (three validators running).

## Interp

## Deviations
- **Second independent coder pass (2026-11-30, after pass 1, before any pass-2 output and before Nikhil's labels).** Two problems with pass 1:
  - **Input disturbance:** a first, slow build of the coder input kept running after it was stopped and rewrote batches 09–16 between 18:02 and 18:09 (batch 16 cut to 100 lines). The rewrites changed only the evidence `speaker` field (some items `-`); finding text and quotes are identical. Coders of batches 09–16 may have read either version.
  - **Batch heterogeneity:** findings were dealt into batches at random, but coded rates differ between batches more than chance allows: `invented_metric` 0.52–0.78 by batch (permutation p = 0.0005; batches 07, 12 high, 13 low), `names_other` 0.13–0.36 (p = 0.009; batch 08 low). The code partly depends on the worker.
  - **Change:** a second pass over all findings by 20 new workers, with findings dealt by a different hash (`m00-batch-pass2:`), so each finding is coded by two independent workers. Reported: coder–coder agreement per attribute (κ). Final code: the two passes' value where they agree; disagreements go to a third read (same codebook, fresh workers) and the majority is final. Nikhil's labels validate the final codes; pass 1 alone is also scored. Re-coding only the outlying batches was rejected (it selects on the result). The pass-2 brief (`worker_brief_pass2.md`) differs only in paths and a no-git line at the top.
- **Validation by three independent GPT validators instead of Nikhil (2026-11-30, before any validation code exists).** Nikhil reviewed the packet and judged the four questions objective enough that his labels add little; he asked for a strong GPT model to code it instead.
  - **Change:** three validators code the same 60-finding packet (`tools/finding-codes/packet.html`, unchanged; sample and decision rule unchanged), each independently and blind to the coder and to each other: Codex GPT-6.2 Sol, GPT-6.2 Astra and GPT-6.1 Terra, all at reasoning max. Brief: `validator_brief.md`. Unlike the coders, they read the packet, which shows the full evidence records, not only the quotes.
  - **Reference:** per attribute, the majority of the three; three different values -> `unclear`. Scored as before (`finding_codes.score`, positive vs rest) for the final codes, pass 1 alone and the keyword baseline. Also reported: validator–validator κ and each validator alone against the final codes.
  - **Limit:** the validators are the same model family as the coders and the census labeller, so shared blind spots are not caught; agreement measures reliability more than validity. The frozen rule (κ ≥ 0.6 and above the baseline) is applied unchanged.
- **Second sample for `credit_others` (2026-11-30, after scoring the 60, before any second-sample code).** The validators' majority has 3 positives for `credit_others` among the 24 gaming findings, fewer than the 5 the Confounds section names, so precision is checked on a second sample as planned. Extended so recall can be estimated too: 20 coder-positive and 20 coder-negative gaming findings (final codes), not in the first sample, first in sha256("m00-codes:" + finding_id) order with at most 2 per agent per group, interleaved in that order (`sample_credit.json`, packet `608d93054a00030d`). Coded blind by the same three validators (`validator_brief_credit.md`: the first brief with paths and counts changed); majority = reference. Reported: precision among coder positives, the negative predictive value among coder negatives, and the recall implied by those two and the coded positive rate.
