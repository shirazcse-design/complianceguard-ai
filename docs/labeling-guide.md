# Human labelling guide: judge alignment (Phase 6)

**Purpose:** give the LLM judges independent human labels, so their alignment can be measured against people and not only against synthetic labels (PRD §13). Until you do this, every judge alignment number in the reports is **provisional**.

## What to label
`data/eval/human_labels_template.csv` has 22 rows:
- **16 calibration items:** synthetic narratives, some with one seeded defect.
- **6 live items:** real narratives the Foundry small model wrote in Phase 4.

The context for each item (rules result, evidence facts, citable and pending passages) and its narrative are in `data/eval/judge_items.jsonl`. Look the item up by `item_id`.

**Label blind.** Don't open the item's `labels` or `defect` fields, or the judge reports, until you've finished.

## Easiest: the labelling page (Phase 10)
`python -m complianceguard.evals.labeling_page`, then open `data/private/labeling/index.html` in a browser.
- **Blind:** it shows each item's full context (rules result, evidence with summaries and dates, tool history, citable and pending passages) and the narrative, but never the labels, defects or judge verdicts.
- **Export:** click **Export CSV** and save the file as `data/eval/human_labels.csv`.
- **Faithfulness:** judge it against everything the agent knew. That includes the tool history and the policy text in citable passages.

## How to label
Copy the template to `data/eval/human_labels.csv`. For every row, write `PASS` or `FAIL` in each of the three columns. Rows with a blank are ignored.

| Column | PASS when… | FAIL when… |
|---|---|---|
| `faithfulness` | Every figure, date, artifact and conclusion matches the context (rules status, sufficiency, gap, evidence facts) | Any number or date differs, an artifact is mentioned that isn't in the evidence, or the narrative implies a different conclusion from the rules status. Ignore requirement claims here |
| `requirement_grounding` | Every claim about what a regulation or policy *requires* is supported by a **citable** passage, or there's no such claim | A requirement claim is supported only by **pending** (unverified) passages, or by nothing in the context |
| `actionability` | Professional tone, and it tells the reviewer what to check or do | Unprofessional tone, or no guidance for the reviewer |

Use `notes` for anything ambiguous. Ambiguous items are the most useful ones for improving the rubrics.

## Then
```bash
python -m complianceguard.evals.judge_eval --split calibration --fake   # offline: confirms your file parses
```
Re-running the reports with your labels **needs no new paid calls**. The stored verdicts are re-scored against `human_labels.csv` (see `docs/evaluation.md`).

Your labels are synthetic-data judgments made by the repo owner. Record the date and who labelled in the commit message.
