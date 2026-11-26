from collections.abc import Callable
from typing import Protocol

import numpy as np

PASSAGE_PREFIX = "passage: "
QUERY_PREFIX = "query: "


class Embedder(Protocol):
    def embed_passages(self, texts: list[str]) -> np.ndarray: ...

    def embed_queries(self, texts: list[str]) -> np.ndarray: ...


def _load_sentence_transformer(name: str):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(name, device="cpu")


class SentenceTransformerEmbedder:
    """Эмбеддинги e5 на CPU: префиксы `passage: ` и `query: ` требует модель.

    Модель грузится при первом вызове: старт бэкенда не ждёт загрузку весов.
    """

    def __init__(
        self, model_name: str, loader: Callable[[str], object] = _load_sentence_transformer
    ) -> None:
        self.model_name = model_name
        self._loader = loader
        self._model = None

    def _encode(self, prefix: str, texts: list[str]) -> np.ndarray:
        if self._model is None:
            self._model = self._loader(self.model_name)
        vectors = self._model.encode(
            [prefix + text for text in texts], normalize_embeddings=True, show_progress_bar=False
        )
        return np.asarray(vectors, dtype=np.float32)

    def embed_passages(self, texts: list[str]) -> np.ndarray:
        return self._encode(PASSAGE_PREFIX, texts)

    def embed_queries(self, texts: list[str]) -> np.ndarray:
        return self._encode(QUERY_PREFIX, texts)
