"""List candidate software names: no DI and no Russian demand claims.

Source: O*NET 31.1 Database, USDOL/ETA, CC BY 4.0; modified by Vekha.
"""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

SOURCE = "https://www.onetcenter.org/dl_files/database/db_31_1_csv/software_skills.csv"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"


def export_candidates(raw, output):
    groups = defaultdict(lambda: {"names": set(), "categories": set(), "occupations": set(), "linkages": 0})
    all_rows = 0
    with Path(raw).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        for row in reader:
            all_rows += 1
            code = row["O*NET-SOC Code"]
            # Computer occupations (15-12), not all industries.
            if not code.startswith("15-12"):
                continue
            name = row["Workplace Example"].strip()
            if not name:
                continue
            record = groups[name.casefold()]
            record["names"].add(name)
            record["categories"].add(row["Element Name"])
            record["occupations"].add(code)
            record["linkages"] += 1
    output = Path(output)
    output.parent.mkdir(exist_ok=True, parents=True)
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["candidate_name", "source_names", "source_categories", "us_occupation_codes", "linkages", "review_required"])
        for _, record in sorted(groups.items()):
            names = sorted(record["names"])
            writer.writerow([names[0], ";".join(names), ";".join(sorted(record["categories"])),
                             ";".join(sorted(record["occupations"])), record["linkages"], "yes"])
    with Path(raw).open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"source": SOURCE, "license": LICENSE, "sha256": checksum, "input_rows": all_rows,
            "it_linkages": sum(x["linkages"] for x in groups.values()), "candidate_names": len(groups),
            "us_it_occupations": len(set.union(*(x["occupations"] for x in groups.values()))) if groups else 0,
            "notice": "Source: O*NET 31.1 Database by U.S. Department of Labor, Employment and Training Administration (USDOL/ETA), CC BY 4.0. Vekha filtered and grouped the data. USDOL/ETA has not approved, endorsed, or tested these modifications. Candidates include generic descriptions and synonyms, require human review, and do not have a Decay Index."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = export_candidates(args.raw, args.output)
    args.output.with_suffix(".json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
