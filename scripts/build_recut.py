"""Bundle the static pilot as one browser-openable HTML file."""
from pathlib import Path
import base64
import sys

source = Path(__file__).resolve().parents[1] / "dashboard/static/recut"
target = Path(sys.argv[1] if len(sys.argv) > 1 else "SDM-Srez.html")
html = (source / "index.html").read_text(encoding="utf-8")
mark = "data:image/svg+xml;base64," + base64.b64encode((source / "mark.svg").read_bytes()).decode()
html = html.replace('"mark.svg"', f'"{mark}"')
style = (source / "style.css").read_text(encoding="utf-8").replace("url(mark.svg)", f"url({mark})")
html = html.replace('<link rel="stylesheet" href="style.css">', f"<style>{style}</style>")
scripts = []
for name in ("engine.js", "workspace.js", "release.js", "advisor-model.js", "catalog.js", "demo.js", "app.js", "studio.js", "review.js", "learner.js"):
    html = html.replace(f'<script src="{name}" defer></script>', "")
    data = (source / name).read_text(encoding="utf-8")
    assert "</script" not in data.lower()
    scripts.append(f"<script>{data}</script>")
html = html.replace("</body>", "\n".join(scripts) + "</body>")
target.write_text(html, encoding="utf-8")
