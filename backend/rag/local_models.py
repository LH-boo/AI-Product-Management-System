"""Offline BERT-style ONNX encoders or local Hugging Face models."""
from functools import lru_cache
from pathlib import Path
import numpy as np

from config import settings


@lru_cache(maxsize=2)
def load(directory, ranker):
    path = Path(directory)
    if not directory or not path.is_dir():
        raise ValueError("请配置本地 RERANKER_PATH 和 DENSE_MODEL_PATH 权重目录")
    if (path / "model.onnx").is_file():
        import onnxruntime as ort
        from tokenizers import Tokenizer
        tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        tokenizer.enable_truncation(max_length=512, strategy="longest_first")
        pad = tokenizer.token_to_id("[PAD]")
        if pad is None:
            pad = tokenizer.token_to_id("<pad>")
        if pad is None:
            raise ValueError("tokenizer 缺少 padding token")
        tokenizer.enable_padding(pad_id=pad)
        return tokenizer, ort.InferenceSession(str(path / "model.onnx"), providers=["CPUExecutionProvider"])
    from sentence_transformers import CrossEncoder, SentenceTransformer
    cls = CrossEncoder if ranker else SentenceTransformer
    return None, cls(str(path.resolve()), device=settings.RAG_DEVICE, local_files_only=True)


def run(tokenizer, session, items):
    encoded = tokenizer.encode_batch(items)
    arrays = {"input_ids": [e.ids for e in encoded],
              "attention_mask": [e.attention_mask for e in encoded],
              "token_type_ids": [e.type_ids for e in encoded]}
    feeds = {i.name: np.asarray(arrays[i.name], dtype=np.int32 if i.type == "tensor(int32)" else np.int64)
             for i in session.get_inputs()}
    return session.run(None, feeds)[0]


def encode(texts):
    tok, model = load(settings.DENSE_MODEL_PATH, False)
    if tok is None:
        return model.encode(texts, normalize_embeddings=True).tolist()
    values = run(tok, model, texts)
    if values.ndim == 3:
        values = values[:, 0, :]
    if values.ndim != 2:
        raise ValueError("向量模型必须输出句向量或 token 隐状态")
    return (values / np.maximum(np.linalg.norm(values, axis=1, keepdims=True), 1e-12)).tolist()


def predict(text, passages):
    tok, model = load(settings.RERANKER_PATH, True)
    pairs = [(text, p) for p in passages]
    if tok is None:
        return np.asarray(model.predict(pairs, batch_size=8)).reshape(-1).tolist()
    scores = []
    for i in range(0, len(pairs), 8):
        scores.extend(run(tok, model, pairs[i:i+8]).reshape(-1).tolist())
    return scores
