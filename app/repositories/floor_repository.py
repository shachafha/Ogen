import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.domain.floor.mapping import FloorMappingWorkflow
from app.domain.floor.models import (
    Direction,
    EdgeCreate,
    FloorEdge,
    FloorNode,
    NodeCaptureState,
    NodeCreate,
    NodeDeletionResult,
    NodeImageAsset,
    RoomExtractionResult,
)
from app.domain.navigation.graph import FloorGraph


class RepositoryError(ValueError):
    pass


@dataclass(frozen=True)
class FloorRecord:
    floor_id: str
    name: str
    building_name: str | None
    level_label: str | None
    index_name: str
    meters_per_pixel: float | None
    root: Path
    floorplan_path: Path | None = None


class FloorRepository:
    def __init__(
        self,
        root: Path | str = "data/floors",
        *,
        shared_index_name: str = "ogen-localization",
    ):
        self.root = Path(root)
        self.shared_index_name = shared_index_name
        self.workflow = FloorMappingWorkflow()
        self.root.mkdir(parents=True, exist_ok=True)

    def create_floor(
        self,
        *,
        floor_id: str,
        name: str,
        building_name: str | None = None,
        level_label: str | None = None,
        graph: dict[str, Any] | None = None,
        floorplan_bytes: bytes | None = None,
        floorplan_filename: str | None = None,
        meters_per_pixel: float | None = None,
        index_name: str | None = None,
    ) -> FloorRecord:
        floor_id = self._safe_floor_id(floor_id)
        floor_root = self.root / floor_id
        floor_root.mkdir(parents=True, exist_ok=True)
        (floor_root / "descriptions").mkdir(exist_ok=True)
        (floor_root / "query_images").mkdir(exist_ok=True)
        (floor_root / "node_images").mkdir(exist_ok=True)

        graph_payload = dict(
            graph
            or {
                "frame": {
                    "north": "up",
                    "south": "down",
                    "east": "right",
                    "west": "left",
                },
                "nodes": {},
                "edges": [],
            }
        )
        if meters_per_pixel is not None:
            graph_payload["meters_per_pixel"] = meters_per_pixel
        FloorGraph.from_mapping(floor_id=floor_id, payload=graph_payload, allow_empty=True)

        self._write_json(floor_root / "graph.json", graph_payload)
        floorplan_path = None
        if floorplan_bytes:
            suffix = Path(floorplan_filename or "floorplan.png").suffix or ".png"
            floorplan_path = f"floorplan{suffix}"
            (floor_root / floorplan_path).write_bytes(floorplan_bytes)

        metadata = {
            "floor_id": floor_id,
            "name": name,
            "building_name": building_name,
            "level_label": level_label,
            "index_name": index_name or self.shared_index_name,
            "meters_per_pixel": meters_per_pixel,
            "floorplan_path": floorplan_path,
        }
        self._write_json(floor_root / "floor.json", metadata)
        return self.get_floor(floor_id)

    def update_floor(
        self,
        floor_id: str,
        *,
        name: str | None = None,
        building_name: str | None = None,
        level_label: str | None = None,
        meters_per_pixel: float | None = None,
        floorplan_bytes: bytes | None = None,
        floorplan_filename: str | None = None,
    ) -> FloorRecord:
        record = self.get_floor(floor_id)
        metadata_path = record.root / "floor.json"
        metadata = self._read_json(metadata_path)

        if name is not None:
            metadata["name"] = name
        if building_name is not None:
            metadata["building_name"] = building_name
        if level_label is not None:
            metadata["level_label"] = level_label
        if meters_per_pixel is not None:
            metadata["meters_per_pixel"] = meters_per_pixel

        if floorplan_bytes is not None:
            current_floorplan_path = metadata.get("floorplan_path")
            if current_floorplan_path:
                existing_path = record.root / str(current_floorplan_path)
                if existing_path.exists():
                    existing_path.unlink()
            suffix = Path(floorplan_filename or "floorplan.png").suffix or ".png"
            floorplan_path = f"floorplan{suffix}"
            (record.root / floorplan_path).write_bytes(floorplan_bytes)
            metadata["floorplan_path"] = floorplan_path

        self._write_json(metadata_path, metadata)

        if meters_per_pixel is not None:
            graph = self.load_graph_payload(floor_id)
            graph["meters_per_pixel"] = meters_per_pixel
            self.save_graph_payload(floor_id, graph)

        return self.get_floor(floor_id)

    def get_floor(self, floor_id: str) -> FloorRecord:
        floor_root = self._floor_root(floor_id)
        metadata_path = floor_root / "floor.json"
        if not metadata_path.exists():
            raise RepositoryError(f"Floor not found: {floor_id}")
        metadata = self._read_json(metadata_path)
        return FloorRecord(
            floor_id=str(metadata["floor_id"]),
            name=str(metadata["name"]),
            building_name=metadata.get("building_name"),
            level_label=metadata.get("level_label"),
            index_name=str(metadata["index_name"]),
            meters_per_pixel=metadata.get("meters_per_pixel"),
            root=floor_root,
            floorplan_path=None
            if metadata.get("floorplan_path") is None
            else floor_root / str(metadata.get("floorplan_path")),
        )

    def list_floors(self) -> list[FloorRecord]:
        records = []
        for floor_json in sorted(self.root.glob("*/floor.json")):
            floor_id = floor_json.parent.name
            try:
                records.append(self.get_floor(floor_id))
            except RepositoryError:
                continue
        return records

    def delete_floor(self, floor_id: str) -> None:
        floor_root = self._floor_root(floor_id)
        if not floor_root.exists():
            raise RepositoryError(f"Floor not found: {floor_id}")
        shutil.rmtree(floor_root)

    def load_graph(self, floor_id: str) -> FloorGraph:
        record = self.get_floor(floor_id)
        graph_path = record.root / "graph.json"
        if not graph_path.exists():
            raise RepositoryError(f"Graph not found for floor: {floor_id}")
        return FloorGraph.from_json_file(floor_id=floor_id, path=graph_path)

    def load_graph_payload(self, floor_id: str) -> dict[str, Any]:
        record = self.get_floor(floor_id)
        graph_path = record.root / "graph.json"
        if not graph_path.exists():
            raise RepositoryError(f"Graph not found for floor: {floor_id}")
        return self._read_json(graph_path)

    def load_floorplan_image_path(self, floor_id: str) -> Path:
        record = self.get_floor(floor_id)
        if record.floorplan_path is None:
            raise RepositoryError(f"Floorplan image not found for floor: {floor_id}")
        if not record.floorplan_path.exists():
            raise RepositoryError(f"Floorplan image not found: {record.floorplan_path}")
        return record.floorplan_path

    def save_room_extraction(self, result: RoomExtractionResult) -> None:
        path = self.get_floor(result.floor_id).root / "rooms.json"
        self._write_json(path, result.to_payload())

    def load_room_extraction(self, floor_id: str) -> RoomExtractionResult:
        path = self.get_floor(floor_id).root / "rooms.json"
        if not path.exists():
            raise RepositoryError(f"Room extraction not found for floor: {floor_id}")
        data = self._read_json(path)
        return RoomExtractionResult.from_payload(data)

    def save_graph_payload(self, floor_id: str, graph: dict[str, Any]) -> None:
        record = self.get_floor(floor_id)
        FloorGraph.from_mapping(floor_id=floor_id, payload=graph, allow_empty=True)
        self._write_json(record.root / "graph.json", graph)

    def add_node(self, floor_id: str, node: NodeCreate) -> FloorNode:
        graph = self.load_graph_payload(floor_id)
        nodes = graph.setdefault("nodes", {})
        location = self._next_location(nodes)
        node_id = f"node_{location}"
        created = FloorNode(
            node_id=node_id,
            location=location,
            x=node.x,
            y=node.y,
            type=node.type,
            corridors=node.corridors,
        )
        nodes[node_id] = created.to_graph_payload()
        self.save_graph_payload(floor_id, graph)
        return created

    def update_node_position(self, floor_id: str, node_id: str, *, x: float, y: float) -> FloorNode:
        graph = self.load_graph_payload(floor_id)
        nodes = graph.setdefault("nodes", {})
        node_payload = nodes.get(node_id)
        if node_payload is None:
            raise RepositoryError(f"Node not found: {node_id}")

        node_payload["x"] = x
        node_payload["y"] = y
        self.save_graph_payload(floor_id, graph)
        return FloorNode(
            node_id=str(node_payload.get("id", node_id)),
            location=int(node_payload.get("location", node_id.replace("node_", ""))),
            x=float(node_payload["x"]),
            y=float(node_payload["y"]),
            type=str(node_payload.get("type", "location")),
            corridors=tuple(str(item) for item in node_payload.get("corridors", [])),
        )

    def delete_node(self, floor_id: str, node_id: str) -> NodeDeletionResult:
        graph = self.load_graph_payload(floor_id)
        nodes = graph.setdefault("nodes", {})
        node_payload = nodes.pop(node_id, None)
        if node_payload is None:
            raise RepositoryError(f"Node not found: {node_id}")

        edges = graph.setdefault("edges", [])
        kept_edges = [edge for edge in edges if edge.get("a") != node_id and edge.get("b") != node_id]
        incident_edges_deleted = len(edges) - len(kept_edges)
        graph["edges"] = kept_edges

        location = int(node_payload.get("location", node_id.replace("node_", "")))
        node_ids_are_frozen = self._node_ids_are_frozen(floor_id)
        images_deleted = self.delete_node_images(floor_id, location)
        descriptions_deleted = self.delete_node_descriptions(floor_id, location)
        renumbered_nodes = {}
        if not node_ids_are_frozen:
            renumbered_nodes = self._compact_draft_node_numbers(floor_id, graph)

        self.save_graph_payload(floor_id, graph)
        return NodeDeletionResult(
            floor_id=floor_id,
            node_id=node_id,
            graph_node_deleted=True,
            incident_edges_deleted=incident_edges_deleted,
            images_deleted=images_deleted,
            descriptions_deleted=descriptions_deleted,
            renumbered_nodes=renumbered_nodes,
        )

    def add_edge(self, floor_id: str, edge: EdgeCreate) -> list[FloorEdge]:
        graph = self.load_graph_payload(floor_id)
        nodes = graph.setdefault("nodes", {})
        if edge.a not in nodes:
            raise RepositoryError(f"Node not found: {edge.a}")
        if edge.b not in nodes:
            raise RepositoryError(f"Node not found: {edge.b}")

        created = [
            FloorEdge(
                edge_id=f"edge_{edge.a}_{edge.b}",
                a=edge.a,
                b=edge.b,
                corridor=edge.corridor,
                length_m=edge.length_m,
                direction_code=edge.direction_code.upper(),
            )
        ]
        if edge.bidirectional:
            created.append(
                FloorEdge(
                    edge_id=f"edge_{edge.b}_{edge.a}",
                    a=edge.b,
                    b=edge.a,
                    corridor=edge.corridor,
                    length_m=edge.length_m,
                    direction_code=self.workflow.reverse_direction_code(edge.direction_code),
                )
            )

        graph.setdefault("edges", []).extend(item.to_graph_payload() for item in created)
        self.save_graph_payload(floor_id, graph)
        return created

    def delete_edge(self, floor_id: str, edge_id: str) -> int:
        graph = self.load_graph_payload(floor_id)
        edges = graph.setdefault("edges", [])
        kept_edges = [edge for edge in edges if edge.get("id") != edge_id]
        deleted = len(edges) - len(kept_edges)
        if deleted == 0:
            raise RepositoryError(f"Edge not found: {edge_id}")
        graph["edges"] = kept_edges
        self.save_graph_payload(floor_id, graph)
        return deleted

    def save_query_image(self, floor_id: str, filename: str, content: bytes) -> Path:
        floor_root = self.get_floor(floor_id).root
        safe_name = self._safe_filename(filename or "query_image.jpg")
        path = floor_root / "query_images" / safe_name
        path.write_bytes(content)
        return path

    def save_node_image(
        self,
        *,
        floor_id: str,
        node_id: str,
        direction: Direction,
        filename: str,
        content: bytes,
    ) -> NodeImageAsset:
        record = self.get_floor(floor_id)
        graph = self.load_graph_payload(floor_id)
        node_payload = graph.get("nodes", {}).get(node_id)
        if node_payload is None:
            raise RepositoryError(f"Node not found: {node_id}")

        location = int(node_payload.get("location", node_id.replace("node_", "")))
        stored_filename = self.workflow.node_image_filename(
            location=location,
            direction=direction,
            original_filename=filename,
        )
        path = record.root / "node_images" / stored_filename
        path.write_bytes(content)
        return NodeImageAsset(
            floor_id=floor_id,
            node_id=node_id,
            location=location,
            direction=direction,
            filename=stored_filename,
            path=path,
        )

    def get_node_capture_state(self, floor_id: str, node_id: str) -> NodeCaptureState:
        graph = self.load_graph_payload(floor_id)
        node_payload = graph.get("nodes", {}).get(node_id)
        if node_payload is None:
            raise RepositoryError(f"Node not found: {node_id}")
        location = int(node_payload.get("location", node_id.replace("node_", "")))
        captured = []
        images_dir = self.get_floor(floor_id).root / "node_images"
        for direction in Direction:
            if list(images_dir.glob(f"node{location}_{direction.value}.*")):
                captured.append(direction)
        return NodeCaptureState(
            floor_id=floor_id,
            node_id=node_id,
            captured_directions=tuple(captured),
        )

    def list_node_image_paths(self, floor_id: str, node_id: str) -> list[Path]:
        graph = self.load_graph_payload(floor_id)
        node_payload = graph.get("nodes", {}).get(node_id)
        if node_payload is None:
            raise RepositoryError(f"Node not found: {node_id}")
        location = int(node_payload.get("location", node_id.replace("node_", "")))
        images_dir = self.get_floor(floor_id).root / "node_images"
        return sorted(images_dir.glob(f"node{location}_*.*"))

    def upsert_node_description(
        self,
        *,
        floor_id: str,
        model_tag: str,
        record: dict[str, Any],
    ) -> None:
        path = self.get_floor(floor_id).root / "descriptions" / f"node_images_{model_tag}.json"
        existing = self._read_json(path) if path.exists() else []
        filename = record.get("filename")
        updated = [item for item in existing if item.get("filename") != filename]
        updated.append(record)
        updated.sort(key=lambda item: str(item.get("filename", "")))
        self._write_json(path, updated)

    def load_node_descriptions(self, floor_id: str, model_tag: str) -> list[dict[str, Any]]:
        path = self.get_floor(floor_id).root / "descriptions" / f"node_images_{model_tag}.json"
        if not path.exists():
            raise RepositoryError(f"Node descriptions not found: {path}")
        data = self._read_json(path)
        if not isinstance(data, list):
            raise RepositoryError(f"Node descriptions must be a JSON list: {path}")
        return data

    def load_relative_locations(self, floor_id: str) -> str:
        path = self.get_floor(floor_id).root / "descriptions" / "node_relative_locations.txt"
        if not path.exists():
            raise RepositoryError(f"Relative locations file not found: {path}")
        return path.read_text(encoding="utf-8").strip()

    def delete_node_images(self, floor_id: str, location: int) -> int:
        images_dir = self.get_floor(floor_id).root / "node_images"
        deleted = 0
        for path in images_dir.glob(f"node{location}_*.*"):
            if path.is_file():
                path.unlink()
                deleted += 1
        return deleted

    def delete_node_descriptions(self, floor_id: str, location: int) -> int:
        descriptions_dir = self.get_floor(floor_id).root / "descriptions"
        deleted = 0
        for path in descriptions_dir.glob("node_images_*.json"):
            records = self._read_json(path)
            kept = []
            for item in records:
                if str(item.get("location")) == str(location):
                    deleted += 1
                else:
                    kept.append(item)
            self._write_json(path, kept)
        return deleted

    def _node_ids_are_frozen(self, floor_id: str) -> bool:
        descriptions_dir = self.get_floor(floor_id).root / "descriptions"
        for path in descriptions_dir.glob("node_images_*.json"):
            records = self._read_json(path)
            if isinstance(records, list) and records:
                return True
        return False

    def _compact_draft_node_numbers(self, floor_id: str, graph: dict[str, Any]) -> dict[str, str]:
        nodes = graph.setdefault("nodes", {})
        ordered = sorted(
            nodes.items(),
            key=lambda item: self._node_sort_key(item[0], item[1]),
        )
        rename_map: dict[str, str] = {}
        compacted_nodes: dict[str, Any] = {}

        for new_location, (old_node_id, payload) in enumerate(ordered, start=1):
            new_node_id = f"node_{new_location}"
            updated_payload = dict(payload)
            updated_payload["id"] = new_node_id
            updated_payload["location"] = new_location
            compacted_nodes[new_node_id] = updated_payload
            if old_node_id != new_node_id:
                rename_map[old_node_id] = new_node_id
                self._rename_draft_node_images(
                    floor_id=floor_id,
                    old_location=self._node_sort_key(old_node_id, payload),
                    new_location=new_location,
                )

        if rename_map:
            graph["nodes"] = compacted_nodes
            graph["edges"] = [
                self._renumber_edge_payload(edge, rename_map)
                for edge in graph.get("edges", [])
            ]
        return rename_map

    def _rename_draft_node_images(
        self,
        *,
        floor_id: str,
        old_location: int,
        new_location: int,
    ) -> None:
        images_dir = self.get_floor(floor_id).root / "node_images"
        temporary_paths: list[tuple[Path, Path]] = []

        for source in images_dir.glob(f"node{old_location}_*.*"):
            if not source.is_file():
                continue
            temporary = source.with_name(f".renumbering_{source.name}")
            source.rename(temporary)
            temporary_paths.append((temporary, source))

        for temporary, original_source in temporary_paths:
            target = original_source.with_name(
                original_source.name.replace(f"node{old_location}_", f"node{new_location}_", 1)
            )
            temporary.rename(target)

    def _renumber_edge_payload(self, edge: dict[str, Any], rename_map: dict[str, str]) -> dict[str, Any]:
        updated = dict(edge)
        updated["a"] = rename_map.get(str(edge.get("a")), str(edge.get("a")))
        updated["b"] = rename_map.get(str(edge.get("b")), str(edge.get("b")))
        old_id = str(edge.get("id", ""))
        if old_id.startswith("edge_"):
            updated["id"] = f"edge_{updated['a']}_{updated['b']}"
        return updated

    def _node_sort_key(self, node_id: str, payload: dict[str, Any]) -> int:
        raw_location = payload.get("location", str(node_id).replace("node_", ""))
        try:
            return int(raw_location)
        except (TypeError, ValueError):
            return 0

    def _floor_root(self, floor_id: str) -> Path:
        return self.root / self._safe_floor_id(floor_id)

    def _safe_floor_id(self, floor_id: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", floor_id):
            raise RepositoryError("floor_id may only contain letters, numbers, underscores, and hyphens.")
        return floor_id

    def _safe_filename(self, filename: str) -> str:
        name = Path(filename).name
        if not name:
            raise RepositoryError("Filename is empty.")
        return name

    def _next_location(self, nodes: dict[str, Any]) -> int:
        locations = []
        for node_id, payload in nodes.items():
            raw_location = payload.get("location", str(node_id).replace("node_", ""))
            try:
                locations.append(int(raw_location))
            except (TypeError, ValueError):
                continue
        return max(locations, default=0) + 1

    def _read_json(self, path: Path) -> Any:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)

    def _write_json(self, path: Path, payload: Any) -> None:
        with path.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
