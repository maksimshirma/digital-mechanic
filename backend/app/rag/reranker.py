from collections.abc import Callable
from typing import Protocol


class Reranker(Protocol):
    """Кросс-энкодер: оценка пар «запрос — текст фрагмента», чем выше, тем лучше подходит."""

    def score(self, query: str, texts: list[str]) -> list[float]: ...


def _load_cross_encoder(name: str):
    from sentence_transformers import CrossEncoder

    return CrossEncoder(name, device="cpu")


class CrossEncoderReranker:
    """Кросс-энкодер на CPU; модель грузится при первом вызове, как и эмбеддинги."""

    def __init__(
        self, model_name: str, loader: Callable[[str], object] = _load_cross_encoder
    ) -> None:
        self.model_name = model_name
        self._loader = loader
        self._model = None

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        if self._model is None:
            self._model = self._loader(self.model_name)
        scores = self._model.predict([(query, text) for text in texts], show_progress_bar=False)
        return [float(s) for s in scores]
