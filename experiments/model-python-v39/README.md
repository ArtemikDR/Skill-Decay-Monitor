# v39: Python package downloads as a leading signal (research only)

Source: [Python Packaging User Guide](https://packaging.python.org/en/latest/guides/analyzing-pypi-package-downloads/) describes free access via [ClickPy](https://github.com/ClickHouse/clickpy). Read-only documented demo endpoint; query and SHA-256 in `manifest.json`. No per-download raw data, private records, or API credentials were accessed. Because a separate redistribution licence for the source data was not verified, the monthly query response and derived individual feature CSV remain local. Only reproducible query/code and aggregate evaluation statistics are in Git.

## Method

- One bounded query of the daily aggregate table, 2019–2026 November; 4,760 package-month observations, 52 packages (40 mapped skill proxies and 12 fixed reference packages). Drop incomplete months, require all 11 Jan–Nov months in both years and at least 11,000 preceding downloads. 223 eligible skill-year feature rows. The fixed basket normalizes broad ecosystem growth. Median and recent relative change, acceleration, share of declining months, volatility, absolute change and level are features. Mapping is explicit, database clients and cloud SDKs are only proxies; multiple client alternatives may distort adoption. CI, repeated installs, mirrors, dependency changes and package migrations affect counts; download counts are not unique people or Russian vacancies.
- Same v32 evaluation population: 437 rows, 79 declines. Coverage 93/437 (20 real declines), including 32/153 in 2026 (12 real declines). Uncovered rows always retain production v32. Fit on completed observations before each target year. Select fixed 18-rule menu (4 algorithms × 2 feature sets × 2 blends, plus two fixed agreement/union rules) only on 2024–25. 2026 has been studied previously; this is retrospective and cannot serve as an independent virgin SO holdout. The public source snapshot may have historical backfills and was not archived at forecast origin. No inference of causality.
- Selected candidate `pypi-cb3-0`: 2024–26 46 true declines, 82 false, 33 misses; precision 35.94%, recall 58.23%, macro-F1 51.43%. v32 43/71/36; 37.72%/54.43%/53.47%. 2026 candidate 24/20/14, 54.55%/63.16%/60.99%, v32 24/14/14, 63.16%/63.16%/67.06%. Covered 2026: candidate 9/6/3 vs v32 9/0/3. Therefore PyPI does not improve the release-quality gate.
- Separate Python package outcome: >10% relative year-over-year normalized download-share decline, development 2025, time-held-out 2026 (40 mapped packages; 18 declines). CatBoost 6/3/12, 66.67% precision, 33.33% recall, macro-F1 52.71%; persistence 8/2/10, 80%/44.44%, macro-F1 47.96%. Different target; cannot validate SO or Russian demand.

## Reproduction
From repo root in the ML test environment:

```sh
python experiments/model-python-v39/fetch_features.py /tmp/izlom-pypi.csv /tmp/izlom-pypi-features.csv
python experiments/model-python-v39/backtest.py /tmp/izlom-pypi-features.csv
```

Compare source response hash with manifest (live database may change). `metrics.json` includes all selected family's metrics and `candidate_comparison.csv` compares the fixed menu. No production changes. 86% precision AND recall with no lower macro-F1 on a genuinely unseen comparable SO period remains unmet. Seek a broad independently sourced historical demand panel rather than repeat threshold optimization.
