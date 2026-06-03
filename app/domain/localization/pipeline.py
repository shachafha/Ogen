from app.domain.localization.distance import DistanceEstimator
from app.domain.localization.models import (
    LocalizationRequest,
    LocalizationResult,
    NodeDescription,
)
from app.domain.localization.reasoning import LocalizationReasoner
from app.domain.localization.retrieval import NodeFeatureRetriever


class LocalizationPipeline:
    """Coordinates retrieval and reasoning while keeping their contracts separate."""

    def __init__(
        self,
        *,
        retriever: NodeFeatureRetriever,
        reasoner: LocalizationReasoner,
        relative_locations_text: str,
        distance_estimator: DistanceEstimator | None = None,
    ):
        self.retriever = retriever
        self.reasoner = reasoner
        self.relative_locations_text = relative_locations_text
        self.distance_estimator = distance_estimator

    def localize(self, request: LocalizationRequest) -> list[LocalizationResult]:
        retrieval = self.retriever.retrieve(request.query)
        results = []

        for _ in range(request.reasoning_runs):
            prediction = self.reasoner.reason(
                query_description=request.query.description,
                retrieval=retrieval,
                relative_locations_text=self.relative_locations_text,
            )

            distance = None
            if request.include_distance and self.distance_estimator is not None:
                predicted_node = self._find_predicted_node(prediction.node_key)
                if predicted_node is not None:
                    distance = self.distance_estimator.estimate(
                        node_description=predicted_node,
                        query_description=request.query,
                    )

            results.append(
                LocalizationResult(
                    floor_id=request.floor_id,
                    query_filename=request.query.filename,
                    prediction=prediction,
                    retrieval=retrieval,
                    distance=distance,
                )
            )

        return results

    def _find_predicted_node(self, node_key: str) -> NodeDescription | None:
        for candidate in self.retriever.nodes_by_key.values():
            if candidate.node_key == node_key:
                return candidate
        return None
