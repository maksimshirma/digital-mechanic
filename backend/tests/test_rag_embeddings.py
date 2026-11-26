import numpy as np

from app.config.manuals import ManualsConfig, RagConfig, check_manual_models
from app.rag.embeddings import SentenceTransformerEmbedder


class RecordingModel:
    def __init__(self, name: str) -> None:
        self.name = name
        self.seen: list[str] = []

    def encode(self, texts, **kwargs):
        self.seen.extend(texts)
        return np.ones((len(texts), 4))


def _embedder(name="m"):
    models: list[RecordingModel] = []

    def loader(n):
        models.append(RecordingModel(n))
        return models[-1]

    return SentenceTransformerEmbedder(name, loader), models


def test_passages_are_encoded_with_prefix():
    embedder, models = _embedder()
    vectors = embedder.embed_passages(["torque 120"])
    assert models[0].seen == ["passage: torque 120"]
    assert vectors.shape == (1, 4) and vectors.dtype == np.float32


def test_queries_get_query_prefix():
    embedder, models = _embedder()
    embedder.embed_queries(["torque"])
    assert models[0].seen == ["query: torque"]


def test_model_name_comes_from_config_and_loads_lazily():
    config = RagConfig(embedding_model="other/model")
    embedder, models = _embedder(config.embedding_model)
    assert models == []
    embedder.embed_passages(["x"])
    assert models[0].name == "other/model"


def test_manual_model_not_in_fleet_is_config_error():
    manuals = ManualsConfig.model_validate(
        {"manuals": [{"file": "a.pdf", "title": "A", "engine_models": ["ЯМЗ-236М2", "Нет-1"]}]}
    )
    lines = check_manual_models(manuals, {"ЯМЗ-236М2"})
    assert lines == ["config/manuals.yaml: manuals.0.engine_models — «Нет-1» нет в реестре ТС"]
    assert check_manual_models(manuals, {"ЯМЗ-236М2", "Нет-1"}) == []
