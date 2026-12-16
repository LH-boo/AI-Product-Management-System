import io
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import httpx
import pymupdf
from PIL import Image, ImageDraw, ImageFont

from config import settings
from rag import hybrid, vector_store
from rag.document_loader import chunks_for
from rag.embedding import embed_query
from rag.readers import documents


def row(i):
    return dict(source="manual.pdf", category="products", chunk_index=i,
                content=["HX-1001 库存管理", "商品上架规则", "售后说明"][i], page=i+1, ocr=False)


class HybridTests(unittest.TestCase):
    def test_weights(self):
        a, b, c = map(row, range(3))
        hits = hybrid.fuse("HX-1001", [a, b], [b, c])
        self.assertEqual(len(hits), 3)
        self.assertAlmostEqual(hits[0]["rrf"], .25/62+.75/61)
        self.assertGreater(hybrid.weights("如何确定商品分类", [a], [b])[0], .5)
        self.assertEqual(hybrid.weights("a", [], [b]), (0, 1))
        with patch("rag.local_models.predict", return_value=[-1., 4., 1.]):
            self.assertEqual(hybrid.rerank("a", hits, 1)[0]["score"], 4.)

    def test_evaluation(self):
        from rag.evaluation import evaluate, Batch, metrics
        rows = [{"source": x} for x in ["x", "x", "y", "z"]]
        scores = metrics(rows, ["y", "z"], 2)
        self.assertEqual(scores["recall"], 0.5)
        self.assertEqual(scores["mrr"], 0.5)
        self.assertAlmostEqual(scores["ndcg"], .3868528, places=6)
        dense, sparse = row(0), dict(row(1), source="other.md")
        with patch("rag.vector_store.count", return_value=2), patch(
            "rag.evaluation.embed_query", return_value=[1.]
        ), patch("rag.vector_store.query", return_value=[dense]), patch(
            "rag.hybrid.lexical", return_value=[sparse]
        ), patch("rag.local_models.predict", return_value=[0., 1.]):
            results = evaluate(Batch(k=1, examples=[{"question":"HX-1001","sources":["other.md"]}]))
        self.assertEqual(len(results["summary"]), 5)
        self.assertEqual(results["summary"]["动态 RRF"]["recall"], 1.)
        self.assertEqual(results["summary"]["等权 RRF"]["recall"], 0.)
        self.assertEqual(results["summary"]["动态 RRF + 重排"]["recall"], 0.)

    def test_chroma(self):
        import chromadb
        from chromadb.config import Settings
        db = chromadb.EphemeralClient(Settings(anonymized_telemetry=False))
        with patch.object(vector_store, "_client", db), patch.object(settings, "DENSE_MODEL_PATH", ""), \
                patch.object(settings, "CHROMA_COLLECTION", "test"+uuid.uuid4().hex):
            vector_store.add_chunks([row(0), row(1)])
            self.assertEqual(vector_store.query(embed_query("商品上架规则"), 1)[0]["page"], 2)
            vector_store.prune([row(0)], "manual.pdf")
            self.assertEqual(vector_store.count(), 1)

    def test_es_transport(self):
        def handle(req):
            paths.append(req.url.path)
            if req.url.path.endswith("_bulk"):
                self.assertEqual(len(req.content.splitlines()), 4)
                return httpx.Response(200, json={"errors": False})
            if req.url.path.endswith("_search"):
                return httpx.Response(200, json={"hits":{"hits":[{"_source":row(1)}]}})
            return httpx.Response(200, json={})
        paths = []
        with httpx.Client(base_url="http://localhost:9200/demo/", transport=httpx.MockTransport(handle)) as es:
            with patch.object(hybrid, "client", return_value=es):
                hybrid.ensure_index()
                hybrid.sync([row(0), row(1)])
                self.assertEqual(hybrid.lexical("上架", 5), [row(1)])
        self.assertIn("/demo/_delete_by_query", paths)

    def test_formats(self):
        from docx import Document
        from openpyxl import Workbook
        from llama_index.core import Document as Node
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            word = Document()
            word.add_paragraph("库存")
            word.save(p/"a.docx")
            book = Workbook()
            book.active.append(["库存", 3])
            book.save(p/"a.xlsx")
            for ext in ("txt", "csv", "md"):
                (p/("a."+ext)).write_text("库存,3", encoding="utf8")
            for file in p.iterdir():
                result = documents(file)[0]
                self.assertIsInstance(result, Node)
                self.assertIn("库存", result.text)
            (p/"bad.pdf").write_bytes(b"not a pdf")
            with self.assertRaises(Exception):
                documents(p/"bad.pdf")

    def test_scan(self):
        image = Image.new("RGB", (880, 160), "white")
        font = ImageFont.truetype("arial.ttf", 70) if os.name == "nt" else ImageFont.truetype("DejaVuSans.ttf", 70)
        ImageDraw.Draw(image).text((50, 25), "STOCK 12345", font=font, fill="black")
        stream = io.BytesIO()
        image.save(stream, "PNG")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"mix.pdf"
            with pymupdf.open() as pdf:
                pdf.new_page().insert_text((40, 60), "Inventory")
                page = pdf.new_page(width=440, height=80)
                page.insert_image(page.rect, stream=stream.getvalue())
                pdf.save(path)
            chunks = chunks_for(path, path.name, "products")
            self.assertEqual([r["ocr"] for r in chunks], [False, True])
            self.assertIn("12345", chunks[1]["content"])

    @unittest.skipUnless(os.getenv("TEST_LOCAL_ES") == "1", "requires local Elasticsearch")
    def test_real_es(self):
        name = "hx_test_" + uuid.uuid4().hex
        with patch.object(settings, "ES_INDEX", name):
            hybrid.client.cache_clear()
            es = hybrid.client()
            try:
                hybrid.ensure_index()
                hybrid.sync([row(0), row(1)])
                self.assertEqual(hybrid.lexical("HX-1001", 4)[0]["chunk_index"], 0)
                import chromadb
                from chromadb.config import Settings
                db = chromadb.EphemeralClient(Settings(anonymized_telemetry=False))
                with patch.object(vector_store, "_client", db), patch.object(settings, "DENSE_MODEL_PATH", ""), patch.object(settings, "CHROMA_COLLECTION", name), patch("rag.local_models.predict", return_value=[0., 1.]):
                    vector_store.add_chunks([row(0), row(1)])
                    hits = hybrid.search("HX-1001", 2)
                    self.assertEqual(hits[0]["score"], 1.)
                    self.assertEqual(len(hits), 2)
                    self.assertTrue(any("bm25_rank" in h and "dense_rank" in h for h in hits))
                hybrid.sync([row(0)], "manual.pdf")
                self.assertFalse(hybrid.lexical("上架", 4))
                self.check_upload(db, name)
            finally:
                es.delete("")
                es.close()
                hybrid.client.cache_clear()

    def check_upload(self, db, name):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        from fastapi import UploadFile
        from api.rag_api import upload
        from models.knowledge_document import KnowledgeDocument
        from rag import rag_search

        engine = create_engine("sqlite://")
        KnowledgeDocument.__table__.create(engine)
        with tempfile.TemporaryDirectory() as tmp, Session(engine) as session, (
            patch.object(settings, "KNOWLEDGE_DIR", Path(tmp) / "knowledge")
        ), patch.object(vector_store, "_client", db), patch.object(
            settings, "CHROMA_COLLECTION", name
        ), patch.object(settings, "DENSE_MODEL_PATH", ""):
            data = UploadFile(filename="test.md", file=io.BytesIO(b"SKU-9876 return policy"))
            self.assertEqual(upload(data, "products", session)["code"], 200)
            self.assertEqual(rag_search.index_all_knowledge(session)["chunk_count"], 1)
            self.assertEqual(session.query(KnowledgeDocument).count(), 1)
            with patch("rag.local_models.predict", return_value=[.75]):
                found = rag_search.search("SKU-9876")
            self.assertEqual(found["sources"], ["products/test.md"])
            self.assertEqual(found["results"][0]["bm25_rank"], 1)
            self.assertEqual(found["results"][0]["dense_rank"], 1)
            from rag.evaluation import Batch, evaluate
            with patch("rag.local_models.predict", return_value=[.75]):
                report = evaluate(Batch(examples=[{"question":"SKU-9876","sources":["products/test.md"]}]))
            self.assertEqual(len(report["summary"]), 5)
            for scores in report["summary"].values():
                self.assertEqual(scores["recall"], 1.)
        engine.dispose()
