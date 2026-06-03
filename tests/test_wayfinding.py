from tempfile import TemporaryDirectory
import unittest

from app.domain.navigation import FloorPoint, NavigationTarget
from app.repositories.floor_repository import FloorRepository
from app.services.wayfinding_service import WayfindingRequest, WayfindingService


class FakeLocalizationService:
    def __init__(self, prediction):
        self.prediction = prediction
        self.calls = []

    def localize_from_image(self, *, floor_id, filename, content, include_distance=False):
        self.calls.append(
            {
                "floor_id": floor_id,
                "filename": filename,
                "content": content,
                "include_distance": include_distance,
            }
        )
        return {
            "floor_id": floor_id,
            "query_filename": filename,
            "prediction": self.prediction,
            "top_candidates": [],
        }


class WayfindingTests(unittest.TestCase):
    def test_image_to_localization_to_node_to_navigation_to_instructions(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(
                floor_id="floor_a",
                name="Floor A",
                graph={
                    "nodes": {
                        "node_1": {"id": "node_1", "location": 1, "x": 0, "y": 0},
                        "node_2": {"id": "node_2", "location": 2, "x": 10, "y": 0},
                    },
                    "edges": [
                        {"id": "edge_node_1_node_2", "a": "node_1", "b": "node_2", "len": 10, "dir": "E"}
                    ],
                },
            )
            localizer = FakeLocalizationService(
                {"node_id": "node_1", "location": "1", "facing_direction": "north"}
            )

            result = WayfindingService(
                floor_repository=repo,
                localization_service=localizer,
            ).navigate_from_image(
                WayfindingRequest(
                    floor_id="floor_a",
                    image_filename="query.jpg",
                    image_content=b"image",
                    target=NavigationTarget.node("node_2"),
                    include_distance=True,
                )
            )

            payload = result.to_dict()
            self.assertEqual(localizer.calls[0]["include_distance"], True)
            self.assertEqual(payload["localization"]["prediction"]["node_id"], "node_1")
            self.assertEqual(payload["route"]["waypoints"], ["node_1", "node_2"])
            self.assertEqual(payload["steps"][0]["to_node_id"], "node_2")
            self.assertEqual(payload["flow"], "image -> localization -> node -> navigation -> instructions")

    def test_wayfinding_falls_back_from_location_to_node_id(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(
                floor_id="floor_a",
                name="Floor A",
                graph={
                    "nodes": {
                        "node_1": {"location": 1, "x": 0, "y": 0},
                    },
                    "edges": [],
                },
            )
            localizer = FakeLocalizationService(
                {"location": "1", "facing_direction": "east"}
            )

            result = WayfindingService(
                floor_repository=repo,
                localization_service=localizer,
            ).navigate_from_image(
                WayfindingRequest(
                    floor_id="floor_a",
                    image_filename="query.jpg",
                    image_content=b"image",
                    target=NavigationTarget.at_point(FloorPoint(0, 0), label="same point"),
                )
            )

            self.assertEqual(result.navigation.route.start_node_id, "node_1")
            self.assertEqual(result.navigation.overview, "You are already at same point.")

    def test_wayfinding_rejects_localization_without_node_or_location(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(
                floor_id="floor_a",
                name="Floor A",
                graph={"nodes": {"node_1": {"x": 0, "y": 0}}, "edges": []},
            )
            localizer = FakeLocalizationService({"facing_direction": "north"})

            with self.assertRaises(ValueError):
                WayfindingService(
                    floor_repository=repo,
                    localization_service=localizer,
                ).navigate_from_image(
                    WayfindingRequest(
                        floor_id="floor_a",
                        image_filename="query.jpg",
                        image_content=b"image",
                        target=NavigationTarget.node("node_1"),
                    )
                )


if __name__ == "__main__":
    unittest.main()
