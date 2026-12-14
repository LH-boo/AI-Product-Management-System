"""在 backend 目录运行 python -m unittest test_intent。"""
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import patch, MagicMock
from config import settings
from services import intent, ai_service
from agent import agentclient
from utils import llm
from rag import embedding


def reply(content="", calls=None):
    return Obj(choices=[Obj(message=Obj(content=content, tool_calls=calls))])


def tool(name):
    return Obj(id="1", function=Obj(name=name, arguments="{}"))


class IntentTests(unittest.TestCase):
    def setUp(self):
        config = patch.multiple(settings, INTENT_BASE_URL="http://127.0.0.1:8002/v1",
                                INTENT_MODEL_PATH="", INTENT_LABEL_MAP="{}",
                                INTENT_THRESHOLD=0.65, EMBEDDING_API_KEY="unused")
        config.start()
        self.addCleanup(config.stop)
        self.real_client = llm.local_client
        client = patch.object(llm, "local_client")
        self.create = client.start().return_value.chat.completions.create
        self.addCleanup(client.stop)
        self.db = MagicMock()

    def ask(self):
        return ai_service.chat_with_ai("测试问题", db=self.db)

    def test_local_address(self):
        with self.assertRaises(ValueError):
            self.real_client("https://example.com/v1")

    def test_mapping(self):
        settings.INTENT_LABEL_MAP = '{"0":"order","售后":"knowledge"}'
        self.assertEqual(intent.resolve("LABEL_0", .8, 0)["label"], "order")
        self.assertEqual(intent.resolve("售后", .7)["route"], "rag")
        self.assertEqual(intent.resolve("order", .5)["route"], "clarify")

    def test_unknown(self):
        self.create.return_value = reply("not_a_label")
        self.assertEqual(self.ask()["intent"]["route"], "clarify")
        self.create.assert_called_once()

    def test_chat(self):
        self.create.side_effect = [reply('{"intent":"chat"}'), reply("你好")]
        self.assertEqual(self.ask()["answer"], "你好")
        self.assertEqual(self.create.call_args.kwargs["model"], settings.LLM_MODEL)

    def test_knowledge(self):
        self.create.return_value = reply("knowledge")
        with patch.object(ai_service.rag_search, "rag_answer", return_value={"answer":"政策", "refs":["a"]}):
            self.assertEqual(self.ask()["refs"], ["a"])
        self.assertFalse(embedding.has_embedding_key())

    def test_inventory(self):
        self.create.side_effect = [reply("inventory"), reply(calls=[tool("get_low_stock_products")]), reply("结果")]
        with patch.object(agentclient, "call_tool", return_value=[]) as call:
            self.assertEqual(self.ask()["answer"], "结果")
            call.assert_called_once_with("get_low_stock_products", {})
        tools = self.create.call_args.kwargs["tools"]
        self.assertEqual({t["function"]["name"] for t in tools}, set(intent.GROUPS["inventory"]))

    def test_block(self):
        self.create.side_effect = [reply("inventory"), reply(calls=[tool("search_order")])]
        with patch.object(agentclient, "call_tool") as call:
            self.assertIn("不允许", self.ask()["answer"])
            call.assert_not_called()

    def test_legacy(self):
        settings.INTENT_BASE_URL = ""
        with patch.object(ai_service.rag_search, "rag_answer", return_value={"answer":"原结果", "refs":["a"]}):
            self.assertEqual(self.ask()["answer"], "原结果")
        self.create.assert_not_called()
