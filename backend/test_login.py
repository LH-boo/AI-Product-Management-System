"""Run with python -m unittest test_login. Only uses in-memory SQLite."""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.auth_api import LoginSession, digest
from database import get_db
from main import app
from models.user import User
from models.chat_history import ChatHistory
from models.agent_log import AgentLog


def isolated_app():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    for model in (LoginSession, User, ChatHistory, AgentLog):
        model.__table__.create(engine)
    sessions = sessionmaker(bind=engine)
    with sessions.begin() as db:
        db.add(User(username="tester", nickname="测试员", password=digest("local-test")))
    def database():
        with sessions() as db:
            yield db
    app.dependency_overrides[get_db] = database
    return sessions


class LoginTests(unittest.TestCase):
    def setUp(self):
        self.sessions = isolated_app()
        self.addCleanup(app.dependency_overrides.pop, get_db)
        mock = patch("api.auth_api.SessionLocal", self.sessions)
        mock.start()
        self.addCleanup(mock.stop)
        self.client = TestClient(app, follow_redirects=False)
        self.addCleanup(self.client.close)
        self.body = dict(username="tester", password="local-test", remember=True)

    def test_guard(self):
        self.assertEqual(self.client.get("/pages/dashboard.html").status_code, 303)
        self.assertEqual(self.client.get("/api/products").status_code, 401)
        self.assertEqual(self.client.get("/pages/login.html").status_code, 200)
        self.assertEqual(self.client.post("/api/auth/login", json=self.body,
                         headers={"Origin":"https://other.test"}).status_code, 403)

    def test_revocation(self):
        res = self.client.post("/api/auth/login", json=self.body)
        self.assertEqual(res.status_code, 200)
        self.assertIn("Max-Age=604800", res.headers["set-cookie"])
        self.assertIn("HttpOnly", res.headers["set-cookie"])
        self.assertEqual(self.client.get("/api/auth/me").json()["data"]["nickname"], "测试员")
        old = self.client.cookies["hx_session"]
        self.client.post("/api/auth/logout")
        self.client.cookies.set("hx_session", old)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        with self.sessions() as db:
            self.assertTrue(db.get(User, 1).password.startswith("pbkdf2_sha256$"))

    def test_private_history_and_trace(self):
        with self.sessions.begin() as db:
            db.add(User(username="second", password=digest("local-test")))
        for name in ["tester", "second"]:
            self.assertEqual(self.client.post("/api/auth/login", json={**self.body, "username": name}).status_code, 200)
            self.assertEqual(self.client.get("/api/ai/history").json()["data"], [])
            self.assertEqual(self.client.get("/api/ai/trace").json()["data"], [])
            with patch("services.intent.enabled", return_value=True), patch(
                "services.intent.predict", return_value={"label":"inventory","route":"agent"}
            ), patch("agent.agentclient._run_with_llm", return_value="ok"):
                result = self.client.post("/api/ai/chat", json={"question":name})
                self.assertEqual(result.json()["code"], 200)
            for endpoint in ("history", "trace"):
                rows = self.client.get("/api/ai/"+endpoint).json()["data"]
                self.assertEqual([(r["question"], r["session_id"]) for r in rows], [(name, "default")])

    def test_disabled(self):
        self.assertEqual(self.client.post("/api/auth/login", json={**self.body,"password":"wrong"}).status_code, 401)
        self.client.post("/api/auth/login", json=self.body)
        with self.sessions.begin() as db:
            db.get(User, 1).status = 0
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.client.post("/api/auth/login", json=self.body).status_code, 401)
