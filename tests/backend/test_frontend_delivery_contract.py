import re
import sys
from pathlib import Path

from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.main import app  # noqa: E402


def test_root_page_asset_references_are_served():
    client = TestClient(app)

    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]

    asset_paths = re.findall(r'/(assets/[^"\']+)', response.text)
    assert asset_paths, "expected built frontend assets to be referenced from index.html"

    for asset_path in asset_paths:
        asset_response = client.get(f"/{asset_path}")
        assert asset_response.status_code == 200, asset_path


def test_spa_routes_fallback_to_index_html():
    client = TestClient(app)

    response = client.get("/alarms")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_default_cors_policy_rejects_unlisted_credentialed_origins():
    client = TestClient(app)

    response = client.options(
        "/api/system/health",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_frontend_bootstrap_avoids_global_element_plus_install():
    main_js = (ROOT / "frontend" / "src" / "main.js").read_text(encoding="utf-8")

    assert "app.use(ElementPlus" not in main_js


def test_element_plus_chunks_do_not_form_a_dependency_cycle():
    dist_dir = ROOT / "frontend" / "dist"
    index_html = (dist_dir / "index.html").read_text(encoding="utf-8")
    asset_dir = dist_dir / "assets"

    chunk_names = {
        match
        for match in re.findall(r'/assets/(element-plus-[^"\']+\.js)', index_html)
    }
    assert chunk_names, "expected element-plus chunks to be referenced from index.html"

    graph = {}
    for chunk_name in chunk_names:
        chunk_source = (asset_dir / chunk_name).read_text(encoding="utf-8")
        graph[chunk_name] = {
            imported
            for imported in re.findall(
                r'(?:from|import\()\s*["\']\./(element-plus-[^"\']+\.js)["\']',
                chunk_source,
            )
            if imported in chunk_names
        }

    visited = set()
    stack = []

    def find_cycle(node):
        if node in stack:
            cycle_start = stack.index(node)
            return stack[cycle_start:] + [node]

        if node in visited:
            return None

        visited.add(node)
        stack.append(node)
        for dependency in graph[node]:
            cycle = find_cycle(dependency)
            if cycle:
                return cycle
        stack.pop()
        return None

    for chunk_name in sorted(chunk_names):
        cycle = find_cycle(chunk_name)
        if cycle:
            cycle_path = " -> ".join(cycle)
            raise AssertionError(f"element-plus chunks must not form dependency cycles: {cycle_path}")
