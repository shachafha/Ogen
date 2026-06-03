from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.domain.floor.corridor_extraction import CorridorExtractionConfig, OpenCvCorridorExtractor
from app.domain.floor.room_extraction import RoomExtractionDependencyError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Extract a corridor mask from a floorplan image.")
    parser.add_argument("--image", required=True, help="Path to the source floorplan image.")
    parser.add_argument("--output-dir", required=True, help="Directory for output artifacts.")
    parser.add_argument("--floor-id", help="Optional floor/source identifier.")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Write intermediate stage masks in addition to the main mask, overlay, and debug JSON.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    image_path = Path(args.image).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    config = CorridorExtractionConfig(debug_artifacts=bool(args.debug))
    extractor = OpenCvCorridorExtractor(config=config)

    try:
        result = extractor.extract(
            image_path=image_path,
            floor_id=args.floor_id,
            output_dir=output_dir,
        )
    except (RoomExtractionDependencyError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(json.dumps(result.to_payload(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
