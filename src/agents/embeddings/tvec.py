"""T-VEC embedding client.

Per `docs_netgraph/07-wiki_spec.md` § Retrieval surface + § Embedding
refresh. T-VEC is a telecom-tuned 768-dim sentence encoder
(`settings.embedding_model_id = "NetoAI/T-VEC"`).

Iter 7 strategy: load the model **locally** via `sentence-transformers`
when available; fall back to a deterministic hash-based pseudo-embedding
when not. The fallback exists so:
  - Tests don't depend on a multi-GB model download
  - CI smokes the ingest pipeline without GPU
  - Dev laptops without the model can still exercise the retrieval flow

Real production sets `EMBEDDING_BACKEND=tvec` (env), which loads the
real model on first call.
"""

from __future__ import annotations

import hashlib
import os
import struct
from typing import Protocol

from src.common.config import settings
from src.common.logging import logger

EMBEDDING_DIM: int = 768


class _Encoder(Protocol):
    def encode(self, texts: list[str]) -> list[list[float]]: ...


def _deterministic_pseudo_embed(text: str) -> list[float]:
    """Build a stable 768-dim unit-length vector from `text`'s SHA-512.

    Strategy: pull unsigned 64-bit ints from successive SHA-512 digests,
    map each to [-1, 1) by `(u/2^63) - 1`. Avoids the NaN/Inf trap of
    interpreting raw SHA bytes as IEEE-754 doubles. L2-normalises at the
    end. Deterministic: same input → byte-identical vector.
    """
    out: list[float] = []
    round_i = 0
    while len(out) < EMBEDDING_DIM:
        material = f"{round_i}:{text}".encode("utf-8")
        digest = hashlib.sha512(material).digest()  # 64 bytes = 8 u64
        for i in range(0, 64, 8):
            u = struct.unpack(">Q", digest[i:i + 8])[0]  # unsigned 64-bit
            # Map to [-1.0, 1.0) — avoids NaN/Inf entirely.
            f = (u / (1 << 63)) - 1.0
            out.append(f)
            if len(out) == EMBEDDING_DIM:
                break
        round_i += 1
    out = out[:EMBEDDING_DIM]
    norm = sum(x * x for x in out) ** 0.5 or 1.0
    return [x / norm for x in out]


class _PseudoEncoder:
    """Deterministic hash-based fallback used when the real model isn't loaded."""

    def encode(self, texts: list[str]) -> list[list[float]]:
        return [_deterministic_pseudo_embed(t) for t in texts]


class _SentenceTransformerEncoder:
    """Real sentence-transformers backend. Imports lazily."""

    def __init__(self, model_id: str) -> None:
        from sentence_transformers import SentenceTransformer  # noqa: PLC0415
        self._model = SentenceTransformer(model_id)
        log = logger.bind(process="agents", component="tvec")
        try:
            log.info("T-VEC model loaded", model_id=model_id)
        except Exception:  # noqa: BLE001
            pass

    def encode(self, texts: list[str]) -> list[list[float]]:
        arr = self._model.encode(texts, normalize_embeddings=True)
        return [list(map(float, row)) for row in arr]


class TVECClient:
    """Process-singleton T-VEC client.

    Backend selection:
      - `EMBEDDING_BACKEND=tvec` → real `sentence-transformers` load
      - `EMBEDDING_BACKEND=pseudo` (default) → deterministic hash fallback
    """

    def __init__(self, *, backend: str | None = None) -> None:
        backend = (backend or os.environ.get("EMBEDDING_BACKEND") or "pseudo").lower()
        self._backend_name = backend
        if backend == "tvec":
            try:
                self._encoder: _Encoder = _SentenceTransformerEncoder(
                    settings.embedding_model_id
                )
            except Exception as exc:  # noqa: BLE001
                logger.bind(process="agents").warning(
                    "T-VEC load failed; falling back to deterministic pseudo",
                    error=str(exc),
                )
                self._encoder = _PseudoEncoder()
                self._backend_name = "pseudo"
        else:
            self._encoder = _PseudoEncoder()

    @property
    def backend(self) -> str:
        return self._backend_name

    def encode(self, text: str) -> list[float]:
        return self._encoder.encode([text])[0]

    def encode_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return self._encoder.encode(texts)


_client: TVECClient | None = None


def get_tvec_client() -> TVECClient:
    global _client
    if _client is None:
        _client = TVECClient()
    return _client


def reset_tvec_client() -> None:
    """Test helper — forces re-instantiation on next get_tvec_client()."""
    global _client
    _client = None


__all__ = [
    "EMBEDDING_DIM",
    "TVECClient",
    "get_tvec_client",
    "reset_tvec_client",
]
