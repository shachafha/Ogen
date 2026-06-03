from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class Direction(str, Enum):
    NORTH = "north"
    EAST = "east"
    SOUTH = "south"
    WEST = "west"


CAPTURE_DIRECTIONS: tuple[Direction, ...] = (
    Direction.NORTH,
    Direction.EAST,
    Direction.SOUTH,
    Direction.WEST,
)


@dataclass(frozen=True)
class FloorCreate:
    floor_id: str
    name: str
    building_name: str | None = None
    level_label: str | None = None
    meters_per_pixel: float | None = None


@dataclass(frozen=True)
class NodeCreate:
    x: float
    y: float
    type: str = "location"
    corridors: tuple[str, ...] = ()


@dataclass(frozen=True)
class EdgeCreate:
    a: str
    b: str
    direction_code: str
    length_m: float
    corridor: str = ""
    bidirectional: bool = True


@dataclass(frozen=True)
class FloorNode:
    node_id: str
    location: int
    x: float
    y: float
    type: str = "location"
    corridors: tuple[str, ...] = ()

    def to_graph_payload(self) -> dict:
        return {
            "id": self.node_id,
            "location": self.location,
            "type": self.type,
            "corridors": list(self.corridors),
            "x": self.x,
            "y": self.y,
        }


@dataclass(frozen=True)
class FloorEdge:
    edge_id: str
    a: str
    b: str
    corridor: str
    length_m: float
    direction_code: str

    def to_graph_payload(self) -> dict:
        return {
            "id": self.edge_id,
            "a": self.a,
            "b": self.b,
            "corridor": self.corridor,
            "len": self.length_m,
            "dir": self.direction_code,
        }


@dataclass(frozen=True)
class FloorMap:
    floor_id: str
    name: str
    shared_index_name: str
    floorplan_path: Path | None
    graph_path: Path
    meters_per_pixel: float | None = None


@dataclass(frozen=True)
class FloorRoom:
    room_id: str
    label: str
    room_type: str
    polygon: tuple[tuple[float, float], ...]
    text: str = ""
    confidence: float | None = None

    def to_payload(self) -> dict[str, Any]:
        return {
            "id": self.room_id,
            "label": self.label,
            "type": self.room_type,
            "text": self.text,
            "polygon": [{"x": x, "y": y} for x, y in self.polygon],
            "confidence": self.confidence,
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "FloorRoom":
        points = []
        for point in payload.get("polygon", []):
            if isinstance(point, dict):
                points.append((float(point["x"]), float(point["y"])))
            else:
                points.append((float(point[0]), float(point[1])))
        return cls(
            room_id=str(payload.get("id", "")),
            label=str(payload.get("label", "")),
            room_type=str(payload.get("type", "room")),
            text=str(payload.get("text", "")),
            polygon=tuple(points),
            confidence=payload.get("confidence"),
        )


@dataclass(frozen=True)
class RoomExtractionResult:
    floor_id: str
    image_width: int
    image_height: int
    rooms: tuple[FloorRoom, ...]
    warnings: tuple[str, ...] = ()

    def to_payload(self) -> dict[str, Any]:
        return {
            "floor_id": self.floor_id,
            "image": {"width": self.image_width, "height": self.image_height},
            "rooms": [room.to_payload() for room in self.rooms],
            "warnings": list(self.warnings),
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "RoomExtractionResult":
        image = payload.get("image", {})
        return cls(
            floor_id=str(payload.get("floor_id", "")),
            image_width=int(image.get("width", 0)),
            image_height=int(image.get("height", 0)),
            rooms=tuple(FloorRoom.from_payload(room) for room in payload.get("rooms", [])),
            warnings=tuple(str(item) for item in payload.get("warnings", [])),
        )


@dataclass(frozen=True)
class SuggestedPoint:
    point_id: str
    x: float
    y: float
    kind: str
    score: float

    def to_payload(self) -> dict[str, Any]:
        return {
            "id": self.point_id,
            "x": self.x,
            "y": self.y,
            "kind": self.kind,
            "score": self.score,
        }


@dataclass(frozen=True)
class PointSuggestionResult:
    floor_id: str
    image_width: int
    image_height: int
    points: tuple[SuggestedPoint, ...]
    warnings: tuple[str, ...] = ()

    def to_payload(self) -> dict[str, Any]:
        return {
            "floor_id": self.floor_id,
            "image": {"width": self.image_width, "height": self.image_height},
            "points": [point.to_payload() for point in self.points],
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class CorridorExtractionResult:
    source_id: str
    image_width: int
    image_height: int
    artifact_paths: dict[str, str] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "image": {"width": self.image_width, "height": self.image_height},
            "artifacts": dict(self.artifact_paths),
            "warnings": list(self.warnings),
            "metrics": dict(self.metrics),
        }


@dataclass(frozen=True)
class NodeImageAsset:
    floor_id: str
    node_id: str
    location: int
    direction: Direction
    filename: str
    path: Path


@dataclass(frozen=True)
class NodeCaptureState:
    floor_id: str
    node_id: str
    required_directions: tuple[Direction, ...] = CAPTURE_DIRECTIONS
    captured_directions: tuple[Direction, ...] = ()

    @property
    def missing_directions(self) -> tuple[Direction, ...]:
        captured = set(self.captured_directions)
        return tuple(direction for direction in self.required_directions if direction not in captured)

    @property
    def is_complete(self) -> bool:
        return not self.missing_directions


@dataclass(frozen=True)
class CaptureSession:
    floor_id: str
    node_id: str
    state: NodeCaptureState
    next_direction: Direction | None
    instructions: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class NodeDeletionResult:
    floor_id: str
    node_id: str
    graph_node_deleted: bool
    incident_edges_deleted: int
    images_deleted: int
    descriptions_deleted: int
    vectors_deleted: int | None = None
    renumbered_nodes: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "floor_id": self.floor_id,
            "node_id": self.node_id,
            "deleted": {
                "graph_node": self.graph_node_deleted,
                "incident_edges": self.incident_edges_deleted,
                "node_images": self.images_deleted,
                "descriptions": self.descriptions_deleted,
                "vectors": self.vectors_deleted,
            },
            "renumbered_nodes": self.renumbered_nodes,
            "status": "deleted",
        }


@dataclass(frozen=True)
class DescriptionBatchResult:
    floor_id: str
    model_tag: str
    described_images: int
    skipped_images: int


@dataclass(frozen=True)
class IndexBuildResult:
    floor_id: str
    index_name: str
    indexed_vectors: int
