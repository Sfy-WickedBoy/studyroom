from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from server.api import create_app
from server.db import today

HEADERS = {"X-Studyroom": "1"}


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path)


@pytest.fixture
def client(app):
    with TestClient(app, headers=HEADERS) as client:
        state(client)
        yield client


@pytest.fixture
def guest(client):
    ok(client.post("/api/examples"))
    return client


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def state(client):
    return ok(client.post("/api/bootstrap"))


def form(*subjects, title="期末冲刺", days=5, minutes=90):
    return {
        "title": title,
        "subjects": list(subjects),
        "combine": True,
        "deadline": (today() + timedelta(days=days)).isoformat(),
        "daily_minutes": minutes,
    }


def plan(client, *subjects, **kwargs):
    return ok(client.post("/api/plans", json=form(*subjects, **kwargs)))["id"]


def upload(client, name, content):
    data = content.encode() if isinstance(content, str) else content
    return ok(client.post("/api/materials", files={"file": (name, data)}))["files"]


def preview(client, pid, **kwargs):
    return ok(client.post(f"/api/plans/{pid}/preview", json=kwargs))


def apply(client, pid, draft):
    return client.post(f"/api/plans/{pid}/apply", json={"draft_id": draft["id"]})
