import os
import sys

import pytest

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend")
)


@pytest.fixture
def app_env(tmp_path, monkeypatch):
    """A fresh app with its own database and scan folder."""
    import auth
    import config
    import db

    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(config, "SCANS_DIR", str(tmp_path / "scans"))
    monkeypatch.setattr(config, "SECRET_KEY_FILE", str(tmp_path / "secret_key"))
    db.close_thread_connection()
    auth.reset_throttle()

    from app import create_app

    flask_app = create_app(start_worker=False)
    flask_app.config["TESTING"] = True
    yield flask_app
    db.close_thread_connection()


class Session:
    """A signed-in browser session: a test client plus its CSRF header."""

    def __init__(self, client, csrf):
        self.client = client
        self.h = {"X-CSRF-Token": csrf}

    def get(self, url, **kw):
        return self.client.get(url, **kw)

    def post(self, url, **kw):
        return self.client.post(url, headers=self.h, **kw)

    def put(self, url, **kw):
        return self.client.put(url, headers=self.h, **kw)

    def patch(self, url, **kw):
        return self.client.patch(url, headers=self.h, **kw)

    def delete(self, url, **kw):
        return self.client.delete(url, headers=self.h, **kw)


@pytest.fixture
def admin(app_env):
    client = app_env.test_client()
    r = client.post("/api/setup", json={"username": "admin", "display_name": "Admin", "password": "adminpass1"})
    assert r.status_code == 201
    return Session(client, r.json["csrf"])


@pytest.fixture
def make_teacher(app_env, admin):
    def make(username="teacher1", password="teacherpass1"):
        r = admin.post("/api/users", json={"username": username, "display_name": username.title(),
                                           "password": password, "role": "teacher"})
        assert r.status_code == 201, r.json
        client = app_env.test_client()
        r = client.post("/api/login", json={"username": username, "password": password})
        assert r.status_code == 200
        return Session(client, r.json["csrf"])
    return make
