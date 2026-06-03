from heapq import heappop, heappush

from app.domain.navigation.graph import FloorGraph, NavigationGraphError
from app.domain.navigation.models import (
    FinalApproach,
    FloorPoint,
    NavigationRequest,
    NavigationTarget,
    Route,
    RouteSegment,
    TargetKind,
)


CARDINAL_TO_WORD = {"N": "north", "E": "east", "S": "south", "W": "west"}
WORD_TO_CARDINAL = {value: key for key, value in CARDINAL_TO_WORD.items()}
ROTATION_ORDER = ["N", "E", "S", "W"]


class NoRouteError(NavigationGraphError):
    pass


class GraphRouter:
    def __init__(self, *, step_length_m: float = 0.75):
        if step_length_m <= 0:
            raise ValueError("step_length_m must be positive.")
        self.step_length_m = step_length_m

    def route(self, graph: FloorGraph, request: NavigationRequest) -> Route:
        graph.require_node(request.current_node_id)
        target_node_id = self._resolve_target_node(graph, request.target)
        path_nodes, total_distance = self._shortest_path(
            graph=graph,
            start_node_id=request.current_node_id,
            target_node_id=target_node_id,
        )
        segments = self._build_segments(
            graph=graph,
            path_nodes=path_nodes,
            current_facing_direction=request.current_facing_direction,
        )
        final_approach = self._build_final_approach(
            graph=graph,
            target=request.target,
            final_node_id=target_node_id,
        )

        return Route(
            floor_id=request.floor_id,
            start_node_id=request.current_node_id,
            target=request.target,
            waypoints=path_nodes,
            segments=segments,
            total_graph_distance_m=round(total_distance, 2),
            final_approach=final_approach,
        )

    def _resolve_target_node(self, graph: FloorGraph, target: NavigationTarget) -> str:
        if target.kind == TargetKind.NODE:
            if not target.node_id:
                raise NavigationGraphError("Node target requires node_id.")
            graph.require_node(target.node_id)
            return target.node_id

        if target.point is None:
            raise NavigationGraphError("Point target requires a floor point.")
        return graph.nearest_node(target.point).node_id

    def _shortest_path(
        self,
        *,
        graph: FloorGraph,
        start_node_id: str,
        target_node_id: str,
    ) -> tuple[list[str], float]:
        distances = {node_id: float("inf") for node_id in graph.nodes}
        previous: dict[str, str] = {}
        distances[start_node_id] = 0.0
        queue = [(0.0, start_node_id)]

        while queue:
            current_dist, current_node = heappop(queue)
            if current_dist > distances[current_node]:
                continue
            if current_node == target_node_id:
                break

            for edge in graph.neighbors(current_node):
                next_dist = current_dist + edge.length_m
                if next_dist < distances[edge.b]:
                    distances[edge.b] = next_dist
                    previous[edge.b] = current_node
                    heappush(queue, (next_dist, edge.b))

        if distances[target_node_id] == float("inf"):
            raise NoRouteError(
                f"No route found from {start_node_id} to {target_node_id}."
            )

        return self._reconstruct_path(previous, start_node_id, target_node_id), distances[
            target_node_id
        ]

    def _reconstruct_path(
        self,
        previous: dict[str, str],
        start_node_id: str,
        target_node_id: str,
    ) -> list[str]:
        path = [target_node_id]
        cursor = target_node_id
        while cursor != start_node_id:
            cursor = previous[cursor]
            path.append(cursor)
        path.reverse()
        return path

    def _build_segments(
        self,
        *,
        graph: FloorGraph,
        path_nodes: list[str],
        current_facing_direction: str | None,
    ) -> list[RouteSegment]:
        if len(path_nodes) < 2:
            return []

        segments = []
        previous_direction = self._normalize_direction(current_facing_direction)

        for start, end in zip(path_nodes, path_nodes[1:]):
            edge = graph.get_connection(start, end)
            if edge is None:
                raise NavigationGraphError(f"Path contains a broken edge: {start} -> {end}")

            direction_code = edge.direction_code
            segment = RouteSegment(
                from_node_id=start,
                to_node_id=end,
                edge_id=edge.edge_id,
                direction=CARDINAL_TO_WORD.get(direction_code, direction_code.lower()),
                direction_code=direction_code,
                distance_m=round(edge.length_m, 2),
                approx_steps=max(1, int(round(edge.length_m / self.step_length_m))),
                turn_hint=self._turn_hint(previous_direction, direction_code),
            )
            segments.append(segment)
            previous_direction = direction_code

        return segments

    def _build_final_approach(
        self,
        *,
        graph: FloorGraph,
        target: NavigationTarget,
        final_node_id: str,
    ) -> FinalApproach | None:
        if target.kind != TargetKind.POINT or target.point is None:
            return None

        final_node = graph.require_node(final_node_id)
        raw_map_distance_units = final_node.point.distance_to(target.point)
        if raw_map_distance_units == 0:
            return None

        map_distance_units = round(raw_map_distance_units, 2)
        distance_m = None
        if graph.meters_per_pixel is not None:
            distance_m = round(raw_map_distance_units * graph.meters_per_pixel, 2)
        direction_hint = self._point_direction_hint(final_node.point, target.point)
        distance_phrase = (
            f" for about {distance_m:.2f} meters"
            if distance_m is not None
            else ""
        )
        instruction = (
            f"From {final_node_id}, leave the graph route and continue "
            f"{direction_hint}{distance_phrase} toward {target.label}."
        )

        return FinalApproach(
            from_node_id=final_node_id,
            target_point=target.point,
            direction_hint=direction_hint,
            map_distance_units=map_distance_units,
            distance_m=distance_m,
            instruction=instruction,
        )

    def _turn_hint(self, previous_direction: str | None, next_direction: str) -> str:
        if not previous_direction or previous_direction == next_direction:
            return "continue straight"

        prev_idx = ROTATION_ORDER.index(previous_direction)
        next_idx = ROTATION_ORDER.index(next_direction)
        delta = (next_idx - prev_idx) % 4
        if delta == 1:
            return "turn right"
        if delta == 3:
            return "turn left"
        if delta == 2:
            return "turn around"
        return "continue straight"

    def _normalize_direction(self, direction: str | None) -> str | None:
        if not direction:
            return None
        normalized = direction.strip()
        if not normalized:
            return None
        if len(normalized) == 1:
            candidate = normalized.upper()
            return candidate if candidate in ROTATION_ORDER else None
        return WORD_TO_CARDINAL.get(normalized.lower())

    def _point_direction_hint(self, start: FloorPoint, target: FloorPoint) -> str:
        dx = target.x - start.x
        dy = target.y - start.y

        horizontal = ""
        vertical = ""
        if abs(dx) > 0:
            horizontal = "east" if dx > 0 else "west"
        if abs(dy) > 0:
            vertical = "south" if dy > 0 else "north"

        if horizontal and vertical:
            return f"{vertical}-{horizontal}"
        return horizontal or vertical or "ahead"
