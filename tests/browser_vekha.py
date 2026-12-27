"""Run manually with Playwright + Chromium; fixture data and no outside network."""
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from email.parser import BytesParser
from email import policy
from playwright.sync_api import sync_playwright


def main():
    with tempfile.TemporaryDirectory() as folder:
        env = {**os.environ,"SDM_PROFILE_DIR":folder,"VEKHA_MAIL_TEST":"1"}
        server = subprocess.Popen([str(Path(".venv/bin/python").absolute()), "-m", "scripts.browser_smoke_fixture"],
                                  env=env, stdout=subprocess.DEVNULL)
        try:
            for _ in range(50):
                try:
                    subprocess.check_call(["curl","-fsS","--max-time","1","http://127.0.0.1:8766/healthz"], stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    break
                except (OSError,subprocess.CalledProcessError):
                    time.sleep(.2)
            else:
                raise RuntimeError("local fixture server failed")
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=os.getenv("VEKHA_CHROMIUM") or None, args=["--no-sandbox","--no-proxy-server"])
                for width in [320,390,768,1280,1440]:
                    page = browser.new_page(viewport={"width":width,"height":920}, reduced_motion="reduce")
                    page.set_default_timeout(10000)
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith("http://127.0.0.1:8766") else route.abort())
                    page.goto("http://127.0.0.1:8766/", wait_until="networkidle")
                    assert "Веха" in page.title()
                    if width==1280:
                        page.screenshot(path="../vekha-home.png", full_page=False)
                    assert page.locator("#hero-canvas").is_visible()
                    page.locator("#profession-input").fill("Аналитик")
                    page.locator("#region-select").select_option("1")
                    page.locator("#search button").click()
                    page.locator("#folio-workspace").wait_for(state="visible")
                    assert "Медиана" in page.locator("#salary-summary").inner_text()
                    page.locator(".map-ledger details summary").click()
                    page.locator("#vac-picker").select_option("0")
                    assert page.locator("#vac-dossier").is_visible()
                    page.locator("#di-tech").locator("..").locator("summary").first.click()
                    page.locator("#di-tech > details").filter(has_text="SQL ·").first.locator("summary").click()
                    page.locator("#di-tech > details").filter(has_text="SQL ·").first.get_by_role("button", name="Следить за навыком").click()
                    page.locator("#profile-dialog").wait_for(state="visible")
                    page.locator("#profile-guest details summary").click()
                    form=page.locator("#profile-register")
                    form.locator("[name=login]").fill(f"tester_{width}")
                    form.locator("[name=email]").fill(f"tester_{width}@example.invalid")
                    form.locator("[name=password]").fill("a test password long enough")
                    form.get_by_role("button",name="Создать").click()
                    page.locator("#profile-watches article").wait_for(state="visible")
                    assert "Москва" in page.locator("#profile-watches").inner_text()
                    if width==1280:
                        page.screenshot(path="../vekha-profile.png", full_page=False)
                    page.locator("#profile-code").click()
                    page.locator("#profile-verify").wait_for(state="visible")
                    files=list(Path(folder,"test-outbox").glob("*.eml"))
                    message=next(BytesParser(policy=policy.default).parsebytes(f.read_bytes()) for f in files if f"tester_{width}@example.invalid" in f.read_text())
                    code=re.search(r"[0-9]{6}",message.get_body().get_content()).group()
                    page.locator("#profile-verify [name=code]").fill(code)
                    page.locator("#profile-verify button").click()
                    page.get_by_text("Email подтверждён",exact=True).wait_for(state="visible")
                    page.locator("#profile-watches button").click()
                    page.get_by_text("Пока нет выбранных навыков.",exact=False).wait_for(state="visible")
                    page.locator("#profile-close").click()
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                    assert not errors, errors
                    page.close()
                    print(f"{width}px: поиск/зарплаты/карта/регистрация/код/навык/удаление OK")
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__=="__main__":
    main()
