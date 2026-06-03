from typing import Protocol


class TextEmbedder(Protocol):
    def encode(self, text: str) -> list[float]:
        ...


class SentenceTransformerEmbedder:
    """Embedding adapter used by the preserved RAG pipeline."""

    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self._model = SentenceTransformer(model_name)

    def encode(self, text: str) -> list[float]:
        return self._model.encode(text).tolist()

    def dimension(self) -> int:
        return int(self._model.get_sentence_embedding_dimension())
