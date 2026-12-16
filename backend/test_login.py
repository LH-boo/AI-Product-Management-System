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
        db.add(User(username="tester", role="admin", nickname="测试员", password=digest("local-test")))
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

    def test_permissions(self):
        from api.auth_api import permitted
        self.assertTrue(permitted("operations", "POST", "/api/orders"))
        self.assertFalse(permitted("operations", "POST", "/api/inventory/in"))
        self.assertTrue(permitted("warehouse", "POST", "/api/inventory/in"))
        self.assertFalse(permitted("warehouse", "DELETE", "/api/products/2"))
        self.client.post("/api/auth/login", json=self.body)
        with self.sessions.begin() as db:
            db.get(User, 1).role = "user"
        for path in ["/api/ai/rag/evaluate", "/api/ai/models/check", "/api/ai/mcp/call",
                     "/api/ai/rag/reindex", "/api/products"]:
            self.assertEqual(self.client.post(path, json={}).status_code, 403)
        self.assertEqual(self.client.get("/api/logs").status_code, 403)
        with self.sessions.begin() as db:
            db.get(User, 1).role = "operations"
        self.assertEqual(self.client.put("/api/products/1", json={"stock":10}).status_code, 403)
        self.assertEqual(self.client.delete("/api/products/1").status_code, 403)
        self.assertEqual(self.client.get("/api/ai/history").status_code, 200)

    def test_conversation(self):
        self.client.post("/api/auth/login", json=self.body)
        with patch("services.intent.enabled", return_value=True), patch(
            "services.intent.predict", return_value={"label":"chat","route":"chat"}
        ) as predict, patch("services.ai_service.chat", side_effect=["商品 A", "商品 A 有多少库存", "10 件", "独立回答"]) as chat:
            for sid,q in [("a","哪个商品热销"),("a","它呢"),("b","另一件")]:
                data = self.client.post("/api/ai/chat", json={"question":q,"session_id":sid}).json()["data"]
                self.assertTrue(data["answer"])
            self.assertEqual(predict.call_args_list[1].args[0], "商品 A 有多少库存")
            self.assertEqual(chat.call_args_list[1].args[0][-2]["content"], "商品 A")
            self.assertEqual(len(chat.call_args_list[-1].args[0]), 2)
            self.assertEqual([r["title"] for r in self.client.get("/api/ai/conversations").json()["data"]], ["另一件","它呢"])

    def test_disabled(self):
        self.assertEqual(self.client.post("/api/auth/login", json={**self.body,"password":"wrong"}).status_code, 401)
        self.client.post("/api/auth/login", json=self.body)
        with self.sessions.begin() as db:
            db.get(User, 1).status = 0
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.client.post("/api/auth/login", json=self.body).status_code, 401)
