from dataclasses import dataclass, field
from typing import Any


Direction = str
NodeKey = str


def make_node_key(location: int | str, direction: str) -> NodeKey:
    return f"{location}_{direction.lower()}"


def make_node_id(location: int | str) -> str:
    return f"node_{location}"


@dataclass(frozen=True)
class VisualFeature:
    type: str
    description: str
    long_form_open_description: str
    laterality: str = "unknown"
    distance_bucket: str = "unknown"
    verticality: str = "unknown"
    distance_from_camera_m: float | None = None
    any_text: str = ""
    relative_location: str = ""

    @classmethod
    def from_prompt_payload(cls, payload: dict[str, Any]) -> "VisualFeature":
        distance = payload.get("distance_from_camera_m")
        try:
            distance = float(distance) if distance not in (None, "", "unknown") else None
        except (TypeError, ValueError):
            distance = None

        return cls(
            type=str(payload.get("type", "unknown")),
            description=str(payload.get("description", "")),
            long_form_open_description=str(payload.get("Long form open description", "")),
            laterality=str(payload.get("relative_position_laterality", "unknown")),
            distance_bucket=str(payload.get("relative_position_distance", "unknown")),
            verticality=str(payload.get("relative_position_verticality", "unknown")),
            distance_from_camera_m=distance,
            any_text=str(payload.get("any_text", "")),
            relative_location=str(
                payload.get("Location relative to other objects in the environment", "")
            ),
        )


@dataclass(frozen=True)
class ImageDescription:
    description: dict[str, Any]
    filename: str = ""
    image_path: str = ""
    model: str = ""
    model_tag: str = ""

    @property
    def visual_features(self) -> list[VisualFeature]:
        return [
            VisualFeature.from_prompt_payload(item)
            for item in self.description.get("visual_feature", [])
        ]


@dataclass(frozen=True)
class NodeDescription(ImageDescription):
    location: int | str = ""
    direction: Direction = ""

    @property
    def node_key(self) -> NodeKey:
        return make_node_key(self.location, self.direction)

    @property
    def node_id(self) -> str:
        return make_node_id(self.location)

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "NodeDescription":
        return cls(
            filename=str(record.get("filename", "")),
            image_path=str(record.get("image_path", "")),
            location=record.get("location", ""),
            direction=str(record.get("direction", "")).lower(),
            description=record.get("description", {}),
            model=str(record.get("model", "")),
            model_tag=str(record.get("model_tag", "")),
        )

    def to_record(self) -> dict[str, Any]:
        return {
            "filename": self.filename,
            "location": self.location,
            "direction": self.direction,
            "description": self.description,
        }


@dataclass(frozen=True)
class QueryDescription(ImageDescription):
    true_nodes: list[int] | None = None
    true_direction: Direction | None = None

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "QueryDescription":
        return cls(
            filename=str(record.get("filename", "")),
            image_path=str(record.get("image_path", "")),
            true_nodes=record.get("true_nodes"),
            true_direction=record.get("true_direction"),
            description=record.get("description", {}),
            model=str(record.get("model", "")),
            model_tag=str(record.get("model_tag", "")),
        )


@dataclass(frozen=True)
class CandidateNode:
    floor_id: str
    node_key: NodeKey
    node_id: str
    location: int | str
    direction: Direction
    score: float
    filename: str = ""
    description: NodeDescription | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "floor_id": self.floor_id,
            "node_key": self.node_key,
            "node_id": self.node_id,
            "location": self.location,
            "direction": self.direction,
            "score": round(self.score, 6),
            "filename": self.filename,
        }


@dataclass(frozen=True)
class RetrievalResult:
    node_scores: dict[NodeKey, float]
    top_candidates: list[CandidateNode]
    rag_node_scores: dict[NodeKey, float] = field(default_factory=dict)
    image_node_scores: dict[NodeKey, float] = field(default_factory=dict)
    overlap_node_keys: list[NodeKey] = field(default_factory=list)


@dataclass(frozen=True)
class ReasoningResult:
    identified_location: str
    facing_direction: Direction
    reasoning: str
    full_answer: str
    raw_response: str

    @property
    def node_key(self) -> NodeKey:
        return make_node_key(self.identified_location, self.facing_direction)


@dataclass(frozen=True)
class DistanceEstimate:
    distance_m: float | None
    relative_location: str
    confidence: float | None
    reason: str
    key_cues: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class LocalizationRequest:
    floor_id: str
    query: QueryDescription
    topk: int
    reasoning_runs: int = 1
    include_distance: bool = False


@dataclass(frozen=True)
class LocalizationResult:
    floor_id: str
    query_filename: str
    prediction: ReasoningResult
    retrieval: RetrievalResult
    distance: DistanceEstimate | None = None

    @property
    def node_id(self) -> str:
        return make_node_id(self.prediction.identified_location)

    def to_dict(self) -> dict[str, Any]:
        return {
            "floor_id": self.floor_id,
            "query_filename": self.query_filename,
            "prediction": {
                "node_id": self.node_id,
                "location": self.prediction.identified_location,
                "facing_direction": self.prediction.facing_direction,
                "reasoning": self.prediction.reasoning,
                "full_answer": self.prediction.full_answer,
            },
            "top_candidates": [
                candidate.to_dict() for candidate in self.retrieval.top_candidates
            ],
            "distance": None
            if self.distance is None
            else {
                "distance_m": self.distance.distance_m,
                "relative_location": self.distance.relative_location,
                "confidence": self.distance.confidence,
                "reason": self.distance.reason,
                "key_cues": self.distance.key_cues,
            },
        }
