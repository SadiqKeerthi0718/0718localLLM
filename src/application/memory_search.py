"""Rank user-supplied conversation excerpts locally without storing their contents."""
import math
import re

_STOP = set("the and for are was were with what which that this from your you how can could should about does have".split())


def words(text):
    return {w for w in re.findall(r"\w{3,}", text.casefold()) if w not in _STOP}


def validate(query, candidates):
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 400:
        raise ValueError("Enter a memory search query of up to 400 characters.")
    if not isinstance(candidates, list) or len(candidates) > 80 or not all(
            isinstance(item, str) and 1 <= len(item) <= 700 for item in candidates):
        raise ValueError("Memory search accepts up to 80 short conversation excerpts.")


def rank(workspace, query, candidates):
    validate(query, candidates)
    if not candidates:
        return {"engine": "keyword", "matches": []}
    tokens = words(query)
    lexical = [len(tokens & words(item))/max(1, len(tokens)) for item in candidates]
    scores, engine = lexical, "keyword"
    try:
        from .live import current
        from huggingface_hub import snapshot_download
        from src.retrieval.embeddings import BGEEmbedder
        with workspace._corpus_lock:
            if current.get():
                current.get().check()
            if workspace.embedder is None:
                path = snapshot_download("BAAI/bge-small-en-v1.5", local_files_only=True)
                workspace.embedder = BGEEmbedder(model_name=path)
            vectors = workspace.embedder.embed_batch([query, *candidates])
            import numpy as np
            vectors = np.asarray(vectors, dtype=float)
            norms = np.linalg.norm(vectors, axis=1)
            if vectors.shape[0] != len(candidates)+1 or not np.isfinite(vectors).all() or (norms == 0).any():
                raise ValueError("Invalid embedding vectors.")
            similarities = (vectors[1:] @ vectors[0])/(norms[1:]*norms[0])
            scores = [.75 * max(0, float(s)) + .25 * l if s >= .35 else l for s, l in zip(similarities, lexical)]
            engine = "semantic + keyword"
    except (ImportError, OSError, RuntimeError, ValueError, AttributeError, TypeError):
        pass
    threshold = .25 if engine != "keyword" else .01
    matches = sorted(((i, s) for i, s in enumerate(scores) if math.isfinite(s) and s >= threshold),
                     key=lambda row: (-row[1], row[0]))[:8]
    return {"engine": engine, "matches": [{"index": i, "score": round(score, 3)} for i, score in matches]}
