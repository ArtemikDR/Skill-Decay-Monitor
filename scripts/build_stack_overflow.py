"""Run from the root: python -m scripts.build_stack_overflow --source-dir FOLDER"""
import argparse
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import pandas as pd
import requests

from src.analytics.stack_overflow import (
    CATEGORIES, COLUMNS, MIN_ANSWERED, MIN_PAID, PROFILE, REVISION, YEARS,
    aggregate_year, benchmark_table, source_url, verify_source,
)


def download(path, year):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temp = Path(file.name)
            with requests.get(source_url(year), stream=True, timeout=(10, 90)) as response:
                response.raise_for_status()
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    file.write(chunk)
        verify_source(temp, year)
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, required=True, help="Local folder with YYYY-full.csv")
    parser.add_argument("--output-dir", type=Path, default=Path("data/results"))
    parser.add_argument("--download", action="store_true", help="Download missing CSVs from the pinned official archive")
    args = parser.parse_args()
    records, profile = [], {}
    for year in YEARS:
        path = args.source_dir / f"{year}-full.csv"
        if not path.exists() and args.download:
            download(path, year)
        checksum = verify_source(path, year)
        year_rows, sizes = aggregate_year(path, year)
        records.extend(year_rows)
        profile[str(year)] = {"sha256": checksum, "url": source_url(year), **sizes}
    aggregates = pd.DataFrame.from_records(records, columns=COLUMNS)
    table = benchmark_table(aggregates)
    # Retain only comparable technologies in shared files; raw responses are never committed.
    pairs = table[["category", "skill"]]
    eligible = aggregates.merge(pairs, on=["category", "skill"]).sort_values(["category", "skill", "year"])
    manifest = {
        "source": "Stack Overflow Annual Developer Survey, Stack Exchange Inc.",
        "license": "ODbL-1.0; source cell contents DbCL-1.0",
        "source_revision": REVISION, "cohort": PROFILE, "years": profile, "categories": CATEGORIES,
        "min_answered_per_year_and_category": MIN_ANSWERED, "min_paid_per_year_and_skill": MIN_PAID,
        "index_count": len(table),
        "index_by_category": table.groupby("category").size().to_dict(),
        "usage_signal_counts": table["usage_signal"].value_counts().to_dict(),
        "weight_sensitive": int(table["weight_sensitive"].sum()),
        "salary_missingness_sensitive": int(table["salary_missingness_sensitive"].sum()),
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    eligible.to_csv(args.output_dir / "stackoverflow_annual.csv", index=False, lineterminator="\n")
    table.to_csv(args.output_dir / "stackoverflow_indices.csv", index=False, lineterminator="\n")
    (args.output_dir / "stackoverflow_provenance.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
