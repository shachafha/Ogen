import json
from collections import defaultdict
from pathlib import Path

from app.domain.navigation.models import Edge, FloorPoint, Node


class NavigationGraphError(ValueError):
    pass


class FloorGraph:
    def __init__(
        self,
        *,
        floor_id: str,
        nodes: dict[str, Node],
        edges: list[Edge],
        frame: dict[str, str] | None = None,
        meters_per_pixel: float | None = None,
    ):
        self.floor_id = floor_id
        self.nodes = nodes
        self.edges = edges
        self.meters_per_pixel = meters_per_pixel
        self.frame = frame or {
            "north": "up",
            "south": "down",
            "east": "right",
            "west": "left",
        }
        self._outgoing = self._build_outgoing_index(edges)

    @classmethod
    def from_mapping(
        cls,
        floor_id: str,
        payload: dict,
        *,
        allow_empty: bool = False,
    ) -> "FloorGraph":
        nodes = {
            node_id: Node.from_mapping(node_id, item)
            for node_id, item in payload.get("nodes", {}).items()
        }
        edges = [Edge.from_mapping(item) for item in payload.get("edges", [])]
        graph = cls(
            floor_id=floor_id,
            nodes=nodes,
            edges=edges,
            frame=payload.get("frame"),
            meters_per_pixel=payload.get("meters_per_pixel"),
        )
        graph.validate(allow_empty=allow_empty)
        return graph

    @classmethod
    def from_json_file(cls, floor_id: str, path: str | Path) -> "FloorGraph":
        with Path(path).open("r", encoding="utf-8") as handle:
            return cls.from_mapping(floor_id=floor_id, payload=json.load(handle))

    def validate(self, *, allow_empty: bool = False) -> None:
        if not self.nodes and not allow_empty:
            raise NavigationGraphError("Floor graph has no nodes.")

        missing = []
        for edge in self.edges:
            if edge.a not in self.nodes:
                missing.append(edge.a)
            if edge.b not in self.nodes:
                missing.append(edge.b)
            if edge.length_m < 0:
                raise NavigationGraphError(f"Edge {edge.edge_id} has negative length.")
            if edge.direction_code not in {"N", "S", "E", "W"}:
                raise NavigationGraphError(
                    f"Edge {edge.edge_id} has invalid direction: {edge.direction_code}"
                )

        if missing:
            unique = ", ".join(sorted(set(missing)))
            raise NavigationGraphError(f"Edges reference missing nodes: {unique}")

    def neighbors(self, node_id: str) -> list[Edge]:
        self.require_node(node_id)
        return list(self._outgoing.get(node_id, ()))

    def get_connection(self, a: str, b: str) -> Edge | None:
        self.require_node(a)
        self.require_node(b)
        for edge in self._outgoing.get(a, ()):
            if edge.b == b:
                return edge
        return None

    def require_node(self, node_id: str) -> Node:
        try:
            return self.nodes[node_id]
        except KeyError as exc:
            raise NavigationGraphError(f"Unknown node: {node_id}") from exc

    def nearest_node(self, point: FloorPoint) -> Node:
        return min(self.nodes.values(), key=lambda node: node.point.distance_to(point))

    @staticmethod
    def _build_outgoing_index(edges: list[Edge]) -> dict[str, list[Edge]]:
        outgoing: dict[str, list[Edge]] = defaultdict(list)
        for edge in edges:
            outgoing[edge.a].append(edge)
        return dict(outgoing)
