from ML.cloud_observations import CATEGORY, observations


def record(adoption=.2, mentions=80, loyalty_n=60):
    return {"category": CATEGORY, "adoption": adoption, "loyalty": .6, "mentions": mentions,
            "loyalty_n": loyalty_n, "answered": 200}


def test_observations_are_not_forecasts_and_do_not_duplicate_core():
    key = lambda name: (CATEGORY, name)
    waves = {2025: {key("AWS"): record(.2), key("Supabase"): record(), key("Docker"): record(), key("tiny"): record(loyalty_n=2)},
             2026: {key("AWS"): record(.3), key("Supabase"): record(), key("Docker / Docker Compose"): record(), key("tiny"): record()}}
    rows, excluded = observations(waves, {"supabase"})
    assert len(rows) == 1 and rows[0]["skill"] == "AWS"
    assert rows[0]["observed_change_pp"] == 10
    assert not {"decay_index", "momentum_index", "predicted_status"} & set(rows[0])
    assert set(excluded) == {"Supabase", "Docker / Docker Compose", "tiny"}
