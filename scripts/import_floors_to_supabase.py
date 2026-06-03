from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import psycopg

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import load_env
from app.domain.floor.models import Direction
from app.infrastructure.storage.supabase_storage import SupabaseStorageClient
from app.repositories.supabase_floor_repository import SupabaseFloorRepository


NODE_IMAGE_PATTERN = re.compile(r"node(\d+)_(north|east|south|west)\.[^.]+$", re.IGNORECASE)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Import local data/floors seed data into Supabase Postgres and Storage."
    )
    parser.add_argument("--source", default="data/floors", help="Local floors directory.")
    parser.add_argument("--schema", default="db/supabase_schema.sql", help="Schema SQL file.")
    parser.add_argument("--apply-schema", action="store_true", help="Apply schema before importing.")
    parser.add_argument("--dry-run", action="store_true", help="Print planned imports without writing.")
    args = parser.parse_args()

    load_env()
    source_root = Path(args.source)
    if not source_root.exists():
        raise SystemExit(f"Source directory not found: {source_root}")

    floors = sorted(path for path in source_root.iterdir() if (path / "floor.json").exists())
    if not floors:
        raise SystemExit(f"No floor.json files found under {source_root}")

    repository = None
    if not args.dry_run or args.apply_schema:
        database_url = _required_env("SUPABASE_DATABASE_URL", fallback="DATABASE_URL")
        if args.apply_schema:
            print(f"Applying schema from {args.schema}")
            if not args.dry_run:
                _apply_schema(database_url, Path(args.schema))

        if not args.dry_run:
            supabase_url = _required_env("SUPABASE_URL")
            service_role_key = _required_env("SUPABASE_SERVICE_ROLE_KEY")
            storage_bucket = _env("SUPABASE_STORAGE_BUCKET", "ogen-floor-assets")
            shared_index_name = _env("OGEN_PINECONE_INDEX_NAME", "ogen-localization")
            repository = SupabaseFloorRepository(
                database_url=database_url,
                storage=SupabaseStorageClient(
                    url=supabase_url,
                    service_role_key=service_role_key,
                    bucket=storage_bucket,
                    public_base_url=_env("SUPABASE_STORAGE_PUBLIC_BASE_URL", ""),
                ),
                shared_index_name=shared_index_name,
            )

    for floor_root in floors:
        _import_floor(repository, floor_root=floor_root, dry_run=args.dry_run)

    print(f"Imported {len(floors)} floor(s)." if not args.dry_run else f"Dry run complete for {len(floors)} floor(s).")


def _import_floor(repository: SupabaseFloorRepository | None, *, floor_root: Path, dry_run: bool) -> None:
    metadata = _read_json(floor_root / "floor.json")
    graph = _read_json(floor_root / "graph.json")
    floor_id = str(metadata["floor_id"])
    floorplan_path = _floorplan_path(floor_root, metadata)

    print(f"- {floor_id}: {metadata.get('name', floor_id)}")
    print(f"  graph nodes={len(graph.get('nodes', {}))} edges={len(graph.get('edges', []))}")
    if floorplan_path:
        print(f"  floorplan={floorplan_path.name}")
    if dry_run:
        _print_optional_assets(floor_root)
        return
    if repository is None:
        raise RuntimeError("Supabase repository was not configured.")

    repository.create_floor(
        floor_id=floor_id,
        name=str(metadata.get("name", floor_id)),
        building_name=metadata.get("building_name"),
        level_label=metadata.get("level_label"),
        graph=graph,
        floorplan_bytes=floorplan_path.read_bytes() if floorplan_path else None,
        floorplan_filename=floorplan_path.name if floorplan_path else None,
        meters_per_pixel=metadata.get("meters_per_pixel"),
        index_name=metadata.get("index_name"),
    )

    rooms_path = floor_root / "rooms.json"
    if rooms_path.exists():
        from app.domain.floor.models import RoomExtractionResult

        repository.save_room_extraction(RoomExtractionResult.from_payload(_read_json(rooms_path)))

    _import_node_images(repository, floor_id=floor_id, floor_root=floor_root, graph=graph)
    _import_descriptions(repository, floor_id=floor_id, floor_root=floor_root)
    _import_relative_locations(repository, floor_id=floor_id, floor_root=floor_root)


def _import_node_images(
    repository: SupabaseFloorRepository,
    *,
    floor_id: str,
    floor_root: Path,
    graph: dict[str, Any],
) -> None:
    by_location = {
        int(payload.get("location", str(node_id).replace("node_", ""))): node_id
        for node_id, payload in graph.get("nodes", {}).items()
    }
    images_dir = floor_root / "node_images"
    if not images_dir.exists():
        return
    count = 0
    for image_path in sorted(images_dir.iterdir()):
        if not image_path.is_file():
            continue
        match = NODE_IMAGE_PATTERN.fullmatch(image_path.name)
        if not match:
            continue
        location = int(match.group(1))
        node_id = by_location.get(location)
        if not node_id:
            continue
        repository.save_node_image(
            floor_id=floor_id,
            node_id=node_id,
            direction=Direction(match.group(2).lower()),
            filename=image_path.name,
            content=image_path.read_bytes(),
        )
        count += 1
    if count:
        print(f"  node_images={count}")


def _import_descriptions(repository: SupabaseFloorRepository, *, floor_id: str, floor_root: Path) -> None:
    descriptions_dir = floor_root / "descriptions"
    if not descriptions_dir.exists():
        return
    total = 0
    for descriptions_path in sorted(descriptions_dir.glob("node_images_*.json")):
        model_tag = descriptions_path.stem.removeprefix("node_images_")
        records = _read_json(descriptions_path)
        if not isinstance(records, list):
            continue
        for record in records:
            repository.upsert_node_description(floor_id=floor_id, model_tag=model_tag, record=record)
            total += 1
    if total:
        print(f"  descriptions={total}")


def _import_relative_locations(repository: SupabaseFloorRepository, *, floor_id: str, floor_root: Path) -> None:
    path = floor_root / "descriptions" / "node_relative_locations.txt"
    if path.exists():
        repository.upsert_relative_locations(floor_id, path.read_text(encoding="utf-8").strip())
        print("  relative_locations=1")


def _print_optional_assets(floor_root: Path) -> None:
    node_images = list((floor_root / "node_images").glob("*")) if (floor_root / "node_images").exists() else []
    descriptions = list((floor_root / "descriptions").glob("node_images_*.json")) if (floor_root / "descriptions").exists() else []
    rooms = floor_root / "rooms.json"
    print(f"  node_images={len([path for path in node_images if path.is_file()])}")
    print(f"  description_files={len(descriptions)}")
    print(f"  rooms={'yes' if rooms.exists() else 'no'}")


def _floorplan_path(floor_root: Path, metadata: dict[str, Any]) -> Path | None:
    raw_path = metadata.get("floorplan_path")
    if raw_path:
        path = floor_root / str(raw_path)
        if path.exists():
            return path
    for candidate in ("floorplan.png", "floorplan.jpg", "floorplan.jpeg"):
        path = floor_root / candidate
        if path.exists():
            return path
    return None


def _apply_schema(database_url: str, schema_path: Path) -> None:
    if not schema_path.exists():
        raise SystemExit(f"Schema file not found: {schema_path}")
    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cursor:
            cursor.execute(schema_path.read_text(encoding="utf-8"))


def _read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _required_env(name: str, fallback: str | None = None) -> str:
    value = _env(name, "")
    if not value and fallback:
        value = _env(fallback, "")
    if not value:
        if fallback:
            raise SystemExit(f"{name} or {fallback} is required.")
        raise SystemExit(f"{name} is required.")
    return value


def _env(name: str, default: str) -> str:
    import os

    return os.getenv(name, default).strip()


if __name__ == "__main__":
    main()
