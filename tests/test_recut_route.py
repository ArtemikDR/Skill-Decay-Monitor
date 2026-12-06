from dashboard.app import app


def test_recut_entry_point_and_legacy():
    c = app.test_client()
    root = c.get("/", follow_redirects=True)
    assert root.status_code == 200 and "Обнови курс" in root.get_data(as_text=True)
    for name in ("app.js", "engine.js", "demo.js", "workspace.js", "studio.js", "release.js", "advisor-model.js", "catalog.js", "review.js", "learner.js", "style.css", "mark.svg"):
        assert c.get(f"/static/recut/{name}").status_code == 200
    legacy = c.get("/legacy")
    assert legacy.status_code == 200
    assert "Обсерватория навыков" in legacy.get_data(as_text=True)
