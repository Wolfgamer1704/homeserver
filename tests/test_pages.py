"""Tests of the pages and static files that the browser loads."""
import mimetypes

import pytest

from python.login import app


@pytest.fixture
def windows_like_mime_types():
    """Simulates a Windows registry that maps .js to text/plain (browsers then refuse module scripts)."""
    mimetypes.add_type("text/plain", ".js")
    yield
    mimetypes.add_type("text/javascript", ".js")


@pytest.mark.parametrize("name", ["login.js", "home.js", "messenger.js", "dom.js", "permissions.js", "power.js", "system.js", "disks.js", "crypto.js", "api.js"])
def test_javascript_is_always_served_as_javascript(windows_like_mime_types, name):
    response = app.test_client().get(f"/js/{name}")
    assert response.status_code == 200
    assert response.headers["Content-Type"].startswith("text/javascript")


def test_login_page_loads_its_script():
    page = app.test_client().get("/")
    assert page.status_code == 200 and b'src="/js/login.js"' in page.data


def test_every_script_of_a_page_exists_and_every_import_resolves():
    """login.html, home.html and messenger.html only work when all compiled modules are there."""
    import re
    from pathlib import Path

    js_dir = Path(app.root_path).parent / "html" / "js"
    client = app.test_client()
    for page in ("login.html", "home.html", "messenger.html", "youtube.html", "disks.html"):
        html = (js_dir.parent / page).read_text(encoding="utf-8")
        for script in re.findall(r'<script[^>]+src="(/js/[^"]+)"', html):
            pending = [script]
            while pending:
                url = pending.pop()
                response = client.get(url)
                assert response.status_code == 200, f"{page}: {url}"
                imports = re.findall(r'from "\./([^"]+)"', response.get_data(as_text=True))
                pending += [f"/js/{name}" for name in imports]
