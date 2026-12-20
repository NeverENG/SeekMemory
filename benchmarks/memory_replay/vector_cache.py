"""Store benchmark embeddings by corpus and model identity in an optional local cache.

用可选的本机缓存，按语料与模型标识保存评测向量。
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
import json
import os
from pathlib import Path

import numpy as np

from core.domain.memory.source import Source
from .vector_model import BATCH_SIZE, DIMENSIONS, OllamaEmbeddings

DTYPE = np.dtype("<f4")
ROW_BYTES = DIMENSIONS * DTYPE.itemsize


def normalized(rows: list[list[float]], count: int) -> np.ndarray:
    """Validate and normalize every returned vector for cosine scoring / 校验向量并归一化，以计算余弦相似度。"""
    try:
        matrix = np.asarray(rows, dtype=DTYPE)
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Ollama returned invalid embeddings") from None
    if matrix.shape != (count, DIMENSIONS) or not np.isfinite(matrix).all():
        raise ValueError("Ollama returned invalid embeddings")
    norms = np.linalg.norm(matrix, axis=1)
    if (norms <= 0).any() or not np.isfinite(norms).all():
        raise ValueError("Ollama returned an invalid embedding norm")
    return matrix / norms[:, None]


def _checkpoint(path: Path, state: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _encode(folder: Path, identity: dict, sources: Sequence[Source], embedder: OllamaEmbeddings,
            progress: Callable[[int, int], None]) -> np.memmap:
    manifest = folder / "manifest.json"
    vectors = folder / "vectors.f32"
    count = len(sources)
    # Bump the format if ordered rows, normalization or document encoding change.
    # 行序、归一化或文档编码变更时，升级缓存格式版本。
    state = {"schema": 1, "identity": identity, "rows": 0}
    if manifest.exists():
        previous = json.loads(manifest.read_text(encoding="utf-8"))
        if previous["schema"] != state["schema"] or previous["identity"] != identity:
            raise ValueError("Vector cache does not match the model or corpus; use another cache directory")
        state = previous
    elif vectors.exists():
        raise ValueError("Vector file has no matching cache manifest")
    else:
        _checkpoint(manifest, state)
    done = state["rows"]
    if (type(done) is not int or not 0 <= done <= count or (done < count and done % BATCH_SIZE)
            or (vectors.stat().st_size if vectors.exists() else 0) < done * ROW_BYTES):
        raise ValueError("Incomplete or invalid vector checkpoint")
    progress(done, count)
    if done < count:
        with vectors.open("a+b") as stream:
            # A crash before the manifest update can leave an unconfirmed tail.
            # 批次在台账更新前中断时，丢弃未确认的尾部。
            stream.truncate(done * ROW_BYTES)
            for start in range(done, count, BATCH_SIZE):
                texts = [source.text for source in sources[start:start + BATCH_SIZE]]
                batch = normalized(embedder.embed(texts), len(texts))
                stream.write(batch.astype(DTYPE, copy=False).tobytes())
                stream.flush()
                os.fsync(stream.fileno())
                committed = start + len(texts)
                state["rows"] = committed
                _checkpoint(manifest, state)
                if committed % (8 * BATCH_SIZE) == 0 or committed == count:
                    progress(committed, count)
    if vectors.stat().st_size != count * ROW_BYTES:
        raise ValueError("Vector cache size differs from the completed checkpoint")
    return np.memmap(vectors, mode="r", dtype=DTYPE, shape=(count, DIMENSIONS))


def document_vectors(folder: Path, identity: dict, sources: Sequence[Source], embedder: OllamaEmbeddings,
                     progress: Callable[[int, int], None]) -> np.memmap:
    """Allow one cache writer and resume only verified batches / 缓存仅允许单个写入者，从已确认批次继续。"""
    folder.mkdir(parents=True, exist_ok=True)
    lock = folder / "running.lock"
    try:
        with lock.open("x", encoding="utf-8") as handle:
            handle.write(f"{os.getpid()}\n")
    except FileExistsError as exc:
        raise ValueError("Vector cache is locked; check the PID in running.lock") from exc
    try:
        return _encode(folder, identity, sources, embedder, progress)
    finally:
        lock.unlink()
