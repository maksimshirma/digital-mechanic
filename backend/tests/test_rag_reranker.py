from app.config.manuals import RagConfig
from app.rag.reranker import CrossEncoderReranker


class FakeModel:
    def __init__(self) -> None:
        self.pairs = None

    def predict(self, pairs, show_progress_bar=False):
        self.pairs = pairs
        return [0.5 * len(text) for _, text in pairs]


def test_cross_encoder_scores_query_text_pairs_and_loads_lazily():
    loaded = []
    model = FakeModel()

    def loader(name):
        loaded.append(name)
        return model

    reranker = CrossEncoderReranker("BAAI/bge-reranker-v2-m3", loader)
    assert loaded == []

    assert reranker.score("q", ["ab", "abcd"]) == [1.0, 2.0]
    assert reranker.score("q", []) == []
    assert loaded == ["BAAI/bge-reranker-v2-m3"] and model.pairs == [("q", "ab"), ("q", "abcd")]


def test_reranker_is_off_by_default_in_config():
    assert RagConfig(embedding_model="m").reranker_model == ""
