import unittest

from app.domain.navigation import FloorGraph, FloorPoint, NavigationRequest, NavigationService, NavigationTarget
from app.domain.navigation.graph import NavigationGraphError
from app.domain.navigation.router import GraphRouter, NoRouteError


def sample_graph() -> FloorGraph:
    return FloorGraph.from_mapping(
        floor_id="floor_a",
        payload={
            "meters_per_pixel": 0.5,
            "nodes": {
                "node_1": {"id": "node_1", "x": 0, "y": 0},
                "node_2": {"id": "node_2", "x": 10, "y": 0},
                "node_3": {"id": "node_3", "x": 10, "y": 10},
                "node_4": {"id": "node_4", "x": 0, "y": 10},
            },
            "edges": [
                {"id": "edge_1_2", "a": "node_1", "b": "node_2", "len": 5, "dir": "E"},
                {"id": "edge_2_3", "a": "node_2", "b": "node_3", "len": 5, "dir": "S"},
                {"id": "edge_1_4", "a": "node_1", "b": "node_4", "len": 20, "dir": "S"},
                {"id": "edge_4_3", "a": "node_4", "b": "node_3", "len": 20, "dir": "E"},
            ],
        },
    )


class NavigationTests(unittest.TestCase):
    def test_graph_validation_rejects_missing_nodes(self):
        with self.assertRaises(NavigationGraphError):
            FloorGraph.from_mapping(
                floor_id="bad",
                payload={
                    "nodes": {"node_1": {"x": 0, "y": 0}},
                    "edges": [{"a": "node_1", "b": "node_missing", "len": 1, "dir": "E"}],
                },
            )

    def test_router_uses_shortest_graph_path_and_turn_hints(self):
        route = GraphRouter(step_length_m=1).route(
            sample_graph(),
            NavigationRequest(
                floor_id="floor_a",
                current_node_id="node_1",
                target=NavigationTarget.node("node_3"),
                current_facing_direction="north",
            ),
        )

        self.assertEqual(route.waypoints, ["node_1", "node_2", "node_3"])
        self.assertEqual(route.total_graph_distance_m, 10)
        self.assertEqual([segment.direction_code for segment in route.segments], ["E", "S"])
        self.assertEqual(route.segments[0].turn_hint, "turn right")
        self.assertEqual(route.segments[1].turn_hint, "turn right")

    def test_point_target_routes_to_nearest_node_then_final_approach(self):
        route = GraphRouter().route(
            sample_graph(),
            NavigationRequest(
                floor_id="floor_a",
                current_node_id="node_1",
                target=NavigationTarget.at_point(FloorPoint(12, 12), label="Room 12"),
            ),
        )

        self.assertEqual(route.waypoints, ["node_1", "node_2", "node_3"])
        self.assertIsNotNone(route.final_approach)
        self.assertEqual(route.final_approach.from_node_id, "node_3")
        self.assertEqual(route.final_approach.direction_hint, "south-east")
        self.assertEqual(route.final_approach.distance_m, 1.41)

    def test_navigation_service_builds_instruction_payload(self):
        plan = NavigationService().navigate(
            sample_graph(),
            NavigationRequest(
                floor_id="floor_a",
                current_node_id="node_1",
                target=NavigationTarget.node("node_2"),
                current_facing_direction="east",
            ),
        )

        payload = plan.to_dict()
        self.assertIn("Route from node_1 to node_2", payload["overview"])
        self.assertEqual(payload["route"]["waypoints"], ["node_1", "node_2"])
        self.assertEqual(payload["steps"][0]["instruction"], "continue east from node_1 to node_2 for about 7 steps.")

    def test_no_route_error_for_disconnected_target(self):
        graph = FloorGraph.from_mapping(
            floor_id="floor_a",
            payload={
                "nodes": {
                    "node_1": {"x": 0, "y": 0},
                    "node_2": {"x": 1, "y": 1},
                },
                "edges": [],
            },
        )

        with self.assertRaises(NoRouteError):
            GraphRouter().route(
                graph,
                NavigationRequest(
                    floor_id="floor_a",
                    current_node_id="node_1",
                    target=NavigationTarget.node("node_2"),
                ),
            )


if __name__ == "__main__":
    unittest.main()
