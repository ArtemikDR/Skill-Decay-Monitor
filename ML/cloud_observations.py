"""Extract observed, not forecast, cloud/development-tool shares (2025–2026).

The 2025 wave combined cloud and build/tool categories. Earlier waves are
excluded because the question denominator changed. Two waves cannot provide a
meaningful separate training/holdout experiment. No DI is calculated here.
"""
import argparse
import csv
import json
from pathlib import Path

from .survey import MIN_MENTIONS, read_year

ROOT = Path(__file__).resolve().parent
CATEGORY = "CloudTools"
SCHEMA = {2025: "Platform", 2026: "CloudPlat"}
ALIASES = {"Pip": "pip", "Digital Ocean": "DigitalOcean", "Maven (build tool)": "Maven", "OVH": "OVHcloud"}


def observations(waves, existing):
    previous, current = waves[2025], waves[2026]
    published, excluded = [], {}
    for key, row in sorted(current.items()):
        skill = key[1]
        if skill.casefold() in existing:
            excluded[skill] = "already in baseline catalogue"
            continue
        old = previous.get(key)
        if old is None:
            excluded[skill] = "absent from exact/semantically identical 2025 answer options"
            continue
        if min(old["mentions"], old["loyalty_n"], row["mentions"], row["loyalty_n"]) < MIN_MENTIONS:
            excluded[skill] = "insufficient support"
            continue
        published.append({"category": CATEGORY, "skill": skill, "mentions": row["mentions"],
                          "answered": row["answered"], "loyalty_n": row["loyalty_n"],
                          "adoption_share_pct": round(row["adoption"]*100, 2),
                          "loyalty_pct": round(row["loyalty"]*100, 2), "survey_year": 2026,
                          "source": "Stack Overflow Developer Survey", "previous_share_pct": round(old["adoption"]*100, 2),
                          "previous_mentions": old["mentions"], "previous_answered": old["answered"],
                          "observed_change_pp": round((row["adoption"]-old["adoption"])*100, 2)})
    return published, excluded


def run(raw, output, baseline):
    waves, sources = {}, []
    for year, prefix in SCHEMA.items():
        wave, metadata = read_year(raw, year, categories={CATEGORY: ([prefix+"HaveWorkedWith"], [prefix+"WantToWorkWith"])}, aliases=ALIASES)
        if tuple(metadata["columns"].get(CATEGORY, ())) != (prefix+"HaveWorkedWith", prefix+"WantToWorkWith"):
            raise ValueError(f"{year}: требуется пара вопросов об облаках и инструментах")
        metadata["source"] = f"https://media.githubusercontent.com/media/StackExchange/Survey/main/packages/archive/{year}/" + ("results.csv" if year==2025 else "survey_results_public.csv")
        metadata["file"] = Path(metadata["file"]).name
        waves[year] = wave
        sources.append(metadata)
    with Path(baseline).open(encoding="utf-8-sig", newline="") as stream:
        existing = {row["skill"].casefold() for row in csv.DictReader(stream)}
    rows, excluded = observations(waves, existing)
    if not rows:
        raise ValueError("Нет сопоставимых наблюдений")
    output = Path(output)
    output.parent.mkdir(exist_ok=True, parents=True)
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    report = {"sources": sources, "data_license": "ODbL 1.0; DbCL 1.0", "observed_count": len(rows),
              "matched_2025_2026": len(set(waves[2025]) & set(waves[2026])), "excluded": excluded,
              "forecast_available": False, "notice": "Source: Stack Exchange Inc. https://survey.stackoverflow.co/; adapted aggregates. The denominator is respondents answering the combined category, not all developers. No DI, Momentum or 2027 prediction."}
    output.with_suffix(".json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"observed_count": len(rows), "matched_2025_2026": report["matched_2025_2026"]}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", default=ROOT / "raw", type=Path)
    parser.add_argument("--output", default=ROOT / "runs/cloud_observations/cloud_observed_2026.csv", type=Path)
    parser.add_argument("--baseline", default=ROOT / "data/sdm_indices_2027.csv", type=Path)
    args = parser.parse_args()
    run(args.raw, args.output, args.baseline)


if __name__ == "__main__":
    main()
