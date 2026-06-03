from dataclasses import dataclass, field
from enum import Enum
from math import hypot


class TargetKind(str, Enum):
    NODE = "node"
    POINT = "point"


@dataclass(frozen=True)
class FloorPoint:
    x: float
    y: float

    def distance_to(self, other: "FloorPoint") -> float:
        return hypot(self.x - other.x, self.y - other.y)


@dataclass(frozen=True)
class Node:
    node_id: str
    point: FloorPoint
    type: str = "location"
    corridors: tuple[str, ...] = ()

    @classmethod
    def from_mapping(cls, node_id: str, payload: dict) -> "Node":
        return cls(
            node_id=str(payload.get("id", node_id)),
            type=str(payload.get("type", "location")),
            corridors=tuple(str(item) for item in payload.get("corridors", ())),
            point=FloorPoint(x=float(payload["x"]), y=float(payload["y"])),
        )


@dataclass(frozen=True)
class Edge:
    edge_id: str
    a: str
    b: str
    length_m: float
    direction_code: str
    corridor: str = ""

    @classmethod
    def from_mapping(cls, payload: dict) -> "Edge":
        a = str(payload["a"])
        b = str(payload["b"])
        direction = str(payload.get("dir", payload.get("direction_code", ""))).upper()
        return cls(
            edge_id=str(payload.get("id", f"edge_{a}_{b}")),
            a=a,
            b=b,
            corridor=str(payload.get("corridor", "")),
            length_m=float(payload.get("len", payload.get("length_m", 1.0))),
            direction_code=direction,
        )


@dataclass(frozen=True)
class NavigationTarget:
    kind: TargetKind
    node_id: str | None = None
    point: FloorPoint | None = None
    label: str = "destination"

    @classmethod
    def node(cls, node_id: str, label: str = "destination") -> "NavigationTarget":
        return cls(kind=TargetKind.NODE, node_id=node_id, label=label)

    @classmethod
    def at_point(cls, point: FloorPoint, label: str = "destination") -> "NavigationTarget":
        return cls(kind=TargetKind.POINT, point=point, label=label)


@dataclass(frozen=True)
class NavigationRequest:
    floor_id: str
    current_node_id: str
    target: NavigationTarget
    current_facing_direction: str | None = None


@dataclass(frozen=True)
class RouteSegment:
    from_node_id: str
    to_node_id: str
    edge_id: str
    direction: str
    direction_code: str
    distance_m: float
    approx_steps: int
    turn_hint: str


@dataclass(frozen=True)
class FinalApproach:
    from_node_id: str
    target_point: FloorPoint
    direction_hint: str
    map_distance_units: float
    distance_m: float | None
    instruction: str


@dataclass(frozen=True)
class Route:
    floor_id: str
    start_node_id: str
    target: NavigationTarget
    waypoints: list[str]
    segments: list[RouteSegment]
    total_graph_distance_m: float
    final_approach: FinalApproach | None = None


@dataclass(frozen=True)
class InstructionStep:
    sequence: int
    instruction: str
    from_node_id: str | None = None
    to_node_id: str | None = None
    direction: str | None = None
    distance_m: float | None = None
    approx_steps: int | None = None
    turn_hint: str | None = None


@dataclass(frozen=True)
class NavigationPlan:
    floor_id: str
    route: Route
    overview: str
    steps: list[InstructionStep] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "floor_id": self.floor_id,
            "overview": self.overview,
            "route": {
                "start_node_id": self.route.start_node_id,
                "target": {
                    "kind": self.route.target.kind.value,
                    "node_id": self.route.target.node_id,
                    "point": None
                    if self.route.target.point is None
                    else {
                        "x": self.route.target.point.x,
                        "y": self.route.target.point.y,
                    },
                    "label": self.route.target.label,
                },
                "waypoints": self.route.waypoints,
                "total_graph_distance_m": self.route.total_graph_distance_m,
                "segments": [
                    {
                        "from_node_id": segment.from_node_id,
                        "to_node_id": segment.to_node_id,
                        "edge_id": segment.edge_id,
                        "direction": segment.direction,
                        "direction_code": segment.direction_code,
                        "distance_m": segment.distance_m,
                        "approx_steps": segment.approx_steps,
                        "turn_hint": segment.turn_hint,
                    }
                    for segment in self.route.segments
                ],
                "final_approach": None
                if self.route.final_approach is None
                else {
                    "from_node_id": self.route.final_approach.from_node_id,
                    "target_point": {
                        "x": self.route.final_approach.target_point.x,
                        "y": self.route.final_approach.target_point.y,
                    },
                    "direction_hint": self.route.final_approach.direction_hint,
                    "map_distance_units": self.route.final_approach.map_distance_units,
                    "distance_m": self.route.final_approach.distance_m,
                    "instruction": self.route.final_approach.instruction,
                },
            },
            "steps": [
                {
                    "sequence": step.sequence,
                    "instruction": step.instruction,
                    "from_node_id": step.from_node_id,
                    "to_node_id": step.to_node_id,
                    "direction": step.direction,
                    "distance_m": step.distance_m,
                    "approx_steps": step.approx_steps,
                    "turn_hint": step.turn_hint,
                }
                for step in self.steps
            ],
        }
