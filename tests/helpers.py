import json
from dataclasses import dataclass
from typing import Any

from app.domain.floor.models import FloorRoom, PointSuggestionResult, RoomExtractionResult, SuggestedPoint


def visual_feature(
    *,
    feature_type: str = "sign",
    text: str = "large room sign near the door",
) -> dict[str, Any]:
    return {
        "type": feature_type,
        "description": text,
        "Long form open description": text,
        "relative_position_laterality": "center",
        "relative_position_distance": "near",
        "relative_position_verticality": "eye level",
        "any_text": "",
        "Location relative to other objects in the environment": "",
    }


def description_payload(*features: dict[str, Any]) -> dict[str, Any]:
    return {
        "image_summary": "corridor image",
        "visual_feature": list(features),
    }


class FakeEmbedder:
    def __init__(self):
        self.encoded_texts: list[str] = []

    def encode(self, text: str) -> list[float]:
        self.encoded_texts.append(text)
        return [float(len(text)), 1.0]


@dataclass(frozen=True)
class FakeMatch:
    id: str
    score: float


class FakeQueryResult:
    def __init__(self, matches: list[FakeMatch]):
        self.matches = matches


class FakeVectorIndex:
    def __init__(self, matches: list[FakeMatch] | None = None):
        self.matches = matches or []
        self.queries: list[dict[str, Any]] = []
        self.upserts: list[list[dict[str, Any]]] = []

    def query(self, **kwargs) -> FakeQueryResult:
        self.queries.append(kwargs)
        return FakeQueryResult(self.matches)

    def upsert(self, *, vectors: list[dict[str, Any]]) -> None:
        self.upserts.append(vectors)


class FakeReasoningClient:
    def __init__(self, raw_response: str):
        self.raw_response = raw_response
        self.calls: list[dict[str, Any]] = []

    def complete(self, *, model: str, messages: list[dict[str, str]]) -> str:
        self.calls.append({"model": model, "messages": messages})
        return self.raw_response


class FakeDescriptionGenerator:
    def __init__(self, feature_type: str = "sign"):
        self.feature_type = feature_type
        self.paths = []

    def describe_file(self, image_path):
        self.paths.append(image_path)
        return description_payload(
            visual_feature(
                feature_type=self.feature_type,
                text=f"{image_path.name} distinctive visual cue",
            )
        )


class FakeRoomExtractor:
    def __init__(self):
        self.calls = []

    def extract(self, *, floor_id, image_path):
        self.calls.append({"floor_id": floor_id, "image_path": image_path})
        return RoomExtractionResult(
            floor_id=floor_id,
            image_width=100,
            image_height=80,
            rooms=(
                FloorRoom(
                    room_id="room_722",
                    label="722",
                    room_type="office",
                    text="722 OFF CS 223 SF",
                    polygon=((10, 10), (40, 10), (40, 30), (10, 30)),
                    confidence=0.8,
                ),
            ),
            warnings=(),
        )


class FakePointSuggester:
    def __init__(self):
        self.calls = []

    def suggest(self, *, floor_id, image_path):
        self.calls.append({"floor_id": floor_id, "image_path": image_path})
        return PointSuggestionResult(
            floor_id=floor_id,
            image_width=100,
            image_height=80,
            points=(
                SuggestedPoint(
                    point_id="suggested_point_1",
                    x=25.0,
                    y=50.0,
                    kind="junction",
                    score=42.0,
                ),
            ),
            warnings=(),
        )


class FakePointSuggestionVisionClient:
    def __init__(self, payload: dict[str, Any] | None = None, payloads: list[dict[str, Any]] | None = None):
        self.payload = payload or {}
        self.payloads = list(payloads or [])
        self.calls = []

    def suggest_points(self, *, model, prompt, image_bytes, mime_type, temperature, schema=None, num_ctx=None):
        self.calls.append(
            {
                "type": "json",
                "model": model,
                "prompt": prompt,
                "mime_type": mime_type,
                "temperature": temperature,
                "image_bytes": image_bytes,
                "schema": schema,
                "num_ctx": num_ctx,
            }
        )
        if self.payloads:
            return self.payloads.pop(0)
        return self.payload

    def analyze_text(self, *, model, prompt, image_bytes, mime_type, temperature, num_ctx=None):
        self.calls.append(
            {
                "type": "text",
                "model": model,
                "prompt": prompt,
                "mime_type": mime_type,
                "temperature": temperature,
                "image_bytes": image_bytes,
                "num_ctx": num_ctx,
            }
        )
        if self.payloads:
            next_payload = self.payloads.pop(0)
            if isinstance(next_payload, str):
                return next_payload
            return json.dumps(next_payload)
        if isinstance(self.payload, str):
            return self.payload
        return json.dumps(self.payload)

    def mark_points(self, *, model, prompt, image_bytes, mime_type, temperature):
        self.calls.append(
            {
                "type": "mark",
                "model": model,
                "prompt": prompt,
                "mime_type": mime_type,
                "temperature": temperature,
                "image_bytes": image_bytes,
            }
        )
        if self.payloads:
            next_payload = self.payloads.pop(0)
            if isinstance(next_payload, tuple):
                return next_payload
            return next_payload, "image/png"
        if isinstance(self.payload, tuple):
            return self.payload
        return self.payload, "image/png"
