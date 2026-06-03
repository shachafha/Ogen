from pathlib import Path

from app.domain.floor.models import (
    CAPTURE_DIRECTIONS,
    CaptureSession,
    Direction,
    NodeCaptureState,
)


OPPOSITE_DIRECTION = {
    "N": "S",
    "S": "N",
    "E": "W",
    "W": "E",
}


class FloorMappingWorkflow:
    """Pure mapping workflow rules, independent of storage and LLM providers."""

    def build_capture_session(
        self,
        *,
        floor_id: str,
        node_id: str,
        captured_directions: set[Direction],
    ) -> CaptureSession:
        state = NodeCaptureState(
            floor_id=floor_id,
            node_id=node_id,
            captured_directions=tuple(
                direction for direction in CAPTURE_DIRECTIONS if direction in captured_directions
            ),
        )
        next_direction = state.missing_directions[0] if state.missing_directions else None
        return CaptureSession(
            floor_id=floor_id,
            node_id=node_id,
            state=state,
            next_direction=next_direction,
            instructions=self._capture_instructions(node_id, next_direction),
        )

    def node_image_filename(self, *, location: int, direction: Direction, original_filename: str) -> str:
        suffix = Path(original_filename).suffix.lower() or ".jpg"
        if suffix == ".jpeg":
            suffix = ".jpg"
        return f"node{location}_{direction.value}{suffix}"

    def reverse_direction_code(self, direction_code: str) -> str:
        normalized = direction_code.strip().upper()
        try:
            return OPPOSITE_DIRECTION[normalized]
        except KeyError as exc:
            raise ValueError(f"Unsupported direction code: {direction_code}") from exc

    def _capture_instructions(self, node_id: str, direction: Direction | None) -> list[str]:
        if direction is None:
            return [
                f"All four images for {node_id} have been captured.",
                "Review image quality, then generate descriptions.",
            ]

        return [
            f"Stand at {node_id}.",
            f"Point the camera {direction.value}.",
            "Capture one stable image of the corridor or surrounding environment.",
        ]
