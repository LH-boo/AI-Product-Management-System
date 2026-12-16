"""Optional UI smoke test using local Edge and an isolated FastAPI test database."""
from pathlib import Path
from tempfile import gettempdir
from unittest.mock import patch

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from test_login import app, isolated_app

sessions = isolated_app()
client = TestClient(app, base_url="http://localhost", follow_redirects=False)


def serve(route):
    req = route.request
    if not req.url.startswith("http://localhost/"):
        return route.abort()
    if "/api/analytics/" in req.url:
        return route.fulfill(json={"code":200,"data":{} if req.url.endswith("overview") else []})
    client.cookies.clear()
    res = client.request(req.method, req.url, headers=req.all_headers(), content=req.post_data_buffer)
    route.fulfill(status=res.status_code, headers=dict(res.headers), body=res.content)


with patch("api.auth_api.SessionLocal", sessions), sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge", headless=True)
    for width, height in [(1440,900), (390,844)]:
        page = browser.new_page(viewport={"width":width, "height":height})
        page.set_default_timeout(7000)
        page.route("**/*", serve)
        page.goto("http://localhost/pages/login.html")
        assert page.locator("body").bounding_box()["width"] == width
        shot = Path(gettempdir()) / f"hengxu-{width}.png"
        page.screenshot(path=str(shot), full_page=True)
        print(shot, flush=True)
        page.fill("#username","tester")
        page.fill("#password","wrong")
        page.click("#eye")
        assert page.locator("#password").get_attribute("type") == "text"
        page.click("#eye")
        page.click("#submit")
        page.get_by_text("账号或密码不正确", exact=False).wait_for()
        page.fill("#password","local-test")
        page.press("#password","Enter")
        page.wait_for_url("**/dashboard.html")
        page.goto("http://localhost/pages/evaluation.html")
        page.fill("#samples", "库存 | stock.md")
        with patch("rag.evaluation.evaluate", return_value={
            "k":4,"encoder":"测试","summary":{"Chroma":{"recall":1,"mrr":1,"ndcg":1}},
            "details":[{"question":"库存","sources":["stock.md"],"scores":{}}]
        }):
            page.click("#run")
            page.locator("#report details").wait_for()
        page.goto("http://localhost/pages/ai.html")
        page.click("#clearBtn")
        page.get_by_text("新会话已开启",exact=False).wait_for()
        page.get_by_text("退出登录").click()
        page.wait_for_url("**/login.html")
        assert not page.context.cookies()
        page.close()
    browser.close()
