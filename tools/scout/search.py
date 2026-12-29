"""Search arbitrary text passages with a local encoder or a caller's embedding function."""
from pathlib import Path

import numpy as np


def local_bge(directory):
    """Load a local bge-small-zh-v1.5 ONNX export with CLS pooling."""
    directory = Path(directory)
    paths = [directory / name for name in ('tokenizer.json', 'model_quantized.onnx')]
    for path in paths:
        if not path.is_file():
            raise ValueError(f'找不到本地模型文件 {path}')
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(paths[0]))
    tokenizer.enable_padding()
    tokenizer.enable_truncation(max_length=512)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 6
    session = ort.InferenceSession(str(paths[1]), options, providers=['CPUExecutionProvider'])
    inputs = {'input_ids': 'ids', 'attention_mask': 'attention_mask', 'token_type_ids': 'type_ids'}

    def encode(texts):
        tokens = tokenizer.encode_batch(texts)
        feed = {name: np.array([getattr(t, field) for t in tokens], dtype=np.int64)
                for name, field in inputs.items()}
        return session.run(None, feed)[0][:, 0, :]

    def query(texts):
        return encode(['为这个句子生成表示以用于检索相关文章：' + t for t in texts])

    return query, encode


def _unit(vectors):
    vectors = np.asarray(vectors)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if not np.isfinite(norms).all() or (norms == 0).any():
        raise ValueError('向量应为非零且有限的值')
    return vectors / norms


def search(documents, queries, encode, *, encode_queries=None, limit=8):
    """Rank each query independently. Hits contain key, cosine, offset and original quote."""
    if isinstance(queries, str):
        queries = [queries]
    best = {q: {} for q in queries}
    if not best or any(not q.strip() for q in best) or limit < 1:
        raise ValueError('请提供非空检索问题和正的返回数量')
    targets = _unit((encode_queries or encode)(list(best)))
    batch = []

    def score():
        vectors = _unit(encode([text for _, _, text in batch]))
        for hits, scores in zip(best.values(), targets @ vectors.T, strict=True):
            for (key, offset, text), value in zip(batch, scores, strict=True):
                if key not in hits or value > hits[key][1]:
                    hits[key] = (key, float(value), offset, text)
        batch.clear()

    for key, text in documents.items():
        for offset in range(0, max(1, len(text) - 40), 60):
            quote = text[offset:offset + 100]
            if quote.strip():
                batch.append((key, offset, quote))
                if len(batch) == 32:
                    score()
    if batch:
        score()
    return {q: sorted(hits.values(), key=lambda hit: -hit[1])[:limit]
            for q, hits in best.items()}
