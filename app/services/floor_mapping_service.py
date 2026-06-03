import re
from dataclasses import replace
from pathlib import Path
from typing import Protocol

from app.domain.floor.mapping import FloorMappingWorkflow
from app.domain.floor.models import (
    CaptureSession,
    DescriptionBatchResult,
    Direction,
    EdgeCreate,
    FloorCreate,
    FloorEdge,
    FloorNode,
    IndexBuildResult,
    NodeCreate,
    NodeDeletionResult,
    NodeImageAsset,
    FloorRoom,
    RoomExtractionResult,
)
from app.domain.floor.room_extraction import RoomExtractor
from app.domain.floor.room_extraction import PointSuggester
from app.domain.localization.description_generation import ImageDescriptionGenerator
from app.domain.localization.indexing import NodeFeatureIndexer
from app.domain.localization.models import NodeDescription
from app.repositories.floor_repository import FloorRecord, FloorRepository, RepositoryError


class MappingConfigurationError(RuntimeError):
    pass


class VectorCleanup(Protocol):
    def delete_node_vectors(self, *, floor_id: str, node_id: str) -> int | None:
        ...


class FloorMappingService:
    """Coordinates guided floor creation, node capture, descriptions, and indexing."""

    def __init__(
        self,
        *,
        floor_repository: FloorRepository,
        workflow: FloorMappingWorkflow | None = None,
        description_generator: ImageDescriptionGenerator | None = None,
        node_indexer: NodeFeatureIndexer | None = None,
        vector_cleanup: VectorCleanup | None = None,
        room_extractor: RoomExtractor | None = None,
        point_suggester: PointSuggester | None = None,
        description_model: str = "gpt-5-mini",
        description_model_tag: str = "gpt_5_mini",
    ):
        self.floor_repository = floor_repository
        self.workflow = workflow or FloorMappingWorkflow()
        self.description_generator = description_generator
        self.node_indexer = node_indexer
        self.vector_cleanup = vector_cleanup
        self.room_extractor = room_extractor
        self.point_suggester = point_suggester
        self.description_model = description_model
        self.description_model_tag = description_model_tag

    def create_floor_map(
        self,
        *,
        floor: FloorCreate,
        floorplan_bytes: bytes | None = None,
        floorplan_filename: str | None = None,
    ) -> FloorRecord:
        return self.floor_repository.create_floor(
            floor_id=floor.floor_id,
            name=floor.name,
            building_name=floor.building_name,
            level_label=floor.level_label,
            graph=None,
            floorplan_bytes=floorplan_bytes,
            floorplan_filename=floorplan_filename,
            meters_per_pixel=floor.meters_per_pixel,
        )

    def add_node(self, *, floor_id: str, node: NodeCreate) -> FloorNode:
        return self.floor_repository.add_node(floor_id, node)

    def update_node_position(self, *, floor_id: str, node_id: str, x: float, y: float) -> FloorNode:
        return self.floor_repository.update_node_position(floor_id, node_id, x=x, y=y)

    def delete_node(self, *, floor_id: str, node_id: str) -> NodeDeletionResult:
        result = self.floor_repository.delete_node(floor_id, node_id)
        vectors_deleted = None
        if self.vector_cleanup is not None:
            vectors_deleted = self.vector_cleanup.delete_node_vectors(
                floor_id=floor_id,
                node_id=node_id,
            )
        return replace(result, vectors_deleted=vectors_deleted)

    def add_edge(self, *, floor_id: str, edge: EdgeCreate) -> list[FloorEdge]:
        return self.floor_repository.add_edge(floor_id, edge)

    def delete_edge(self, *, floor_id: str, edge_id: str) -> int:
        return self.floor_repository.delete_edge(floor_id, edge_id)

    def start_capture_session(self, *, floor_id: str, node_id: str) -> CaptureSession:
        capture_state = self.floor_repository.get_node_capture_state(floor_id, node_id)
        return self.workflow.build_capture_session(
            floor_id=floor_id,
            node_id=node_id,
            captured_directions=set(capture_state.captured_directions),
        )

    def save_node_image(
        self,
        *,
        floor_id: str,
        node_id: str,
        direction: Direction,
        filename: str,
        content: bytes,
    ) -> NodeImageAsset:
        return self.floor_repository.save_node_image(
            floor_id=floor_id,
            node_id=node_id,
            direction=direction,
            filename=filename,
            content=content,
        )

    def generate_node_descriptions(
        self,
        *,
        floor_id: str,
        node_id: str | None = None,
        force: bool = False,
    ) -> DescriptionBatchResult:
        if self.description_generator is None:
            raise MappingConfigurationError(
                "description_generator is required to generate descriptions."
            )

        image_paths = self._description_image_paths(floor_id=floor_id, node_id=node_id)
        existing = self._existing_description_filenames(floor_id)
        described = 0
        skipped = 0

        for image_path in image_paths:
            if not force and image_path.name in existing:
                skipped += 1
                continue

            description = self.description_generator.describe_file(image_path)
            record = self._node_description_record(image_path, description)
            self.floor_repository.upsert_node_description(
                floor_id=floor_id,
                model_tag=self.description_model_tag,
                record=record,
            )
            described += 1

        return DescriptionBatchResult(
            floor_id=floor_id,
            model_tag=self.description_model_tag,
            described_images=described,
            skipped_images=skipped,
        )

    def index_floor(self, *, floor_id: str) -> IndexBuildResult:
        if self.node_indexer is None:
            raise MappingConfigurationError("node_indexer is required to index floor descriptions.")

        node_records = self.floor_repository.load_node_descriptions(
            floor_id,
            model_tag=self.description_model_tag,
        )
        nodes = [NodeDescription.from_record(record) for record in node_records]
        complete_nodes = self._complete_nodes_only(floor_id, nodes)
        indexed = self.node_indexer.index_nodes(floor_id=floor_id, nodes=complete_nodes)
        floor = self.floor_repository.get_floor(floor_id)
        return IndexBuildResult(
            floor_id=floor_id,
            index_name=floor.index_name,
            indexed_vectors=len(indexed),
        )

    def extract_rooms_from_floorplan(self, *, floor_id: str) -> RoomExtractionResult:
        if self.room_extractor is None:
            raise MappingConfigurationError(
                "room_extractor is required to extract clickable room polygons."
            )

        image_path = self.floor_repository.load_floorplan_image_path(floor_id)
        result = self.room_extractor.extract(floor_id=floor_id, image_path=image_path)
        self.floor_repository.save_room_extraction(result)
        return result

    def load_rooms(self, *, floor_id: str) -> RoomExtractionResult:
        return self.floor_repository.load_room_extraction(floor_id)

    def save_rooms(
        self,
        *,
        floor_id: str,
        image_width: int,
        image_height: int,
        rooms: list[FloorRoom],
        warnings: list[str] | None = None,
    ) -> RoomExtractionResult:
        result = RoomExtractionResult(
            floor_id=floor_id,
            image_width=image_width,
            image_height=image_height,
            rooms=tuple(rooms),
            warnings=tuple(warnings or ()),
        )
        self.floor_repository.save_room_extraction(result)
        return result

    def suggest_points_from_floorplan(self, *, floor_id: str):
        if self.point_suggester is None:
            raise MappingConfigurationError(
                "point_suggester is required to suggest guide points."
            )

        image_path = self.floor_repository.load_floorplan_image_path(floor_id)
        return self.point_suggester.suggest(floor_id=floor_id, image_path=image_path)

    def _description_image_paths(self, *, floor_id: str, node_id: str | None) -> list[Path]:
        if node_id is not None:
            capture_state = self.floor_repository.get_node_capture_state(floor_id, node_id)
            if not capture_state.is_complete:
                missing = ", ".join(direction.value for direction in capture_state.missing_directions)
                raise RepositoryError(f"Node {node_id} is missing required images: {missing}")
            return self.floor_repository.list_node_image_paths(floor_id, node_id)

        graph = self.floor_repository.load_graph_payload(floor_id)
        image_paths = []
        for current_node_id in sorted(graph.get("nodes", {})):
            capture_state = self.floor_repository.get_node_capture_state(floor_id, current_node_id)
            if capture_state.is_complete:
                image_paths.extend(
                    self.floor_repository.list_node_image_paths(floor_id, current_node_id)
                )
        return sorted(image_paths)

    def _existing_description_filenames(self, floor_id: str) -> set[str]:
        try:
            records = self.floor_repository.load_node_descriptions(
                floor_id,
                model_tag=self.description_model_tag,
            )
        except RepositoryError:
            return set()
        return {str(record.get("filename", "")) for record in records}

    def _node_description_record(self, image_path: Path, description: dict) -> dict:
        match = re.fullmatch(
            r"node(\d+)_(north|south|east|west)\.[^.]+",
            image_path.name,
            re.IGNORECASE,
        )
        if not match:
            raise RepositoryError(f"Unsupported node image filename: {image_path.name}")

        return {
            "filename": image_path.name,
            "location": int(match.group(1)),
            "direction": match.group(2).lower(),
            "model": self.description_model,
            "model_tag": self.description_model_tag,
            "description": description,
        }

    def _complete_nodes_only(
        self,
        floor_id: str,
        nodes: list[NodeDescription],
    ) -> list[NodeDescription]:
        by_location: dict[str, set[str]] = {}
        for node in nodes:
            by_location.setdefault(str(node.location), set()).add(node.direction)

        complete_locations = {
            location
            for location, directions in by_location.items()
            if directions >= {direction.value for direction in Direction}
        }
        return [node for node in nodes if str(node.location) in complete_locations]
