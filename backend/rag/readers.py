"""LlamaIndex file readers with page-level OCR routing."""
import csv
import io
import re
import zipfile
from functools import lru_cache
from pathlib import Path

from llama_index.core import Document
from llama_index.core.readers.base import BaseReader

SUFFIXES = {".txt", ".md", ".csv", ".docx", ".xlsx", ".pdf", ".jpg", ".jpeg", ".png"}


@lru_cache(maxsize=1)
def engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR()


def ocr(image):
    import numpy as np
    result, _ = engine()(np.asarray(image.convert("RGB"))[:, :, ::-1].copy())
    return "\n".join(line[1] for line in result or [])


def clean(text):
    return re.sub(r"\n{3,}", "\n\n", "\n".join(x.strip() for x in text.splitlines())).strip()


def pdf_pages(path):
    import pymupdf
    from PIL import Image
    with pymupdf.open(path) as pdf:
        if not pdf.is_pdf or pdf.needs_pass or len(pdf) > 300:
            raise ValueError("PDF 非法、已加密或超过 300 页")
        for page in pdf:
            text = clean(page.get_text("text", sort=True))
            area = page.rect.get_area()
            scanned = any(pymupdf.Rect(img["bbox"]).get_area() > .45 * area
                          for img in page.get_image_info())
            if not text or text.count("\ufffd") > len(text) * .1 or (scanned and len(text) < 80):
                scale = min(2.5, 3200 / max(page.rect.width, page.rect.height, 1))
                pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB)
                result = ocr(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
                if result:
                    yield page.number + 1, True, result
                    continue
            if text:
                yield page.number + 1, False, text


def parts(path):
    ext = path.suffix.lower()
    if ext == ".pdf":
        yield from pdf_pages(path)
        return
    if ext in {".jpg", ".jpeg", ".png"}:
        from PIL import Image, ImageOps
        with Image.open(path) as im:
            if im.format != ("PNG" if ext == ".png" else "JPEG") or im.width*im.height > 25000000:
                raise ValueError("图片格式不匹配或超过 2500 万像素")
            yield 1, True, ocr(ImageOps.exif_transpose(im))
        return
    if ext in {".docx", ".xlsx"}:
        with zipfile.ZipFile(path) as z:
            if sum(e.file_size for e in z.infolist()) > 100 * 1024**2:
                raise ValueError("Office 文件解压后超过 100 MB")
        if ext == ".docx":
            from docx import Document as Word
            doc = Word(path)
            rows = [p.text for p in doc.paragraphs]
            rows.extend(" | ".join(c.text for c in row.cells) for t in doc.tables for row in t.rows)
            yield 1, False, "\n".join(rows)
        else:
            from openpyxl import load_workbook
            book = load_workbook(path, read_only=True, data_only=True)
            try:
                for i, sheet in enumerate(book, 1):
                    rows = [" | ".join(str(x) for x in row if x is not None)
                            for row in sheet.iter_rows(values_only=True)]
                    if any(rows):
                        yield i, False, sheet.title + "\n" + "\n".join(rows)
            finally:
                book.close()
        return
    raw = path.read_bytes()
    if b"\0" in raw or raw.startswith((b"%PDF", b"PK\x03\x04")):
        raise ValueError("文件内容与文本扩展名不匹配")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("gb18030")
    if ext == ".csv":
        text = "\n".join(" | ".join(row) for row in csv.reader(io.StringIO(text), strict=True))
    yield 1, False, text


class KnowledgeReader(BaseReader):
    def load_data(self, file, extra_info=None, **kwargs):
        docs = []
        for page, used_ocr, text in parts(Path(file)):
            value = clean(text)
            if value:
                docs.append(Document(text=value, metadata={"page": page, "ocr": used_ocr}))
        if not docs:
            raise ValueError("文档为空或 OCR 未识别出文字")
        return docs


def documents(path):
    path = Path(path)
    if path.suffix.lower() not in SUFFIXES or not path.is_file():
        raise ValueError("不支持的文件或文件不存在")
    return KnowledgeReader().load_data(path)
