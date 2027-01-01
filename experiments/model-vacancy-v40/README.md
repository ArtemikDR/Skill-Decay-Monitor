# v40 — independent vacancy-demand benchmark and category-transfer audit

No production files or model changed. This research has two distinct targets. Neither meets the 86% precision AND recall release gate. The user-reported v41 archive and per-row evaluation CSV were not accessible in the connected repository or saved files at the time of this run, so v41 itself was not reproduced.

## Independent external benchmark: actual advertised skill mentions

Data: Drushchak & Romanyshyn (2024), [Introducing the Djinni Recruitment Dataset](https://aclanthology.org/2024.unlp-1.2/), [English job descriptions](https://huggingface.co/datasets/lang-uk/recruitment-dataset-job-descriptions-english), MIT licence as stated by the authors. Pinned file URL, SHA-256 and exact monthly sample sizes are in `source_manifest.json`. This represents the Ukrainian tech market, significantly influenced by international hiring, **not Russia**. The paper describes publication month/year, not day-level measurements. We accessed job descriptions only (no candidate CVs, contacts or names exported); only code, manifest and aggregate evaluation statistics are committed. The source file and derived panels remain out of Git.

141,897 unique synthetic posting IDs; 96,737 usable technical-category descriptions across 44 months, Jan 2020–Aug 2023. September 2023 excluded because the last month may be incomplete. 285 mapped skills in the existing v32 vocabulary, conservative exclusion of ambiguous English tokens, case rules and category list explicit in the extraction code. A text mention is not necessarily a job requirement; category mix, language and war-era market shifts limit external validity. No salary or Russian geography is inferred. Repeated/reposted ads with different synthetic IDs may not be deduplicated.

Target: next complete calendar quarter's share of technical postings mentioning a skill vs the latest complete quarter. Decline means >10% **relative** drop; stable includes ±10%; rise >10%. Eligibility: at least 30 prior mentions, 500 prior postings, available lag. No filtering by future count. Use calendar quarters, including zero mentions, and enforce contiguous monthly coverage. Only completed outcomes at forecast time are in training. Choose between fixed balanced logistic and HGB on 2022; compare persistence (previous observed change) and stable baseline; test Q1–Q2 2023. A separate fixed logistic stress audit excludes the target technology category from training in every year. Subsets still have their past observed shares as predictors. This is temporal holdout inside an independent data source, not a held-out SO period.

2023 test: 176 skill-quarter rows, 55 observed declines. Development-picked logistic: **25 TP, 35 FP, 30 FN; precision 41.67%, recall 45.45%, Macro-F1 48.54%**. Persistence: 8 TP, 30 FP, 47 FN; precision 21.05%, recall 14.55%, Macro-F1 31.18%. HGB (not selected): 26/26/29; precision 50%, recall 47.27%, Macro-F1 50.50%. Whole-category-out logistic: 26/34/29; precision 43.33%, recall 47.27%, Macro-F1 48.33%. The candidate improves over persistence on this independent target, but does not support a reliable commercial warning or prove a comparable survey forecast.

## Original survey population transfer diagnostic

Same 437 v32 rows (2024–26, 79 real declines). One fixed balanced logistic model, source-year observations only, no fitted category label-rate/residual features. Time-forward training and separate group exclusion across all past years for each target category. No held-out target-year outcome used for training or model selection. Because this historical dataset has already been viewed, neither is an independent final validation. Compare exact same rows with v32 and persistence (previous observed annual share change, stable if unavailable).

| Method | TP | FP | FN | Precision | Recall | Macro-F1 |
|---|---:|---:|---:|---:|---:|---:|
| v32 | 43 | 71 | 36 | 37.72% | 54.43% | 53.47% |
| persistence | 17 | 39 | 62 | 30.36% | 21.52% | 36.45% |
| logistic time-forward | 54 | 156 | 25 | 25.71% | 68.35% | 39.26% |
| logistic time-and-category held out | 48 | 153 | 31 | 23.88% | 60.76% | 38.48% |

2026 whole-category-out: 28 TP, 48 FP, 10 FN, 36.84% precision, 73.68% recall, Macro-F1 32.42%; v32 24/14/14, 63.16% for both, F1 67.06%. This supports the need for category-transfer evaluation, not deploying the new classifier. Results by held-out category are in `survey_transfer_metrics.json`.

## Reproduction

Fetch the pinned source file listed in `source_manifest.json`; validate its SHA-256. From project root:

```sh
python experiments/model-vacancy-v40/build_panel.py /tmp/izlom-djinni.parquet
python experiments/model-vacancy-v40/backtest.py
python experiments/model-vacancy-v40/audit_survey_transfer.py
python -m pytest -q
```

External benchmark run used Python 3.12, pandas 2.2.3, NumPy 2.3.5, pyarrow 25.0.1, scikit-learn 1.8.0. Survey audit used the existing v39 environment (scikit-learn 1.9.1, CatBoost 1.2.10 for module import). Tests: 297 passed, including a future-window label perturbation test and missing-month rejection. Do not mix external quarterly vacancy outcomes with annual global SO outcomes. Keep known test periods out of future tuning, and reserve an untouched comparable outcome set for the final gate.
