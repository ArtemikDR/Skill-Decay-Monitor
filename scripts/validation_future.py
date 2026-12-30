# =============================================================================
# Модуль: scripts/validation_future.py
# Назначение: Сверка зафиксированных прогнозов 2027 года до и после следующего опроса.
# Входные данные: ML/raw/2026.txt, таблица сайта, архивный прогноз, будущая волна по запросу.
# Выходные данные: JSON со статусом проверки, охватом и метриками при наличии факта.
# Зависимости: requirements-ml.txt, ML.survey, scripts.validation_status.
# Версия: 0.9
# =============================================================================
"""Validate the forecast snapshots without training or updating any model."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import pandas as pd

from ML.survey import MIN_MENTIONS, read_year
from scripts.build_survey_extension import FIELDS, read_extra
from dashboard.services.forecast import EXTENSION, CATALOG_SIZE
from dashboard.services.forecast import FILE, RELEASE, CURRENT_SHA, CURRENT_VERSION, current
from scripts.validation_status import KEYS, ROOT, attach_archive, digest, observe, summarize

SOURCE = "ad520b4d5d71f240141e63f0d6f81a3b1898cbdc69efe9ea985496533b15fc2c"
ARCHIVE = "047e859b4835bc14e1e793c3104436c7aac8e419c03dda9fcfb33e2290c8f20b"
SITE_TEXT = "8d801632e19e6d53538ebb8a712f0329d8d341e40240745e2c3dd0ff8e7d4653"


def frozen_site(path: Path) -> pd.DataFrame:
    # Preserve the snapshot across Git's automatic CRLF conversion.
    text = path.read_text(encoding="utf-8-sig")
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != SITE_TEXT:
        raise ValueError("Site forecast changed. Supply the original snapshot with --site")
    numeric = pd.read_csv(path)[KEYS + ["predicted_status"]].rename(columns={"predicted_status": "catboost"})
    text = FILE.read_text(encoding="utf-8-sig")
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != RELEASE:
        raise ValueError("Changed v25 release")
    site = pd.read_csv(FILE)[KEYS + ["status"]].rename(columns={"status": "site"})
    result = numeric.merge(site, on=KEYS, how="outer", validate="one_to_one")
    if len(result) != 113 or result.isna().any().any():
        raise ValueError("Mismatched 2027 forecasts")
    return result


def prepare(raw: Path, site: Path, archive: Path) -> pd.DataFrame:
    if digest(archive) != ARCHIVE:
        raise ValueError("Expected the original SDM_2027.csv snapshot")
    baseline, metadata = read_year(raw, 2026)
    if metadata["sha256"] != SOURCE:
        raise ValueError("Source survey changed")
    eligible = pd.DataFrame([
        {"category": category, "skill": skill, "adoption": rec["adoption"]}
        for (category, skill), rec in baseline.items() if rec["mentions"] >= MIN_MENTIONS
    ])
    issued = attach_archive(eligible, pd.read_csv(archive), 2027)
    merged = issued.merge(frozen_site(site), on=KEYS, how="outer", validate="one_to_one")
    if merged.adoption.isna().any() or not merged.site.isna().eq(merged.category.eq("Platforms")).all():
        raise ValueError("Site and archive do not cover the expected populations")
    snapshots = {
        "v27": "a4565d43fcdf44bd729f3580991a465310ea5260c97a892546ec26166c12ce04",
        "v28": "789a59f8c26d36aec56053218615b49679b3f101ad6569384e4c00e12befbea6",
        "v29": "5bec9e0863bd1ad2f01dfc015a7078a3d7013e4ef0d32034f2fdd4c320c8feb6",
        "v30": "13164550da1a1ccc58e5a2e05c637f7fb75646a6c82853c28bd1379289234656",
        "v31": "5b27dc4b8d58c9b0ca6327dd7966332cb0bef01874ac1a4c8c6c5d350165262c",
        CURRENT_VERSION: CURRENT_SHA,
    }
    release = None
    for name, checksum in snapshots.items():
        path = ROOT / "data" / f"forecast_2027_{name}.csv"
        body = path.read_text(encoding="utf-8-sig")
        if hashlib.sha256(body.encode()).hexdigest() != checksum:
            raise ValueError(f"Changed {name} release")
        table = pd.DataFrame(current()) if name == CURRENT_VERSION else pd.read_csv(path)
        if name in {"v30", "v31", CURRENT_VERSION}:
            table = table.loc[~table.category.isin(EXTENSION)]
        view = table[KEYS + ["status","momentum_growth_pct"]].rename(columns={"status":name})
        view["growth_"+name] = view.pop("momentum_growth_pct").astype(float) / 100
        release = view if release is None else release.merge(view, on=KEYS, how="outer", validate="1:1")
        if len(release) != 167 or release.isna().any().any():
            raise ValueError(f"Mismatched {name} technologies")
    if not release.growth_v28.equals(release.growth_v29):
        raise ValueError("Numeric forecast changed in v29")
    if not release.growth_v30.equals(release.growth_v29) or not release.v30.equals(release.v29):
        raise ValueError("Primary 2027 forecast changed in v30")
    merged = merged.merge(release, on=KEYS, how="outer", validate="1:1")
    missing = merged.v27.isna()
    if (merged.adoption.isna().any() or missing.sum() != 2 or not merged.loc[missing, "category"].eq("Platforms").all()
            or set(merged.loc[missing, "skill"]) != {"Nix", "Supabase"}):
        raise ValueError("Unexpected v27 coverage")
    return merged.assign(stable="STABLE")


def evaluate_future(issued: pd.DataFrame, outcomes: dict) -> dict:
    if not set(issued.category) <= {cat for cat, _ in outcomes}:
        raise ValueError("Missing 2027 categories. Check comparability and question names")
    output = {}
    common = ["site", "archive_v12", "stable"]
    if "catboost" in issued:
        common.append("catboost")
    for version in ("v27", "v28", "v29", "v30", "v31", "v32"):
        if version not in issued:
            continue
        common.append(version)
        scored, coverage = observe(issued.loc[issued[version].notna()], outcomes)
        if scored.empty:
            raise ValueError(f"No matching {version} outcomes")
        output[version] = {**coverage,
                           "methods": summarize(scored, [version, "archive_v12", "stable"]),
                           "mae_pp": 100*(scored.actual_growth - scored["growth_"+version]).abs().mean(),
                           "baseline_mae_pp": 100*scored.actual_growth.abs().mean()}
    for key, population, methods in [
        ("common", issued[issued.site.notna()], common),
        ("all", issued, ["archive_v12", "stable"]),
    ]:
        scored, coverage = observe(population, outcomes)
        if scored.empty:
            raise ValueError("No matching observations")
        results = summarize(scored, methods)
        if "v27" in issued and "site" in results:
            results["v25"] = results.pop("site")
        output[key] = {**coverage, "methods": results}
    return output


def full_catalog(issued: pd.DataFrame) -> pd.DataFrame:
    """Сравниваем в исходных долях, без восстановления по округлённым индексам."""
    path = ROOT / "data" / "v30_extra.csv"
    if hashlib.sha256(path.read_text(encoding="utf-8-sig").encode()).hexdigest() != "fc7e82a33926991b4272852a73641ba9cf7ac7067a2edf3048586222e3e0d095":
        raise ValueError("Changed baseline for 2027 tools")
    llm = path.with_name("v31_llm.csv")
    if hashlib.sha256(llm.read_text(encoding="utf-8-sig").encode()).hexdigest() != "55fa07558c9d15b20a48380b225d4292c47df2693e536b6c2d2b7db4ea27b979":
        raise ValueError("Changed baseline for 2027 LLM providers")
    extra = pd.concat([pd.read_csv(path), pd.read_csv(llm)], ignore_index=True)
    existing = issued.loc[issued.v30.notna(), KEYS + ["adoption"]]
    all_rows = pd.concat([existing, extra.loc[extra.source_year.eq(2026), KEYS + ["adoption"]]])
    catalog = pd.DataFrame(current())[KEYS + ["status","momentum_growth_pct","decline_alert"]]
    table = catalog.rename(columns={"status":CURRENT_VERSION}).merge(all_rows,on=KEYS,how="left",validate="1:1")
    table["growth_"+CURRENT_VERSION] = table.pop("momentum_growth_pct").astype(float) / 100
    if len(table) != CATALOG_SIZE or table.isna().any().any() or table.category.isin(EXTENSION).sum()!=136:
        raise ValueError("Missing or repeated names in the 2027 catalog")
    return table.assign(stable="STABLE")


def evaluate_catalog(catalog: pd.DataFrame, outcomes: dict) -> dict:
    """Если вопрос не повторён, сохраняем пропуск в отчёте об охвате."""
    report = {}
    groups = {"combined": catalog, "extra": catalog[catalog.category.isin(EXTENSION)]}
    for key, frame in groups.items():
        scored, coverage = observe(frame, outcomes)
        report[key] = coverage
        if not scored.empty:
            if "decline_alert" in scored:
                alert = scored.decline_alert.astype(str).eq("1")
                actual = scored.actual_growth.lt(-.10)
                coverage["strict_alerts"] = dict(confirmed=int((actual & alert).sum()),
                                                 false=int((~actual & alert).sum()),
                                                 missed=int((actual & ~alert).sum()))
            version = CURRENT_VERSION if CURRENT_VERSION in scored else "v30"
            coverage["methods"] = summarize(scored, [version, "stable"])
            coverage["mae_pp"] = 100 * (scored.actual_growth - scored["growth_"+version]).abs().mean()
            coverage["baseline_mae_pp"] = 100 * scored.actual_growth.abs().mean()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path, help="Original v12 SDM_2027.csv")
    parser.add_argument("--raw", type=Path, default=ROOT / "raw")
    parser.add_argument("--site", type=Path, default=ROOT / "data" / "sdm_indices_2027.csv")
    parser.add_argument("--evaluate", action="store_true", help="Only after confirming the 2027 survey data")
    parser.add_argument("--questions", type=Path, help="Сверенная карта дополнительных вопросов 2027 в JSON")
    args = parser.parse_args()
    if args.questions and not args.evaluate:
        parser.error("--questions requires --evaluate")
    issued = prepare(args.raw, args.site, args.archive)
    catalog = full_catalog(issued)
    report = {CURRENT_VERSION: catalog[CURRENT_VERSION].value_counts().to_dict(), "model": CURRENT_VERSION, "release": CURRENT_SHA, "reference_v25": RELEASE,
              "v29": issued.v29.value_counts().to_dict(),
              "v28": issued.v28.value_counts().to_dict(),
              "v27": issued.v27.value_counts().to_dict(), "catboost": issued.catboost.value_counts().to_dict(),
              "v25": issued.site.value_counts().to_dict(), "archive_v12": issued.archive_v12.value_counts().to_dict(),
              "status": "snapshots_checked", "target_year": 2027}
    if args.evaluate:
        future, source = read_year(args.raw, 2027)
        if source["sha256"] == SOURCE:
            raise ValueError("2027 file duplicates the source wave")
        report.update(status="evaluated", sha256=source["sha256"], answered=source["answered"],
                      results=evaluate_future(issued, future))
        if args.questions:
            mapping = json.loads(args.questions.read_text(encoding="utf-8-sig"))
            if (not isinstance(mapping,dict) or not mapping or not set(mapping)<=EXTENSION
                    or any(not isinstance(v,str) or not v.strip() for v in mapping.values())
                    or len(set(mapping.values())) != len(mapping)):
                raise ValueError("Invalid 2027 extra question names")
            for row in read_extra(args.raw, 2027, mapping):
                item = dict(zip(FIELDS, row))
                future[item["category"], item["skill"]] = {
                    "adoption": item["adoption"], "mentions": round(math.expm1(item["log_mentions"]))}
        report["catalog"] = evaluate_catalog(catalog, future)
    print(json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

