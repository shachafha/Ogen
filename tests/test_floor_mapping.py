from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.domain.floor.mapping import FloorMappingWorkflow
from app.domain.floor.models import Direction, EdgeCreate, FloorCreate, FloorRoom, NodeCreate, SuggestedPoint
from app.domain.floor.room_extraction import (
    GeminiPointSuggestionConfig,
    GeminiPointSuggester,
    LocalModelPointSuggester,
    LocalModelPointSuggestionConfig,
    NanoBananaPointSuggestionConfig,
    NanoBananaPointSuggester,
    OllamaPointSuggestionConfig,
    OllamaPointSuggester,
    OpenCvRoomExtractor,
    RoomExtractionDependencyError,
)
from app.domain.localization.indexing import NodeFeatureIndexer
from app.repositories.floor_repository import FloorRepository
from app.services.floor_mapping_service import FloorMappingService, MappingConfigurationError
from tests.helpers import (
    FakeDescriptionGenerator,
    FakeEmbedder,
    FakePointSuggestionVisionClient,
    FakePointSuggester,
    FakeRoomExtractor,
    FakeVectorIndex,
)


class FakeVectorCleanup:
    def __init__(self):
        self.deleted = []

    def delete_node_vectors(self, *, floor_id: str, node_id: str):
        self.deleted.append((floor_id, node_id))
        return 3


class FloorMappingTests(unittest.TestCase):
    def test_workflow_guides_capture_and_normalizes_image_names(self):
        workflow = FloorMappingWorkflow()

        session = workflow.build_capture_session(
            floor_id="floor_a",
            node_id="node_1",
            captured_directions={Direction.NORTH},
        )

        self.assertEqual(session.next_direction, Direction.EAST)
        self.assertIn("Point the camera east.", session.instructions)
        self.assertEqual(
            workflow.node_image_filename(
                location=5,
                direction=Direction.SOUTH,
                original_filename="IMG_001.JPEG",
            ),
            "node5_south.jpg",
        )
        self.assertEqual(workflow.reverse_direction_code("n"), "S")

    def test_repository_mapping_lifecycle_and_delete_cleanup(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(floor_id="floor_a", name="Floor A", floorplan_bytes=b"png", floorplan_filename="map.png")
            node_1 = repo.add_node("floor_a", NodeCreate(x=0, y=0))
            node_2 = repo.add_node("floor_a", NodeCreate(x=10, y=0))
            edges = repo.add_edge(
                "floor_a",
                EdgeCreate(a=node_1.node_id, b=node_2.node_id, direction_code="E", length_m=10),
            )

            self.assertEqual(node_1.node_id, "node_1")
            self.assertEqual(len(edges), 2)
            image = repo.save_node_image(
                floor_id="floor_a",
                node_id=node_1.node_id,
                direction=Direction.NORTH,
                filename="camera.jpeg",
                content=b"image",
            )
            self.assertEqual(image.filename, "node1_north.jpg")
            self.assertTrue(image.path.exists())

            result = repo.delete_node("floor_a", node_1.node_id)

            self.assertTrue(result.graph_node_deleted)
            self.assertEqual(result.incident_edges_deleted, 2)
            self.assertEqual(result.images_deleted, 1)
            self.assertFalse(image.path.exists())

    def test_update_floor_preserves_graph_and_replaces_metadata_and_floorplan(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(
                floor_id="floor_a",
                name="Original Name",
                building_name="Original Building",
                level_label="L1",
                floorplan_bytes=b"old-image",
                floorplan_filename="old.png",
                meters_per_pixel=0.25,
            )
            node_1 = repo.add_node("floor_a", NodeCreate(x=10, y=20))
            node_2 = repo.add_node("floor_a", NodeCreate(x=30, y=40))
            repo.add_edge(
                "floor_a",
                EdgeCreate(a=node_1.node_id, b=node_2.node_id, direction_code="E", length_m=5),
            )

            updated = repo.update_floor(
                "floor_a",
                name="Updated Name",
                building_name="Updated Building",
                level_label="L2",
                meters_per_pixel=0.5,
                floorplan_bytes=b"new-image",
                floorplan_filename="new.jpg",
            )
            graph = repo.load_graph_payload("floor_a")

            self.assertEqual(updated.name, "Updated Name")
            self.assertEqual(updated.building_name, "Updated Building")
            self.assertEqual(updated.level_label, "L2")
            self.assertEqual(updated.meters_per_pixel, 0.5)
            self.assertEqual(sorted(graph["nodes"]), ["node_1", "node_2"])
            self.assertEqual(len(graph["edges"]), 2)
            self.assertEqual(graph["meters_per_pixel"], 0.5)
            self.assertEqual(updated.floorplan_path.name, "floorplan.jpg")
            self.assertEqual(updated.floorplan_path.read_bytes(), b"new-image")

    def test_draft_graph_delete_compacts_node_numbers_edges_and_images(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(floor_id="floor_a", name="Floor A")
            node_1 = repo.add_node("floor_a", NodeCreate(x=0, y=0))
            node_2 = repo.add_node("floor_a", NodeCreate(x=10, y=0))
            node_3 = repo.add_node("floor_a", NodeCreate(x=20, y=0))
            repo.add_edge(
                "floor_a",
                EdgeCreate(
                    a=node_2.node_id,
                    b=node_3.node_id,
                    direction_code="E",
                    length_m=10,
                    bidirectional=False,
                ),
            )
            node_2_image = repo.save_node_image(
                floor_id="floor_a",
                node_id=node_2.node_id,
                direction=Direction.NORTH,
                filename="north.jpg",
                content=b"node-two-image",
            )
            node_3_image = repo.save_node_image(
                floor_id="floor_a",
                node_id=node_3.node_id,
                direction=Direction.NORTH,
                filename="north.jpg",
                content=b"node-three-image",
            )

            result = repo.delete_node("floor_a", node_1.node_id)
            graph = repo.load_graph_payload("floor_a")

            self.assertEqual(result.renumbered_nodes, {"node_2": "node_1", "node_3": "node_2"})
            self.assertEqual(sorted(graph["nodes"]), ["node_1", "node_2"])
            self.assertEqual(graph["nodes"]["node_1"]["location"], 1)
            self.assertEqual(graph["nodes"]["node_2"]["location"], 2)
            self.assertEqual(graph["edges"][0]["a"], "node_1")
            self.assertEqual(graph["edges"][0]["b"], "node_2")
            self.assertEqual(graph["edges"][0]["id"], "edge_node_1_node_2")
            self.assertTrue(node_2_image.path.exists())
            self.assertFalse(node_3_image.path.exists())
            node_1_image = repo.get_floor("floor_a").root / "node_images" / "node1_north.jpg"
            node_2_image = repo.get_floor("floor_a").root / "node_images" / "node2_north.jpg"
            self.assertEqual(node_1_image.read_bytes(), b"node-two-image")
            self.assertEqual(node_2_image.read_bytes(), b"node-three-image")

    def test_after_description_extraction_node_numbers_are_stable(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(floor_id="floor_a", name="Floor A")
            repo.add_node("floor_a", NodeCreate(x=0, y=0))
            node_2 = repo.add_node("floor_a", NodeCreate(x=10, y=0))
            repo.add_node("floor_a", NodeCreate(x=20, y=0))
            repo.upsert_node_description(
                floor_id="floor_a",
                model_tag="gpt_5_mini",
                record={
                    "filename": "node1_north.jpg",
                    "location": 1,
                    "direction": "north",
                    "description": {"visual_feature": []},
                },
            )

            result = repo.delete_node("floor_a", node_2.node_id)
            next_node = repo.add_node("floor_a", NodeCreate(x=30, y=0))
            graph = repo.load_graph_payload("floor_a")

            self.assertEqual(result.renumbered_nodes, {})
            self.assertEqual(sorted(graph["nodes"]), ["node_1", "node_3", "node_4"])
            self.assertEqual(next_node.node_id, "node_4")

    def test_service_generates_descriptions_and_indexes_complete_nodes_only(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(floor_id="floor_a", name="Floor A")
            complete = repo.add_node("floor_a", NodeCreate(x=0, y=0))
            incomplete = repo.add_node("floor_a", NodeCreate(x=10, y=0))

            for direction in Direction:
                repo.save_node_image(
                    floor_id="floor_a",
                    node_id=complete.node_id,
                    direction=direction,
                    filename=f"{direction.value}.jpg",
                    content=b"image",
                )
            repo.save_node_image(
                floor_id="floor_a",
                node_id=incomplete.node_id,
                direction=Direction.NORTH,
                filename="north.jpg",
                content=b"image",
            )

            vector_index = FakeVectorIndex()
            service = FloorMappingService(
                floor_repository=repo,
                description_generator=FakeDescriptionGenerator(),
                node_indexer=NodeFeatureIndexer(
                    embedder=FakeEmbedder(),
                    index=vector_index,
                    description_model_tag="gpt_5_mini",
                ),
            )

            described = service.generate_node_descriptions(floor_id="floor_a")
            indexed = service.index_floor(floor_id="floor_a")

            self.assertEqual(described.described_images, 4)
            self.assertEqual(described.skipped_images, 0)
            self.assertEqual(indexed.indexed_vectors, 4)
            self.assertEqual(len(vector_index.upserts), 4)
            self.assertTrue(
                all(
                    upsert[0]["metadata"]["node_id"] == complete.node_id
                    for upsert in vector_index.upserts
                )
            )

    def test_service_requires_description_and_index_dependencies(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(floor_id="floor_a", name="Floor A")
            service = FloorMappingService(floor_repository=repo)

            with self.assertRaises(MappingConfigurationError):
                service.generate_node_descriptions(floor_id="floor_a")
            with self.assertRaises(MappingConfigurationError):
                service.index_floor(floor_id="floor_a")
            with self.assertRaises(MappingConfigurationError):
                service.extract_rooms_from_floorplan(floor_id="floor_a")

    def test_service_delete_node_deletes_vectors_when_cleanup_is_configured(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(floor_id="floor_a", name="Floor A")
            node = repo.add_node("floor_a", NodeCreate(x=0, y=0))
            cleanup = FakeVectorCleanup()
            service = FloorMappingService(floor_repository=repo, vector_cleanup=cleanup)

            result = service.delete_node(floor_id="floor_a", node_id=node.node_id)

            self.assertEqual(result.vectors_deleted, 3)
            self.assertEqual(cleanup.deleted, [("floor_a", node.node_id)])

    def test_service_extracts_rooms_from_floorplan_and_saves_clickable_map(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(
                floor_id="floor_a",
                name="Floor A",
                floorplan_bytes=b"fake-image",
                floorplan_filename="floor.png",
            )
            extractor = FakeRoomExtractor()
            service = FloorMappingService(floor_repository=repo, room_extractor=extractor)

            result = service.extract_rooms_from_floorplan(floor_id="floor_a")
            loaded = service.load_rooms(floor_id="floor_a")

            self.assertEqual(result.rooms[0].label, "722")
            self.assertEqual(loaded.rooms[0].room_type, "office")
            self.assertEqual(extractor.calls[0]["image_path"].name, "floorplan.png")
            self.assertTrue((repo.get_floor("floor_a").root / "rooms.json").exists())

    def test_service_saves_reviewed_rooms(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(
                floor_id="floor_a",
                name="Floor A",
                floorplan_bytes=b"fake-image",
                floorplan_filename="floor.png",
            )
            service = FloorMappingService(floor_repository=repo)

            saved = service.save_rooms(
                floor_id="floor_a",
                image_width=1000,
                image_height=800,
                rooms=[
                    FloorRoom(
                        room_id="room_417",
                        label="417",
                        room_type="conference",
                        text="CONF RM 417",
                        polygon=((1, 2), (3, 2), (3, 4), (1, 4)),
                        confidence=0.9,
                    )
                ],
                warnings=["reviewed manually"],
            )

            loaded = service.load_rooms(floor_id="floor_a")
            self.assertEqual(saved.rooms[0].label, "417")
            self.assertEqual(loaded.rooms[0].room_type, "conference")
            self.assertEqual(list(loaded.warnings), ["reviewed manually"])

    def test_service_suggests_points_from_floorplan(self):
        with TemporaryDirectory() as tmp:
            repo = FloorRepository(root=tmp)
            repo.create_floor(
                floor_id="floor_a",
                name="Floor A",
                floorplan_bytes=b"fake-image",
                floorplan_filename="floor.png",
            )
            suggester = FakePointSuggester()
            service = FloorMappingService(
                floor_repository=repo,
                point_suggester=suggester,
            )

            result = service.suggest_points_from_floorplan(floor_id="floor_a")

            self.assertEqual(result.points[0].kind, "junction")
            self.assertEqual(result.points[0].x, 25.0)
            self.assertEqual(suggester.calls[0]["image_path"].name, "floorplan.png")

    def test_local_model_point_suggester_falls_back_when_weights_are_missing(self):
        suggester = LocalModelPointSuggester(
            config=LocalModelPointSuggestionConfig(model_path=Path("/tmp/does-not-exist.pt")),
            fallback_suggester=FakePointSuggester(),
        )

        result = suggester.suggest(
            floor_id="floor_a",
            image_path=Path("/tmp/floorplan.png"),
        )

        self.assertEqual(result.points[0].kind, "junction")
        self.assertIn("heuristic point suggestions", result.warnings[0])

    def test_gemini_point_suggester_parses_structured_points(self):
        with TemporaryDirectory() as tmp:
            image_path = Path(tmp) / "floorplan.png"
            image_path.write_bytes(b"fake-image")
            client = FakePointSuggestionVisionClient(
                {
                    "selections": [
                        {
                            "id": 1,
                            "kind": "junction",
                            "confidence": 0.91,
                            "reason": "major corridor intersection",
                            "move_direction": "none",
                            "move_amount": "none",
                        }
                    ],
                    "warnings": ["review central lobby manually"],
                }
            )
            suggester = GeminiPointSuggester(
                client=client,
                config=GeminiPointSuggestionConfig(),
                fallback_suggester=FakePointSuggester(),
            )

            from unittest.mock import patch

            with patch("app.domain.floor.room_extraction.OpenCvRoomExtractor._load_cv2") as load_cv2:
                class FakeCv2:
                    IMREAD_GRAYSCALE = 0
                    DIST_L2 = 0

                    @staticmethod
                    def imread(path, mode):
                        class FakeImage:
                            shape = (80, 100)

                        return FakeImage()

                    @staticmethod
                    def distanceTransform(mask, dist_type, mask_size):
                        return [[2.0]]

                load_cv2.return_value = (FakeCv2, object())
                with patch.object(
                    suggester,
                    "_build_candidate_points",
                    return_value=[
                        SuggestedPoint(
                            point_id="suggested_point_1",
                            x=25.0,
                            y=50.0,
                            kind="junction",
                            score=40.0,
                        )
                    ],
                ), patch.object(
                    suggester,
                    "_snap_percent_point_to_corridor",
                    return_value=(25.0, 50.0, 3.0),
                ):
                    result = suggester._result_from_payload(
                        floor_id="floor_a",
                        image_path=image_path,
                        payload=client.payload,
                        candidates=[
                            SuggestedPoint(
                                point_id="suggested_point_1",
                                x=25.0,
                                y=50.0,
                                kind="junction",
                                score=40.0,
                            )
                        ],
                        corridor_mask=[[255]],
                        distance_map=[[2.0]],
                        heuristic=object(),
                        width=100,
                        height=80,
                    )

            self.assertEqual(result.points[0].kind, "junction")
            self.assertEqual(result.points[0].score, 94.0)
            self.assertEqual(result.image_width, 100)
            self.assertIn("review central lobby manually", result.warnings[0])

    def test_nano_banana_point_suggester_extracts_generated_marker_dots(self):
        try:
            cv2, np = OpenCvRoomExtractor()._load_cv2()
        except RoomExtractionDependencyError as exc:
            self.skipTest(str(exc))

        with TemporaryDirectory() as tmp:
            image_path = Path(tmp) / "floorplan.png"
            original = np.full((100, 140, 3), 255, dtype=np.uint8)
            cv2.rectangle(original, (18, 18), (122, 82), (0, 0, 0), 2)
            cv2.rectangle(original, (44, 36), (96, 64), (0, 0, 0), 2)
            self.assertTrue(cv2.imwrite(str(image_path), original))

            marked = original.copy()
            cv2.circle(marked, (70, 50), 7, (255, 0, 255), -1)
            success, encoded = cv2.imencode(".png", marked)
            self.assertTrue(success)

            client = FakePointSuggestionVisionClient((encoded.tobytes(), "image/png"))
            suggester = NanoBananaPointSuggester(
                client=client,
                config=NanoBananaPointSuggestionConfig(
                    model="gemini-2.5-flash-image",
                    min_points=1,
                ),
                fallback_suggester=FakePointSuggester(),
            )

            result = suggester.suggest(floor_id="floor_a", image_path=image_path)

            self.assertEqual(client.calls[0]["type"], "mark")
            self.assertEqual(client.calls[0]["model"], "gemini-2.5-flash-image")
            self.assertEqual(len(result.points), 1)
            self.assertAlmostEqual(result.points[0].x, 50.0, delta=2.0)
            self.assertAlmostEqual(result.points[0].y, 50.0, delta=2.0)

    def test_ollama_point_suggester_uses_refine_pass(self):
        with TemporaryDirectory() as tmp:
            image_path = Path(tmp) / "floorplan.png"
            image_path.write_bytes(b"fake-image")
            client = FakePointSuggestionVisionClient(
                payloads=[
                    "B3 junction, D4 endpoint",
                    "F5 junction, H6 endpoint",
                    {
                        "cells": [
                            {"cell": "B3", "kind": "junction", "reason": "tile-backed junction"},
                            {"cell": "D4", "kind": "endpoint", "reason": "tile-backed endpoint"},
                            {"cell": "F5", "kind": "junction", "reason": "tile-backed junction"},
                            {"cell": "H6", "kind": "endpoint", "reason": "tile-backed endpoint"},
                        ],
                        "warnings": ["grid review"],
                    },
                ]
            )
            suggester = OllamaPointSuggester(
                client=client, 
                config=OllamaPointSuggestionConfig(refine_passes=0),
                fallback_suggester=FakePointSuggester(),
            )

            from unittest.mock import patch

            with patch("app.domain.floor.room_extraction.OpenCvRoomExtractor._load_cv2") as load_cv2:
                class FakeCv2:
                    IMREAD_GRAYSCALE = 0
                    IMREAD_COLOR = 1
                    DIST_L2 = 0
                    FONT_HERSHEY_SIMPLEX = 0
                    LINE_AA = 0

                    @staticmethod
                    def imread(path, mode):
                        class FakeImage:
                            shape = (80, 100, 3) if mode == FakeCv2.IMREAD_COLOR else (80, 100)

                            def copy(self):
                                return self

                        return FakeImage()

                    @staticmethod
                    def line(*args, **kwargs):
                        return None

                    @staticmethod
                    def rectangle(*args, **kwargs):
                        return None

                    @staticmethod
                    def putText(*args, **kwargs):
                        return None

                    @staticmethod
                    def imencode(ext, image):
                        class FakeEncoded:
                            def tobytes(self):
                                return b"fake-overlay"

                        return True, FakeEncoded()

                load_cv2.return_value = (FakeCv2, object())
                with patch.object(
                    suggester,
                    "_tile_payloads",
                    return_value=[
                        {"range_label": "A1-F4", "image_bytes": b"tile-1"},
                        {"range_label": "G5-L8", "image_bytes": b"tile-2"},
                    ],
                ):
                    result = suggester.suggest(
                        floor_id="floor_a",
                        image_path=image_path,
                    )

            self.assertEqual(result.points[0].kind, "junction")
            self.assertGreaterEqual(len(result.points), 2)
            self.assertGreaterEqual(len(client.calls), 3)
            self.assertIn("grid review", " ".join(result.warnings))

    def test_room_extractor_filters_small_outlier_rooms_by_area(self):
        extractor = OpenCvRoomExtractor()
        rooms_with_area = [
            (
                FloorRoom(
                    room_id=f"room_{index}",
                    label=f"Room {index}",
                    room_type="room",
                    polygon=((0, 0), (1, 0), (1, 1)),
                ),
                area,
            )
            for index, area in enumerate([5, 8, 70, 72, 75, 78, 80, 83, 85, 88], start=1)
        ]

        filtered = extractor._filter_by_area_iqr(rooms_with_area)

        self.assertEqual(len(filtered), 8)
        self.assertTrue(all(room.label not in {"Room 1", "Room 2"} for room in filtered))

    def test_room_extractor_filters_large_outlier_rooms_by_area(self):
        extractor = OpenCvRoomExtractor()
        rooms_with_area = [
            (
                FloorRoom(
                    room_id=f"room_{index}",
                    label=f"Room {index}",
                    room_type="room",
                    polygon=((0, 0), (1, 0), (1, 1)),
                ),
                area,
            )
            for index, area in enumerate([70, 72, 75, 78, 80, 83, 85, 88, 800], start=1)
        ]

        filtered = extractor._filter_by_area_iqr(rooms_with_area)

        self.assertEqual(len(filtered), 8)
        self.assertTrue(all(room.label != "Room 9" for room in filtered))

    def test_room_extractor_skips_open_area_types_when_enclosed_rooms_exist(self):
        extractor = OpenCvRoomExtractor()
        rooms = [
            FloorRoom(
                room_id="room_1",
                label="420",
                room_type="open_area",
                polygon=((0, 0), (1, 0), (1, 1)),
            ),
            FloorRoom(
                room_id="room_2",
                label="417",
                room_type="conference",
                polygon=((0, 0), (1, 0), (1, 1)),
            ),
        ]

        filtered = extractor._filter_room_kinds(rooms)

        self.assertEqual([room.label for room in filtered], ["417"])


if __name__ == "__main__":
    unittest.main()
