from dataclasses import dataclass
from typing import Any, Protocol

from app.domain.localization.embedding import TextEmbedder
from app.domain.localization.models import NodeDescription


class VectorIndexWriter(Protocol):
    def upsert(self, *, vectors: list[dict[str, Any]]) -> None:
        ...


@dataclass(frozen=True)
class IndexedFeature:
    id: str
    values: list[float]
    metadata: dict[str, Any]


class NodeFeatureIndexer:
    """Indexes node visual features using the preserved feature-level strategy."""

    def __init__(
        self,
        *,
        embedder: TextEmbedder,
        index: VectorIndexWriter,
        description_model_tag: str,
    ):
        self.embedder = embedder
        self.index = index
        self.description_model_tag = description_model_tag

    def index_nodes(self, *, floor_id: str, nodes: list[NodeDescription]) -> list[IndexedFeature]:
        indexed = []
        for node in nodes:
            for idx, feature in enumerate(node.visual_features):
                text = feature.long_form_open_description
                if not text:
                    continue

                item = IndexedFeature(
                    id=f"{floor_id}__{node.node_key}__vf_{idx}__{self.description_model_tag}",
                    values=self.embedder.encode(text),
                    metadata={
                        "floor_id": floor_id,
                        "node_id": node.node_id,
                        "location": node.location,
                        "direction": node.direction,
                        "filename": node.filename,
                        "vlm_model": self.description_model_tag,
                        "feature_index": idx,
                        "feature_type": feature.type,
                        "text": text,
                    },
                )
                indexed.append(item)
                self.index.upsert(
                    vectors=[
                        {
                            "id": item.id,
                            "values": item.values,
                            "metadata": item.metadata,
                        }
                    ]
                )
        return indexed
