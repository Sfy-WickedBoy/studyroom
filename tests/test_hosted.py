from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest
from conftest import HEADERS, ok, state, upload
from fastapi.testclient import TestClient

from server import api
from server.extract import MIB


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDYROOM_HOSTED", "1")
    monkeypatch.setenv("STUDYROOM_HOSTS", "study.example.org, www.study.example.org")
    monkeypatch.setenv("STUDYROOM_GUEST_QUOTA_MIB", "1")
    monkeypatch.setenv("STUDYROOM_QUOTA_MIB", "2")
    return api.create_app(tmp_path)


def test_hosted_session_and_allowed_hosts(hosted):
    with TestClient(hosted, base_url="https://study.example.org", headers=HEADERS) as client:
        client.cookies.set("studyroom_guest", "unrelated-desktop-cookie")
        response = client.post("/api/bootstrap")
        assert ok(response)["hosted"]
        assert response.json()["quota_mib"] == 1
        cookie = response.headers["set-cookie"].lower()
        assert cookie.startswith("hosted_studyroom_guest=")
        assert "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie
        assert client.get("/api/health", headers={"host": "www.study.example.org"}).is_success
        assert client.get("/api/health", headers={"host": "other.example.org"}).status_code == 400
        creds = {"name": "服务器测试", "password": "tests-only-local-password"}
        ok(client.post("/api/auth/register", json=creds))
        assert client.cookies.get("hosted_studyroom_member")
        assert client.cookies.get("studyroom_guest") == "unrelated-desktop-cookie"
        assert state(client)["quota_mib"] == 2
        ok(client.post("/api/auth/logout"))
        assert not client.cookies.get("hosted_studyroom_member")
        assert state(client)["user"]["guest"]
        ok(client.post("/api/auth/login", json=creds))
        assert not state(client)["user"]["guest"]


def test_tunnel_and_quota_deduplicate_and_rollback(hosted):
    with TestClient(hosted, base_url="http://localhost:18173", headers=HEADERS) as client:
        assert state(client)["hosted"]
        upload(client, "one.bin", b"a" * MIB)
        assert upload(client, "copy.bin", b"a" * MIB)[0]["duplicate"]
        before = state(client)
        files = [("file", ("more.txt", b"more")), ("file", ("extra.txt", b"extra"))]
        assert client.post("/api/materials", files=files).status_code == 413
        assert state(client) == before


def test_low_disk_reserves_space_for_existing_users(hosted, monkeypatch):
    with TestClient(hosted, base_url="http://127.0.0.1", headers=HEADERS) as client:
        before = state(client)
        monkeypatch.setattr(api.shutil, "disk_usage", lambda path: SimpleNamespace(free=MIB))
        assert client.post("/api/materials", files={"file": ("a.txt", b"abc")}).status_code == 507
        assert state(client) == before


def test_overlapping_hosted_uploads_are_bounded(hosted, monkeypatch):
    first, finish = Event(), Event()
    original = api.extract

    def pause(name, data):
        first.set()
        assert finish.wait(8)
        return original(name, data)

    monkeypatch.setattr(api, "extract", pause)
    with TestClient(hosted, base_url="http://localhost", headers=HEADERS) as client:
        state(client)
        with ThreadPoolExecutor(max_workers=1) as pool:
            ongoing = pool.submit(upload, client, "one.txt", "one")
            try:
                assert first.wait(5)
                res = client.post("/api/materials", files={"file": ("two.txt", b"two")})
                assert res.status_code == 429
            finally:
                finish.set()
            assert ongoing.result()[0]["name"] == "one.txt"
        assert upload(client, "two.txt", "two")[0]["name"] == "two.txt"
