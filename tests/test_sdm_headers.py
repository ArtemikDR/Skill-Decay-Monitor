"""Check historical and current platform fields in both standalone trainers."""
import csv
import runpy
from pathlib import Path

import pytest

pytest.importorskip("catboost")
pytest.importorskip("sklearn")


@pytest.mark.parametrize("filename,reader", [("11.py", "read_year"), ("FINALE.py", "read_survey")])
@pytest.mark.parametrize("prefix", ["Platform", "Platforms", "CloudPlat"])
def test_platform_headers(filename, reader, prefix, tmp_path, monkeypatch):
    module = runpy.run_path(str(Path(__file__).parents[1] / "ML" / filename))
    monkeypatch.setitem(module[reader].__globals__, "RAW", tmp_path)
    with (tmp_path / "2026.txt").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow([prefix + "HaveWorkedWith", prefix + "WantToWorkWith"])
        writer.writerows([["Cloudflare", "Cloudflare"]] * 40)
        writer.writerows([["Cloudflare", "Heroku"]] * 40)
        writer.writerows([["Heroku", "Cloudflare"]] * 20)
    record = module[reader](2026)["Platforms", "Cloudflare"]
    assert record["mentions"] == 80
    assert record["answered"] == 100
    assert record["adoption"] == pytest.approx(.8)
    assert record["loyalty"] == pytest.approx(.5)
    assert record["wanted"] == pytest.approx(.6)
