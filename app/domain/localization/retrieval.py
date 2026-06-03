import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.domain.localization.image_embedding import ImageEmbedder, cosine_similarity
from app.domain.localization.embedding import TextEmbedder
from app.domain.localization.models import (
    CandidateNode,
    NodeDescription,
    NodeKey,
    QueryDescription,
    RetrievalResult,
)


class VectorIndex(Protocol):
    def query(
        self,
        *,
        vector: list[float],
        top_k: int,
        include_metadata: bool,
        filter: dict[str, Any],
    ) -> Any:
        ...


@dataclass(frozen=True)
class RetrievalConfig:
    floor_id: str
    topk: int
    description_model_tag: str
    rag_topk: int | None = None
    image_topk: int | None = None


def softmax_aggregate(scores: list[float]) -> float:
    """Log-sum-exp aggregation used for heuristic node weighting."""
    if not scores:
        return float("-inf")
    anchor = max(scores)
    return float(math.log(sum(math.exp(score - anchor) for score in scores) + 1e-9))


def build_feature_frequency_table(nodes: list[NodeDescription]) -> dict[str, int]:
    frequencies: dict[str, int] = defaultdict(int)
    for node in nodes:
        for feature in node.visual_features:
            frequencies[feature.type] += 1
    return dict(frequencies)


class FeatureFrequencyWeighting:
    def __init__(self, frequency_table: dict[str, int]):
        self.frequency_table = frequency_table

    def weight_for(self, feature_type: str) -> float:
        frequency = self.frequency_table.get(feature_type, 1)
        return 1 / (frequency + 1)


class NodeFeatureRetriever:
    """Retrieves and aggregates candidate nodes using the existing RAG logic."""

    def __init__(
        self,
        *,
        embedder: TextEmbedder,
        index: VectorIndex,
        node_descriptions: list[NodeDescription],
        config: RetrievalConfig,
    ):
        self.embedder = embedder
        self.index = index
        self.config = config
        self.nodes_by_key = {node.node_key: node for node in node_descriptions}
        self.weighting = FeatureFrequencyWeighting(
            build_feature_frequency_table(node_descriptions)
        )

    def retrieve(self, query: QueryDescription) -> RetrievalResult:
        raw_scores: dict[NodeKey, list[float]] = defaultdict(list)

        for feature in query.visual_features:
            description = feature.long_form_open_description
            if not description:
                continue

            vector = self.embedder.encode(description)
            matches = self.index.query(
                vector=vector,
                top_k=self.config.rag_topk or self.config.topk,
                include_metadata=True,
                filter={
                    "floor_id": self.config.floor_id,
                    "vlm_model": self.config.description_model_tag,
                },
            )

            weight = self.weighting.weight_for(feature.type)
            for match in matches.matches:
                node_key = self._node_key_from_match_id(match.id)
                raw_scores[node_key].append(match.score * weight)

        node_scores = {
            node_key: softmax_aggregate(scores)
            for node_key, scores in raw_scores.items()
        }
        top_nodes = sorted(node_scores.items(), key=lambda item: item[1], reverse=True)[
            : self.config.topk
        ]

        return RetrievalResult(
            node_scores=node_scores,
            rag_node_scores=node_scores,
            top_candidates=[
                self._candidate(node_key, score)
                for node_key, score in top_nodes
                if node_key in self.nodes_by_key
            ],
        )

    def _candidate(self, node_key: NodeKey, score: float) -> CandidateNode:
        node = self.nodes_by_key[node_key]
        return CandidateNode(
            floor_id=self.config.floor_id,
            node_key=node_key,
            node_id=node.node_id,
            location=node.location,
            direction=node.direction,
            score=score,
            filename=node.filename,
            description=node,
        )

    def _node_key_from_match_id(self, match_id: str) -> NodeKey:
        parts = match_id.split("__")
        if len(parts) >= 4 and parts[0] == self.config.floor_id:
            return parts[1]
        return parts[0]


class NodeImageRetriever:
    """Local image retriever that ranks node images by visual similarity."""

    def __init__(
        self,
        *,
        embedder: ImageEmbedder,
        node_descriptions: list[NodeDescription],
        config: RetrievalConfig,
    ):
        self.embedder = embedder
        self.config = config
        self.nodes_by_key = {node.node_key: node for node in node_descriptions}
        self._embedding_cache: dict[Path, list[float]] = {}

    def retrieve(self, query: QueryDescription) -> dict[NodeKey, float]:
        if not query.image_path:
            return {}

        query_path = Path(query.image_path)
        if not query_path.exists():
            return {}

        query_embedding = self._embedding_for(query_path)
        node_scores: dict[NodeKey, float] = {}

        for node in self.nodes_by_key.values():
            if not node.image_path:
                continue
            image_path = Path(node.image_path)
            if not image_path.exists():
                continue
            node_scores[node.node_key] = cosine_similarity(
                query_embedding,
                self._embedding_for(image_path),
            )

        ranked = sorted(node_scores.items(), key=lambda item: item[1], reverse=True)
        topk = self.config.image_topk or self.config.topk
        return dict(ranked[:topk])

    def _embedding_for(self, image_path: Path) -> list[float]:
        cached = self._embedding_cache.get(image_path)
        if cached is not None:
            return cached
        embedding = self.embedder.encode_file(image_path)
        self._embedding_cache[image_path] = embedding
        return embedding


class HybridNodeRetriever:
    """Intersects Pinecone RAG retrieval with local image retrieval."""

    def __init__(
        self,
        *,
        rag_retriever: NodeFeatureRetriever,
        image_retriever: NodeImageRetriever | None = None,
    ):
        self.rag_retriever = rag_retriever
        self.image_retriever = image_retriever
        self.nodes_by_key = rag_retriever.nodes_by_key
        self.config = rag_retriever.config

    def retrieve(self, query: QueryDescription) -> RetrievalResult:
        rag_result = self.rag_retriever.retrieve(query)

        if self.image_retriever is None:
            return rag_result

        image_scores = self.image_retriever.retrieve(query)
        if not image_scores:
            return rag_result

        overlap = [
            candidate.node_key
            for candidate in rag_result.top_candidates
            if candidate.node_key in image_scores
        ]
        if not overlap:
            return RetrievalResult(
                node_scores=rag_result.node_scores,
                rag_node_scores=rag_result.node_scores,
                image_node_scores=image_scores,
                overlap_node_keys=[],
                top_candidates=rag_result.top_candidates[: self.config.topk],
            )

        overlap_scores = {
            node_key: rag_result.node_scores[node_key]
            for node_key in overlap
            if node_key in rag_result.node_scores
        }
        top_overlap = sorted(
            overlap_scores.items(),
            key=lambda item: item[1],
            reverse=True,
        )[: self.config.topk]

        return RetrievalResult(
            node_scores=overlap_scores,
            rag_node_scores=rag_result.node_scores,
            image_node_scores=image_scores,
            overlap_node_keys=[node_key for node_key, _ in top_overlap],
            top_candidates=[
                self.rag_retriever._candidate(node_key, score)
                for node_key, score in top_overlap
                if node_key in self.nodes_by_key
            ],
        )
