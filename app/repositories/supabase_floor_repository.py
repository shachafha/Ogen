from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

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
from app.infrastructure.storage.supabase_storage import SupabaseStorageClient
from app.repositories.floor_repository import FloorRecord, RepositoryError


class SupabaseFloorRepository:
    """Production repository backed by Postgres rows and Supabase Storage objects."""

    def __init__(
        self,
        *,
        database_url: str,
        storage: SupabaseStorageClient,
        shared_index_name: str = "ogen-localization",
        temp_root: Path | str | None = None,
    ):
        self.database_url = database_url
        self.storage = storage
        self.shared_index_name = shared_index_name
        self.workflow = FloorMappingWorkflow()
        self.temp_root = Path(temp_root or tempfile.gettempdir()) / "ogen_supabase_assets"
        self.temp_root.mkdir(parents=True, exist_ok=True)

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

        floorplan_object_path = None
        floorplan_content_type = None
        floorplan_original_filename = None
        if floorplan_bytes:
            suffix = Path(floorplan_filename or "floorplan.png").suffix or ".png"
            stored = self.storage.upload_bytes(
                object_path=f"floors/{floor_id}/floorplan{suffix.lower()}",
                content=floorplan_bytes,
            )
            floorplan_object_path = stored.path
            floorplan_content_type = stored.content_type
            floorplan_original_filename = floorplan_filename or f"floorplan{suffix.lower()}"

        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    insert into floors (
                        floor_id, name, building_name, level_label, index_name,
                        meters_per_pixel, floorplan_object_path,
                        floorplan_content_type, floorplan_original_filename
                    )
                    values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    on conflict (floor_id) do update set
                        name = excluded.name,
                        building_name = excluded.building_name,
                        level_label = excluded.level_label,
                        index_name = excluded.index_name,
                        meters_per_pixel = excluded.meters_per_pixel,
                        floorplan_object_path = excluded.floorplan_object_path,
                        floorplan_content_type = excluded.floorplan_content_type,
                        floorplan_original_filename = excluded.floorplan_original_filename,
                        updated_at = now()
                    """,
                    (
                        floor_id,
                        name,
                        building_name,
                        level_label,
                        index_name or self.shared_index_name,
                        meters_per_pixel,
                        floorplan_object_path,
                        floorplan_content_type,
                        floorplan_original_filename,
                    ),
                )
                cursor.execute(
                    """
                    insert into floor_graphs (floor_id, graph)
                    values (%s, %s)
                    on conflict (floor_id) do update set graph = excluded.graph, updated_at = now()
                    """,
                    (floor_id, json.dumps(graph_payload)),
                )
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
        updates = {
            "name": name if name is not None else record.name,
            "building_name": building_name if building_name is not None else record.building_name,
            "level_label": level_label if level_label is not None else record.level_label,
            "meters_per_pixel": meters_per_pixel
            if meters_per_pixel is not None
            else record.meters_per_pixel,
        }
        floor_row = self._floor_row(floor_id)
        floorplan_object_path = floor_row.get("floorplan_object_path")
        floorplan_content_type = floor_row.get("floorplan_content_type")
        floorplan_original_filename = floor_row.get("floorplan_original_filename")
        if floorplan_bytes is not None:
            suffix = Path(floorplan_filename or "floorplan.png").suffix or ".png"
            stored = self.storage.upload_bytes(
                object_path=f"floors/{floor_id}/floorplan{suffix.lower()}",
                content=floorplan_bytes,
            )
            floorplan_object_path = stored.path
            floorplan_content_type = stored.content_type
            floorplan_original_filename = floorplan_filename or f"floorplan{suffix.lower()}"

        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    update floors
                    set name = %s,
                        building_name = %s,
                        level_label = %s,
                        meters_per_pixel = %s,
                        floorplan_object_path = %s,
                        floorplan_content_type = %s,
                        floorplan_original_filename = %s,
                        updated_at = now()
                    where floor_id = %s
                    """,
                    (
                        updates["name"],
                        updates["building_name"],
                        updates["level_label"],
                        updates["meters_per_pixel"],
                        floorplan_object_path,
                        floorplan_content_type,
                        floorplan_original_filename,
                        floor_id,
                    ),
                )

        if meters_per_pixel is not None:
            graph = self.load_graph_payload(floor_id)
            graph["meters_per_pixel"] = meters_per_pixel
            self.save_graph_payload(floor_id, graph)
        return self.get_floor(floor_id)

    def get_floor(self, floor_id: str) -> FloorRecord:
        row = self._floor_row(floor_id)
        floorplan_path = None
        if row.get("floorplan_object_path"):
            floorplan_path = Path(str(row["floorplan_object_path"]))
        return FloorRecord(
            floor_id=str(row["floor_id"]),
            name=str(row["name"]),
            building_name=row.get("building_name"),
            level_label=row.get("level_label"),
            index_name=str(row["index_name"]),
            meters_per_pixel=row.get("meters_per_pixel"),
            root=Path(f"supabase://{row['floor_id']}"),
            floorplan_path=floorplan_path,
        )

    def list_floors(self) -> list[FloorRecord]:
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute("select * from floors order by floor_id")
                return [self._record_from_row(row) for row in cursor.fetchall()]

    def delete_floor(self, floor_id: str) -> None:
        floor_id = self._safe_floor_id(floor_id)
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute("delete from floors where floor_id = %s", (floor_id,))
                if cursor.rowcount == 0:
                    raise RepositoryError(f"Floor not found: {floor_id}")
        self.storage.remove_prefix(f"floors/{floor_id}")

    def load_graph(self, floor_id: str) -> FloorGraph:
        return FloorGraph.from_mapping(
            floor_id=floor_id,
            payload=self.load_graph_payload(floor_id),
            allow_empty=True,
        )

    def load_graph_payload(self, floor_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute("select graph from floor_graphs where floor_id = %s", (floor_id,))
                row = cursor.fetchone()
        if not row:
            raise RepositoryError(f"Graph not found for floor: {floor_id}")
        return self._json_value(row["graph"])

    def save_graph_payload(self, floor_id: str, graph: dict[str, Any]) -> None:
        FloorGraph.from_mapping(floor_id=floor_id, payload=graph, allow_empty=True)
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    insert into floor_graphs (floor_id, graph)
                    values (%s, %s)
                    on conflict (floor_id) do update set graph = excluded.graph, updated_at = now()
                    """,
                    (floor_id, json.dumps(graph)),
                )

    def load_floorplan_image_path(self, floor_id: str) -> Path:
        row = self._floor_row(floor_id)
        object_path = row.get("floorplan_object_path")
        if not object_path:
            raise RepositoryError(f"Floorplan image not found for floor: {floor_id}")
        destination = self._temp_path(floor_id, "floorplan", Path(str(object_path)).suffix or ".png")
        return self.storage.download_to_path(object_path=str(object_path), destination=destination)

    def save_room_extraction(self, result: RoomExtractionResult) -> None:
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    insert into floor_rooms (floor_id, payload)
                    values (%s, %s)
                    on conflict (floor_id) do update set payload = excluded.payload, updated_at = now()
                    """,
                    (result.floor_id, json.dumps(result.to_payload())),
                )

    def load_room_extraction(self, floor_id: str) -> RoomExtractionResult:
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute("select payload from floor_rooms where floor_id = %s", (floor_id,))
                row = cursor.fetchone()
        if not row:
            raise RepositoryError(f"Room extraction not found for floor: {floor_id}")
        return RoomExtractionResult.from_payload(self._json_value(row["payload"]))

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
        safe_name = self._safe_filename(filename or "query_image.jpg")
        object_path = f"floors/{floor_id}/query_images/{safe_name}"
        self.storage.upload_bytes(object_path=object_path, content=content)
        destination = self._temp_path(floor_id, f"query_{safe_name}", Path(safe_name).suffix or ".jpg")
        destination.write_bytes(content)
        return destination

    def save_node_image(
        self,
        *,
        floor_id: str,
        node_id: str,
        direction: Direction,
        filename: str,
        content: bytes,
    ) -> NodeImageAsset:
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
        object_path = f"floors/{floor_id}/node_images/{stored_filename}"
        self.storage.upload_bytes(object_path=object_path, content=content)
        self._upsert_asset(
            floor_id=floor_id,
            kind="node_image",
            object_path=object_path,
            filename=stored_filename,
            node_id=node_id,
            location=location,
            direction=direction.value,
        )
        path = self._temp_path(floor_id, stored_filename, Path(stored_filename).suffix or ".jpg")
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
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    select direction from floor_assets
                    where floor_id = %s and kind = 'node_image' and location = %s
                    """,
                    (floor_id, location),
                )
                captured = [
                    Direction(str(row["direction"]))
                    for row in cursor.fetchall()
                    if row.get("direction") in {direction.value for direction in Direction}
                ]
        return NodeCaptureState(
            floor_id=floor_id,
            node_id=node_id,
            captured_directions=tuple(sorted(set(captured), key=lambda item: item.value)),
        )

    def list_node_image_paths(self, floor_id: str, node_id: str) -> list[Path]:
        graph = self.load_graph_payload(floor_id)
        node_payload = graph.get("nodes", {}).get(node_id)
        if node_payload is None:
            raise RepositoryError(f"Node not found: {node_id}")
        location = int(node_payload.get("location", node_id.replace("node_", "")))
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    select object_path, filename from floor_assets
                    where floor_id = %s and kind = 'node_image' and location = %s
                    order by filename
                    """,
                    (floor_id, location),
                )
                rows = cursor.fetchall()
        paths = []
        for row in rows:
            filename = str(row["filename"])
            destination = self._temp_path(floor_id, filename, Path(filename).suffix or ".jpg")
            paths.append(self.storage.download_to_path(object_path=str(row["object_path"]), destination=destination))
        return sorted(paths)

    def upsert_node_description(
        self,
        *,
        floor_id: str,
        model_tag: str,
        record: dict[str, Any],
    ) -> None:
        filename = str(record.get("filename", ""))
        if not filename:
            raise RepositoryError("Node description record requires filename.")
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    insert into node_descriptions (
                        floor_id, model_tag, filename, location, direction, payload
                    )
                    values (%s, %s, %s, %s, %s, %s)
                    on conflict (floor_id, model_tag, filename) do update set
                        location = excluded.location,
                        direction = excluded.direction,
                        payload = excluded.payload,
                        updated_at = now()
                    """,
                    (
                        floor_id,
                        model_tag,
                        filename,
                        record.get("location"),
                        record.get("direction"),
                        json.dumps(record),
                    ),
                )

    def load_node_descriptions(self, floor_id: str, model_tag: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    select payload from node_descriptions
                    where floor_id = %s and model_tag = %s
                    order by filename
                    """,
                    (floor_id, model_tag),
                )
                rows = cursor.fetchall()
        if not rows:
            raise RepositoryError(f"Node descriptions not found for floor: {floor_id}")
        return [self._json_value(row["payload"]) for row in rows]

    def load_relative_locations(self, floor_id: str) -> str:
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    select content from floor_text_assets
                    where floor_id = %s and kind = 'node_relative_locations'
                    """,
                    (floor_id,),
                )
                row = cursor.fetchone()
        if not row:
            raise RepositoryError(f"Relative locations file not found for floor: {floor_id}")
        return str(row["content"]).strip()

    def upsert_relative_locations(self, floor_id: str, content: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    insert into floor_text_assets (floor_id, kind, content)
                    values (%s, 'node_relative_locations', %s)
                    on conflict (floor_id, kind) do update set content = excluded.content, updated_at = now()
                    """,
                    (floor_id, content),
                )

    def delete_node_images(self, floor_id: str, location: int) -> int:
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    delete from floor_assets
                    where floor_id = %s and kind = 'node_image' and location = %s
                    returning object_path
                    """,
                    (floor_id, location),
                )
                rows = cursor.fetchall()
        for row in rows:
            self.storage.remove_objects([str(row["object_path"])])
        return len(rows)

    def delete_node_descriptions(self, floor_id: str, location: int) -> int:
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    delete from node_descriptions
                    where floor_id = %s and location = %s
                    """,
                    (floor_id, location),
                )
                return cursor.rowcount

    def _node_ids_are_frozen(self, floor_id: str) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "select exists(select 1 from node_descriptions where floor_id = %s)",
                    (floor_id,),
                )
                row = cursor.fetchone()
        return bool(row and row["exists"])

    def _compact_draft_node_numbers(self, floor_id: str, graph: dict[str, Any]) -> dict[str, str]:
        nodes = graph.setdefault("nodes", {})
        ordered = sorted(nodes.items(), key=lambda item: self._node_sort_key(item[0], item[1]))
        rename_map: dict[str, str] = {}
        compacted_nodes: dict[str, Any] = {}
        for new_location, (old_node_id, payload) in enumerate(ordered, start=1):
            new_node_id = f"node_{new_location}"
            updated_payload = dict(payload)
            old_location = self._node_sort_key(old_node_id, payload)
            updated_payload["id"] = new_node_id
            updated_payload["location"] = new_location
            compacted_nodes[new_node_id] = updated_payload
            if old_node_id != new_node_id:
                rename_map[old_node_id] = new_node_id
                self._rename_draft_node_assets(
                    floor_id=floor_id,
                    old_node_id=old_node_id,
                    new_node_id=new_node_id,
                    old_location=old_location,
                    new_location=new_location,
                )
        if rename_map:
            graph["nodes"] = compacted_nodes
            graph["edges"] = [self._renumber_edge_payload(edge, rename_map) for edge in graph.get("edges", [])]
        return rename_map

    def _rename_draft_node_assets(
        self,
        *,
        floor_id: str,
        old_node_id: str,
        new_node_id: str,
        old_location: int,
        new_location: int,
    ) -> None:
        # Existing storage object names are left intact; metadata is updated so future
        # generated descriptions and capture state use the compacted graph numbering.
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    update floor_assets
                    set node_id = %s, location = %s, updated_at = now()
                    where floor_id = %s and node_id = %s and location = %s
                    """,
                    (new_node_id, new_location, floor_id, old_node_id, old_location),
                )

    def _renumber_edge_payload(self, edge: dict[str, Any], rename_map: dict[str, str]) -> dict[str, Any]:
        updated = dict(edge)
        updated["a"] = rename_map.get(str(edge.get("a")), str(edge.get("a")))
        updated["b"] = rename_map.get(str(edge.get("b")), str(edge.get("b")))
        old_id = str(edge.get("id", ""))
        if old_id.startswith("edge_"):
            updated["id"] = f"edge_{updated['a']}_{updated['b']}"
        return updated

    def _upsert_asset(
        self,
        *,
        floor_id: str,
        kind: str,
        object_path: str,
        filename: str,
        node_id: str | None = None,
        location: int | None = None,
        direction: str | None = None,
    ) -> None:
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    insert into floor_assets (
                        floor_id, kind, object_path, filename, node_id, location, direction
                    )
                    values (%s, %s, %s, %s, %s, %s, %s)
                    on conflict (floor_id, kind, object_path) do update set
                        filename = excluded.filename,
                        node_id = excluded.node_id,
                        location = excluded.location,
                        direction = excluded.direction,
                        updated_at = now()
                    """,
                    (floor_id, kind, object_path, filename, node_id, location, direction),
                )

    def _floor_row(self, floor_id: str) -> dict[str, Any]:
        floor_id = self._safe_floor_id(floor_id)
        with self._connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute("select * from floors where floor_id = %s", (floor_id,))
                row = cursor.fetchone()
        if not row:
            raise RepositoryError(f"Floor not found: {floor_id}")
        return row

    def _record_from_row(self, row: dict[str, Any]) -> FloorRecord:
        return FloorRecord(
            floor_id=str(row["floor_id"]),
            name=str(row["name"]),
            building_name=row.get("building_name"),
            level_label=row.get("level_label"),
            index_name=str(row["index_name"]),
            meters_per_pixel=row.get("meters_per_pixel"),
            root=Path(f"supabase://{row['floor_id']}"),
            floorplan_path=Path(str(row["floorplan_object_path"]))
            if row.get("floorplan_object_path")
            else None,
        )

    def _connect(self):
        return psycopg.connect(self.database_url, row_factory=dict_row)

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

    def _node_sort_key(self, node_id: str, payload: dict[str, Any]) -> int:
        raw_location = payload.get("location", str(node_id).replace("node_", ""))
        try:
            return int(raw_location)
        except (TypeError, ValueError):
            return 0

    def _json_value(self, value: Any) -> Any:
        if isinstance(value, str):
            return json.loads(value)
        return value

    def _temp_path(self, floor_id: str, name: str, suffix: str) -> Path:
        safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)
        if not safe_name.endswith(suffix):
            safe_name = f"{safe_name}{suffix}"
        path = self.temp_root / self._safe_floor_id(floor_id) / safe_name
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
