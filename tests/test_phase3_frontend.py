from pathlib import Path
from fastapi.testclient import TestClient

from app.api.server import create_app
from app.storage.json_store import JsonStore


def test_frontend_html_and_static_assets_served(tmp_path: Path):
    store = JsonStore(data_dir=tmp_path)
    app = create_app(store=store, sync_autostart=False)
    client = TestClient(app)

    res = client.get("/")
    assert res.status_code == 200
    assert "專注時鐘" in res.text
    assert "Task &amp; Break" in res.text
    assert "小視窗模式" in res.text
    # Ensure removed features are gone
    assert "date-picker" not in res.text
    assert "evening-guide-card" not in res.text
    assert "適用任務與微運動建議" not in res.text

    for asset_path in (
        "/css/style.css",
        "/js/app.js",
        "/js/api.js",
        "/js/timeline.js",
        "/js/guide_panel.js",
        "/js/templates.js",
        "/js/settings_modal.js",
    ):
        asset_res = client.get(asset_path)
        assert asset_res.status_code == 200, f"Missing static asset: {asset_path}"
        assert len(asset_res.text) > 100
