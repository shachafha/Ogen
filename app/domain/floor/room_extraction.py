from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.domain.floor.models import FloorRoom, RoomExtractionResult
from app.domain.floor.models import PointSuggestionResult, SuggestedPoint
from app.domain.localization.json_utils import JsonResponseParser


class RoomExtractionDependencyError(RuntimeError):
    pass


class RoomExtractor(Protocol):
    def extract(self, *, floor_id: str, image_path: Path) -> RoomExtractionResult:
        ...


class PointSuggester(Protocol):
    def suggest(self, *, floor_id: str, image_path: Path) -> PointSuggestionResult:
        ...


class PointSuggestionVisionClient(Protocol):
    def suggest_points(
        self,
        *,
        model: str,
        prompt: str,
        image_bytes: bytes,
        mime_type: str,
        temperature: float,
        schema: dict[str, Any] | None = None,
        num_ctx: int | None = None,
    ) -> dict[str, Any]:
        ...


@dataclass(frozen=True)
class OpenCvRoomExtractionConfig:
    min_room_area_ratio: float = 0.00035
    max_room_area_ratio: float = 0.55
    wall_dilation_px: int = 5
    polygon_epsilon_ratio: float = 0.01
    min_wall_component_area: int = 24
    min_wall_component_span_ratio: float = 0.012
    min_iqr_retention_ratio: float = 0.35
    max_iqr_retention_ratio: float = 2.5
    lower_area_percentile: float = 0.40
    upper_area_percentile: float = 0.90
    long_line_ratio: float = 0.08
    thin_line_max_px: int = 3
    enable_ocr: bool = True
    room_crop_padding_px: int = 8


@dataclass(frozen=True)
class OcrBlock:
    text: str
    x: float
    y: float
    width: float
    height: float

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.width / 2, self.y + self.height / 2)


@dataclass(frozen=True)
class OpenCvPointSuggestionConfig:
    wall_dilation_px: int = 5
    min_corridor_component_area_ratio: float = 0.0008
    max_points: int = 18
    min_point_spacing_ratio: float = 0.08
    interval_spacing_ratio: float = 0.11
    corridor_min_width_ratio: float = 0.018
    corridor_max_width_ratio: float = 0.11
    corridor_min_run_ratio: float = 0.05
    corridor_aspect_ratio: float = 1.55
    centerline_balance_ratio: float = 0.06
    border_margin_ratio: float = 0.03
    endpoint_clearance_ratio: float = 0.45


@dataclass(frozen=True)
class LocalModelPointSuggestionConfig:
    model_path: Path | None = None
    input_image_size: int = 1024
    segmentation_threshold: float = 0.45
    corridor_channel_index: int = 0
    wall_channel_index: int | None = 1
    room_channel_index: int | None = 2
    door_channel_index: int | None = None


@dataclass(frozen=True)
class GeminiPointSuggestionConfig:
    model: str = "gemini-2.5-flash"
    max_points: int = 18
    min_points: int = 8
    temperature: float = 0.2
    timeout_seconds: int = 45


@dataclass(frozen=True)
class NanoBananaPointSuggestionConfig:
    model: str = "gemini-3.1-flash-image"
    min_points: int = 4
    temperature: float = 0.1
    timeout_seconds: int = 90


@dataclass(frozen=True)
class OllamaPointSuggestionConfig:
    model: str = "gemma4:e2b"
    host: str = "http://127.0.0.1:11434"
    max_points: int = 8
    min_points: int = 4
    temperature: float = 0.2
    timeout_seconds: int = 90
    refine_passes: int = 0
    num_ctx: int = 8192


@dataclass(frozen=True)
class SegmentationPrediction:
    corridor_mask: Any
    warnings: tuple[str, ...] = ()


class FloorplanSegmentationPredictor(Protocol):
    def predict(self, *, image_path: Path) -> SegmentationPrediction:
        ...


class GeminiPointSuggestionClient:
    def __init__(self, api_key: str, *, timeout_seconds: int = 45):
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds

    def suggest_points(
        self,
        *,
        model: str,
        prompt: str,
        image_bytes: bytes,
        mime_type: str,
        temperature: float,
        schema: dict[str, Any] | None = None,
        num_ctx: int | None = None,
    ) -> dict[str, Any]:
        print(f"[GeminiPointSuggestion] model={model}")
        print("[GeminiPointSuggestion] prompt begin")
        print(prompt)
        print("[GeminiPointSuggestion] prompt end")
        encoded = base64.b64encode(image_bytes).decode("utf-8")
        response_schema = schema or {
            "type": "object",
            "properties": {
                "selections": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "integer"},
                            "kind": {"type": "string"},
                            "confidence": {"type": "number"},
                            "reason": {"type": "string"},
                            "move_direction": {"type": "string"},
                            "move_amount": {"type": "string"},
                        },
                        "required": ["id", "kind", "confidence", "reason", "move_direction", "move_amount"],
                    },
                },
                "warnings": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
            "required": ["selections", "warnings"],
        }
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": mime_type,
                                "data": encoded,
                            }
                        },
                    ],
                }
            ],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
                "responseJsonSchema": response_schema,
            },
        }
        request = urllib.request.Request(
            url=f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RoomExtractionDependencyError(
                f"Gemini point suggestion request failed with HTTP {exc.code}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RoomExtractionDependencyError(
                f"Gemini point suggestion request failed: {exc.reason}"
            ) from exc

        print("[GeminiPointSuggestion] raw response begin")
        print(raw)
        print("[GeminiPointSuggestion] raw response end")
        payload = json.loads(raw)
        parts = (
            payload.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [])
        )
        text = "".join(str(part.get("text", "")) for part in parts if part.get("text"))
        if not text.strip():
            raise RoomExtractionDependencyError(
                "Gemini point suggestion response did not contain JSON text."
            )
        return JsonResponseParser.parse_object(text)

    def mark_points(
        self,
        *,
        model: str,
        prompt: str,
        image_bytes: bytes,
        mime_type: str,
        temperature: float,
    ) -> tuple[bytes, str]:
        print(f"[NanoBananaPointSuggestion] model={model}")
        print("[NanoBananaPointSuggestion] prompt begin")
        print(prompt)
        print("[NanoBananaPointSuggestion] prompt end")
        encoded = base64.b64encode(image_bytes).decode("utf-8")
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": mime_type,
                                "data": encoded,
                            }
                        },
                    ],
                }
            ],
            "generationConfig": {
                "temperature": temperature,
            },
        }
        request = urllib.request.Request(
            url=f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RoomExtractionDependencyError(
                f"Nano Banana point marking request failed with HTTP {exc.code}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RoomExtractionDependencyError(
                f"Nano Banana point marking request failed: {exc.reason}"
            ) from exc

        payload = json.loads(raw)
        parts = (
            payload.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [])
        )
        text_parts = []
        for part in parts:
            inline_data = part.get("inlineData") or part.get("inline_data")
            if inline_data:
                data = inline_data.get("data")
                if data:
                    output_mime_type = (
                        inline_data.get("mimeType")
                        or inline_data.get("mime_type")
                        or "image/png"
                    )
                    return base64.b64decode(data), str(output_mime_type)
            if part.get("text"):
                text_parts.append(str(part.get("text")))
        text = " ".join(text_parts).strip()
        raise RoomExtractionDependencyError(
            "Nano Banana point marking response did not contain an image."
            + (f" Text response: {text}" if text else "")
        )


class OllamaPointSuggestionClient:
    def __init__(self, host: str, *, timeout_seconds: int = 90):
        self.host = host.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def suggest_points(
        self,
        *,
        model: str,
        prompt: str,
        image_bytes: bytes,
        mime_type: str,
        temperature: float,
        schema: dict[str, Any] | None = None,
        num_ctx: int | None = None,
    ) -> dict[str, Any]:
        started_at = time.monotonic()
        print(f"[OllamaPointSuggestion] model={model}")
        print(
            f"[OllamaPointSuggestion] request_start timeout_seconds={self.timeout_seconds} "
            f"image_bytes={len(image_bytes)} temperature={temperature} num_ctx={num_ctx}"
        )
        print("[OllamaPointSuggestion] prompt begin")
        print(prompt)
        print("[OllamaPointSuggestion] prompt end")
        encoded = base64.b64encode(image_bytes).decode("utf-8")
        body: dict[str, Any] = {
            "model": model,
            "stream": False,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [encoded],
                }
            ],
            "options": {
                "temperature": temperature,
            },
        }
        if num_ctx is not None:
            body["options"]["num_ctx"] = num_ctx
        if schema is not None:
            body["format"] = schema

        request = urllib.request.Request(
            url=f"{self.host}/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RoomExtractionDependencyError(
                f"Ollama point suggestion request failed with HTTP {exc.code}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RoomExtractionDependencyError(
                f"Ollama point suggestion request failed: {exc.reason}"
            ) from exc

        print("[OllamaPointSuggestion] raw response begin")
        print(raw)
        print("[OllamaPointSuggestion] raw response end")
        print(
            f"[OllamaPointSuggestion] request_end elapsed_seconds={time.monotonic() - started_at:.2f}"
        )
        payload = json.loads(raw)
        text = str(payload.get("message", {}).get("content", "")).strip()
        if not text:
            raise RoomExtractionDependencyError(
                "Ollama point suggestion response did not contain JSON text."
            )
        return JsonResponseParser.parse_object(text)

    def analyze_text(
        self,
        *,
        model: str,
        prompt: str,
        image_bytes: bytes,
        mime_type: str,
        temperature: float,
        num_ctx: int | None = None,
    ) -> str:
        started_at = time.monotonic()
        print(f"[OllamaPointSuggestion] model={model}")
        print(
            f"[OllamaPointSuggestion] text_request_start timeout_seconds={self.timeout_seconds} "
            f"image_bytes={len(image_bytes)} temperature={temperature} num_ctx={num_ctx}"
        )
        print("[OllamaPointSuggestion] text_prompt begin")
        print(prompt)
        print("[OllamaPointSuggestion] text_prompt end")
        encoded = base64.b64encode(image_bytes).decode("utf-8")
        body: dict[str, Any] = {
            "model": model,
            "stream": False,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [encoded],
                }
            ],
            "options": {
                "temperature": temperature,
            },
        }
        if num_ctx is not None:
            body["options"]["num_ctx"] = num_ctx

        request = urllib.request.Request(
            url=f"{self.host}/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            raise RoomExtractionDependencyError(
                f"Ollama text analysis request failed with HTTP {exc.code}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RoomExtractionDependencyError(
                f"Ollama text analysis request failed: {exc.reason}"
            ) from exc

        print("[OllamaPointSuggestion] text_raw_response begin")
        print(raw)
        print("[OllamaPointSuggestion] text_raw_response end")
        print(
            f"[OllamaPointSuggestion] text_request_end elapsed_seconds={time.monotonic() - started_at:.2f}"
        )
        payload = json.loads(raw)
        text = str(payload.get("message", {}).get("content", "")).strip()
        if not text:
            raise RoomExtractionDependencyError(
                "Ollama text analysis response did not contain text."
            )
        return text


class OpenCvRoomExtractor:
    """Local floorplan parser for clean black-and-white architectural drawings."""

    def __init__(self, config: OpenCvRoomExtractionConfig | None = None):
        self.config = config or OpenCvRoomExtractionConfig()

    def extract(self, *, floor_id: str, image_path: Path) -> RoomExtractionResult:
        cv2, np = self._load_cv2()
        gray = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise ValueError(f"Could not read floorplan image: {image_path}")

        height, width = gray.shape[:2]
        dark = self._dark_line_mask(cv2, np, gray)
        dark = self._remove_technical_guides(cv2, np, gray, dark)
        wall_mask = self._build_wall_mask(cv2, np, dark)
        wall_mask = self._filter_wall_components(cv2, np, wall_mask)

        kernel_size = max(1, self.config.wall_dilation_px)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_size, kernel_size))
        wall_mask = cv2.dilate(wall_mask, kernel, iterations=1)
        free_space = cv2.bitwise_not(wall_mask)
        interior = self._remove_border_connected_space(cv2, np, free_space)
        rooms = self._rooms_from_components(
            cv2=cv2,
            np=np,
            floor_id=floor_id,
            interior=interior,
            image_area=width * height,
        )

        warnings = []
        if self.config.enable_ocr:
            try:
                ocr_blocks = self._read_ocr_blocks(image_path)
                rooms = self._attach_ocr(
                    cv2=cv2,
                    np=np,
                    gray=gray,
                    rooms=rooms,
                    ocr_blocks=ocr_blocks,
                )
            except RoomExtractionDependencyError as exc:
                warnings.append(str(exc))

        rooms = self._filter_room_kinds(rooms)

        if not rooms:
            warnings.append(
                "No room polygons were detected. Try a higher-resolution floorplan or manual tracing."
            )

        return RoomExtractionResult(
            floor_id=floor_id,
            image_width=width,
            image_height=height,
            rooms=tuple(rooms),
            warnings=tuple(warnings),
        )

    def _load_cv2(self):
        try:
            import cv2
            import numpy as np
        except ImportError as exc:
            raise RoomExtractionDependencyError(
                "Room extraction requires local OpenCV. Install opencv-python-headless."
            ) from exc
        return cv2, np

    def _dark_line_mask(self, cv2, np, gray):
        blurred = cv2.GaussianBlur(gray, (3, 3), 0)
        _, otsu_dark = cv2.threshold(
            blurred,
            0,
            255,
            cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU,
        )
        adaptive_dark = cv2.adaptiveThreshold(
            blurred,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV,
            31,
            3,
        )
        return cv2.bitwise_or(otsu_dark, adaptive_dark)

    def _remove_technical_guides(self, cv2, np, gray, dark):
        height, width = gray.shape[:2]
        faint_guides = cv2.threshold(gray, 238, 255, cv2.THRESH_BINARY_INV)[1]
        horizontal_kernel = cv2.getStructuringElement(
            cv2.MORPH_RECT,
            (max(10, int(width * self.config.long_line_ratio)), 1),
        )
        vertical_kernel = cv2.getStructuringElement(
            cv2.MORPH_RECT,
            (1, max(10, int(height * self.config.long_line_ratio))),
        )
        horizontal_guides = cv2.morphologyEx(faint_guides, cv2.MORPH_OPEN, horizontal_kernel)
        vertical_guides = cv2.morphologyEx(faint_guides, cv2.MORPH_OPEN, vertical_kernel)
        guide_mask = cv2.bitwise_or(horizontal_guides, vertical_guides)

        stats_count, labels, stats, _ = cv2.connectedComponentsWithStats(guide_mask, connectivity=8)
        refined_guides = np.zeros_like(guide_mask)
        for idx in range(1, stats_count):
            component_width = int(stats[idx, cv2.CC_STAT_WIDTH])
            component_height = int(stats[idx, cv2.CC_STAT_HEIGHT])
            area = int(stats[idx, cv2.CC_STAT_AREA])
            is_thin_horizontal = (
                component_width >= width * self.config.long_line_ratio
                and component_height <= self.config.thin_line_max_px
            )
            is_thin_vertical = (
                component_height >= height * self.config.long_line_ratio
                and component_width <= self.config.thin_line_max_px
            )
            if (is_thin_horizontal or is_thin_vertical) and area > 0:
                refined_guides[labels == idx] = 255

        return cv2.bitwise_and(dark, cv2.bitwise_not(refined_guides))

    def _build_wall_mask(self, cv2, np, dark):
        close_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        wall_mask = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, close_kernel, iterations=1)
        wall_mask = cv2.medianBlur(wall_mask, 3)
        return wall_mask

    def _filter_wall_components(self, cv2, np, dark):
        count, labels, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
        image_height, image_width = dark.shape[:2]
        min_span = min(image_width, image_height) * self.config.min_wall_component_span_ratio
        wall_mask = np.zeros_like(dark)

        for idx in range(1, count):
            area = int(stats[idx, cv2.CC_STAT_AREA])
            component_width = int(stats[idx, cv2.CC_STAT_WIDTH])
            component_height = int(stats[idx, cv2.CC_STAT_HEIGHT])
            if (
                area >= self.config.min_wall_component_area
                or component_width >= min_span
                or component_height >= min_span
            ):
                wall_mask[labels == idx] = 255

        return wall_mask

    def _remove_border_connected_space(self, cv2, np, free_space):
        flood = free_space.copy()
        height, width = flood.shape[:2]
        mask = np.zeros((height + 2, width + 2), dtype=np.uint8)

        for x in range(width):
            if flood[0, x] == 255:
                cv2.floodFill(flood, mask, (x, 0), 0)
            if flood[height - 1, x] == 255:
                cv2.floodFill(flood, mask, (x, height - 1), 0)
        for y in range(height):
            if flood[y, 0] == 255:
                cv2.floodFill(flood, mask, (0, y), 0)
            if flood[y, width - 1] == 255:
                cv2.floodFill(flood, mask, (width - 1, y), 0)

        return flood

    def _rooms_from_components(self, *, cv2, np, floor_id: str, interior, image_area: int) -> list[FloorRoom]:
        _ = floor_id
        count, labels, stats, _ = cv2.connectedComponentsWithStats(interior, connectivity=8)
        min_area = image_area * self.config.min_room_area_ratio
        max_area = image_area * self.config.max_room_area_ratio
        rooms_with_area: list[tuple[FloorRoom, float]] = []

        for idx in range(1, count):
            area = float(stats[idx, cv2.CC_STAT_AREA])
            if area < min_area or area > max_area:
                continue

            component = np.zeros_like(interior)
            component[labels == idx] = 255
            contours, _ = cv2.findContours(component, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if not contours:
                continue

            contour = max(contours, key=cv2.contourArea)
            perimeter = cv2.arcLength(contour, True)
            epsilon = max(2.0, perimeter * self.config.polygon_epsilon_ratio)
            polygon = cv2.approxPolyDP(contour, epsilon, True)
            points = tuple((float(point[0][0]), float(point[0][1])) for point in polygon)
            if len(points) < 3:
                continue

            rooms_with_area.append(
                (
                FloorRoom(
                    room_id=f"room_{len(rooms_with_area) + 1}",
                    label=f"Room {len(rooms_with_area) + 1}",
                    room_type="room",
                    text="",
                    polygon=points,
                    confidence=0.55,
                ),
                area,
                )
            )

        filtered_rooms = self._filter_by_area_iqr(rooms_with_area)
        return [
            FloorRoom(
                room_id=f"room_{index + 1}",
                label=room.label if not room.label.startswith("Room ") else f"Room {index + 1}",
                room_type=room.room_type,
                text=room.text,
                polygon=room.polygon,
                confidence=room.confidence,
            )
            for index, room in enumerate(filtered_rooms)
        ]

    def _filter_by_area_iqr(self, rooms_with_area: list[tuple[FloorRoom, float]]) -> list[FloorRoom]:
        if len(rooms_with_area) < 8:
            return [room for room, _ in rooms_with_area]

        sorted_areas = sorted(area for _, area in rooms_with_area)
        q1 = self._percentile(sorted_areas, self.config.lower_area_percentile)
        q3 = self._percentile(sorted_areas, self.config.upper_area_percentile)
        iqr = max(0.0, q3 - q1)
        lower_fence = max(
            min(sorted_areas),
            q1 - 1.5 * iqr,
            q1 * self.config.min_iqr_retention_ratio,
        )
        upper_fence = min(
            max(sorted_areas),
            q3 + 1.5 * iqr,
            q3 * self.config.max_iqr_retention_ratio,
        )
        return [
            room
            for room, area in rooms_with_area
            if lower_fence <= area <= upper_fence
        ]

    def _percentile(self, values: list[float], ratio: float) -> float:
        if not values:
            return 0.0
        if len(values) == 1:
            return values[0]
        position = (len(values) - 1) * ratio
        lower = int(position)
        upper = min(lower + 1, len(values) - 1)
        weight = position - lower
        return values[lower] * (1 - weight) + values[upper] * weight

    def _read_ocr_blocks(self, image_path: Path) -> list[OcrBlock]:
        paddle_error: RoomExtractionDependencyError | None = None
        try:
            return self._read_ocr_blocks_with_paddle(image_path)
        except RoomExtractionDependencyError as exc:
            paddle_error = exc

        try:
            return self._read_ocr_blocks_with_tesseract(image_path)
        except RoomExtractionDependencyError as exc:
            if paddle_error is not None:
                raise RoomExtractionDependencyError(
                    f"{paddle_error} Fallback OCR also failed: {exc}"
                ) from exc
            raise

    def _read_ocr_blocks_with_paddle(self, image_path: Path) -> list[OcrBlock]:
        try:
            os.environ.setdefault(
                "PADDLE_PDX_CACHE_HOME",
                str(Path(".paddlex").resolve()),
            )
            os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
            from paddleocr import PaddleOCR
            from PIL import Image, ImageOps
        except ImportError as exc:
            raise RoomExtractionDependencyError(
                "OCR labels prefer PaddleOCR. Install paddleocr and Pillow for better floorplan text recognition."
            ) from exc

        try:
            image = Image.open(image_path).convert("L")
            image = ImageOps.autocontrast(image)
            image = image.resize((image.width * 2, image.height * 2))
            image = image.point(lambda value: 0 if value < 220 else 255, mode="1").convert("L")
            ocr = PaddleOCR(use_angle_cls=False, lang="en", show_log=False)
            result = ocr.ocr(image_path=str(image_path), cls=False)
        except TypeError:
            try:
                import numpy as np

                image = Image.open(image_path).convert("L")
                image = ImageOps.autocontrast(image)
                image = image.resize((image.width * 2, image.height * 2))
                image = image.point(lambda value: 0 if value < 220 else 255, mode="1").convert("L")
                ocr = PaddleOCR(use_angle_cls=False, lang="en", show_log=False)
                result = ocr.ocr(np.array(image), cls=False)
            except Exception as exc:
                raise RoomExtractionDependencyError(
                    "PaddleOCR is installed but could not read the floorplan image."
                ) from exc
        except Exception as exc:
            raise RoomExtractionDependencyError(
                "PaddleOCR is installed but could not read the floorplan image."
            ) from exc

        blocks: list[OcrBlock] = []
        for page in result or []:
            for item in page or []:
                if len(item) < 2:
                    continue
                box = item[0]
                text = str(item[1][0]).strip()
                if not text:
                    continue
                xs = [float(point[0]) / 2 for point in box]
                ys = [float(point[1]) / 2 for point in box]
                blocks.append(
                    OcrBlock(
                        text=text,
                        x=min(xs),
                        y=min(ys),
                        width=max(xs) - min(xs),
                        height=max(ys) - min(ys),
                    )
                )
        return blocks

    def _read_ocr_blocks_with_tesseract(self, image_path: Path) -> list[OcrBlock]:
        try:
            import pytesseract
            from PIL import Image, ImageOps
        except ImportError as exc:
            raise RoomExtractionDependencyError(
                "OCR labels require pytesseract and Pillow. Install them, and install the Tesseract binary."
            ) from exc

        try:
            image = Image.open(image_path).convert("L")
            image = ImageOps.autocontrast(image)
            image = image.resize((image.width * 2, image.height * 2))
            image = image.point(lambda value: 0 if value < 210 else 255, mode="1")
            data = pytesseract.image_to_data(
                image,
                config="--psm 11 -c preserve_interword_spaces=1",
                output_type=pytesseract.Output.DICT,
            )
        except Exception as exc:
            raise RoomExtractionDependencyError(
                "OCR labels were skipped because Tesseract is not available or could not read the image."
            ) from exc

        blocks = []
        for idx, text in enumerate(data.get("text", [])):
            text = str(text).strip()
            if not text:
                continue
            blocks.append(
                OcrBlock(
                    text=text,
                    x=float(data["left"][idx]) / 2,
                    y=float(data["top"][idx]) / 2,
                    width=float(data["width"][idx]) / 2,
                    height=float(data["height"][idx]) / 2,
                )
            )
        return blocks

    def _attach_ocr(self, *, cv2, np, gray, rooms: list[FloorRoom], ocr_blocks: list[OcrBlock]) -> list[FloorRoom]:
        updated = []
        for room in rooms:
            contour = np.array(room.polygon, dtype=np.float32).reshape((-1, 1, 2))
            room_blocks = [
                block
                for block in ocr_blocks
                if cv2.pointPolygonTest(contour, block.center, False) >= 0
            ]
            global_text = self._normalize_ocr_text(" ".join(block.text for block in room_blocks))
            local_text = self._read_room_local_text(cv2=cv2, np=np, gray=gray, room=room)
            text = local_text or global_text
            label = self._label_from_text(text) or self._label_from_text(global_text) or room.label
            room_type = self._type_from_text(text or global_text)
            room_id = room.room_id
            if label != room.label:
                room_id = f"room_{self._safe_id(label)}"
            updated.append(
                FloorRoom(
                    room_id=room_id,
                    label=label,
                    room_type=room_type,
                    text=text,
                    polygon=room.polygon,
                    confidence=0.72 if text else room.confidence,
                )
            )
        return updated

    def _read_room_local_text(self, *, cv2, np, gray, room: FloorRoom) -> str:
        contour = np.array(room.polygon, dtype=np.int32).reshape((-1, 1, 2))
        x, y, w, h = cv2.boundingRect(contour)
        padding = self.config.room_crop_padding_px
        x0 = max(0, x - padding)
        y0 = max(0, y - padding)
        x1 = min(gray.shape[1], x + w + padding)
        y1 = min(gray.shape[0], y + h + padding)

        cropped = gray[y0:y1, x0:x1].copy()
        if cropped.size == 0:
            return ""

        mask = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
        shifted = contour.copy()
        shifted[:, :, 0] -= x0
        shifted[:, :, 1] -= y0
        cv2.fillPoly(mask, [shifted], 255)

        masked = np.full_like(cropped, 255)
        masked[mask == 255] = cropped[mask == 255]

        blocks = self._read_ocr_blocks_from_array(masked)
        filtered = [
            block.text
            for block in blocks
            if self._block_is_room_text(block, masked.shape[1], masked.shape[0])
        ]
        return self._normalize_ocr_text(" ".join(filtered))

    def _read_ocr_blocks_from_array(self, image_array) -> list[OcrBlock]:
        paddle_error: RoomExtractionDependencyError | None = None
        try:
            return self._read_ocr_blocks_with_paddle_image(image_array)
        except RoomExtractionDependencyError as exc:
            paddle_error = exc

        try:
            return self._read_ocr_blocks_with_tesseract_image(image_array)
        except RoomExtractionDependencyError as exc:
            if paddle_error is not None:
                raise RoomExtractionDependencyError(
                    f"{paddle_error} Fallback OCR also failed: {exc}"
                ) from exc
            raise

    def _read_ocr_blocks_with_paddle_image(self, image_array) -> list[OcrBlock]:
        try:
            os.environ.setdefault(
                "PADDLE_PDX_CACHE_HOME",
                str(Path(".paddlex").resolve()),
            )
            os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
            from paddleocr import PaddleOCR
            from PIL import Image, ImageOps
            import numpy as np
        except ImportError as exc:
            raise RoomExtractionDependencyError(
                "OCR labels prefer PaddleOCR. Install paddleocr and Pillow for better floorplan text recognition."
            ) from exc

        try:
            image = Image.fromarray(image_array).convert("L")
            image = ImageOps.autocontrast(image)
            image = image.resize((max(1, image.width * 3), max(1, image.height * 3)))
            image = image.point(lambda value: 0 if value < 225 else 255, mode="1").convert("L")
            ocr = PaddleOCR(use_angle_cls=False, lang="en", show_log=False)
            result = ocr.ocr(np.array(image), cls=False)
        except Exception as exc:
            raise RoomExtractionDependencyError(
                "PaddleOCR is installed but could not read the room crop."
            ) from exc

        blocks: list[OcrBlock] = []
        for page in result or []:
            for item in page or []:
                if len(item) < 2:
                    continue
                box = item[0]
                text = str(item[1][0]).strip()
                if not text:
                    continue
                xs = [float(point[0]) / 3 for point in box]
                ys = [float(point[1]) / 3 for point in box]
                blocks.append(
                    OcrBlock(
                        text=text,
                        x=min(xs),
                        y=min(ys),
                        width=max(xs) - min(xs),
                        height=max(ys) - min(ys),
                    )
                )
        return blocks

    def _read_ocr_blocks_with_tesseract_image(self, image_array) -> list[OcrBlock]:
        try:
            import pytesseract
            from PIL import Image, ImageOps
        except ImportError as exc:
            raise RoomExtractionDependencyError(
                "OCR labels require pytesseract and Pillow. Install them, and install the Tesseract binary."
            ) from exc

        try:
            image = Image.fromarray(image_array).convert("L")
            image = ImageOps.autocontrast(image)
            image = image.resize((max(1, image.width * 3), max(1, image.height * 3)))
            image = image.point(lambda value: 0 if value < 220 else 255, mode="1")
            data = pytesseract.image_to_data(
                image,
                config="--psm 11 -c preserve_interword_spaces=1",
                output_type=pytesseract.Output.DICT,
            )
        except Exception as exc:
            raise RoomExtractionDependencyError(
                "OCR labels were skipped because Tesseract could not read the room crop."
            ) from exc

        blocks = []
        for idx, text in enumerate(data.get("text", [])):
            text = str(text).strip()
            if not text:
                continue
            blocks.append(
                OcrBlock(
                    text=text,
                    x=float(data["left"][idx]) / 3,
                    y=float(data["top"][idx]) / 3,
                    width=float(data["width"][idx]) / 3,
                    height=float(data["height"][idx]) / 3,
                )
            )
        return blocks

    def _block_is_room_text(self, block: OcrBlock, width: int, height: int) -> bool:
        center_x, center_y = block.center
        if center_x < width * 0.1 or center_x > width * 0.9:
            return False
        if center_y < height * 0.1 or center_y > height * 0.9:
            return False
        return not self._looks_like_measurement(block.text)

    def _normalize_ocr_text(self, text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    def _looks_like_measurement(self, text: str) -> bool:
        normalized = text.strip().upper()
        if not normalized:
            return True
        if re.fullmatch(r"[\d'\-./]+", normalized):
            return True
        if re.fullmatch(r"\d+\s*/\s*\d+", normalized):
            return True
        if re.fullmatch(r"\d+(?:\.\d+)?\s*(?:SF|FT|IN)", normalized):
            return True
        return False

    def _label_from_text(self, text: str) -> str:
        normalized = text.upper()
        match = re.search(r"\b\d{3}[A-Z]?\d?\b", normalized)
        if match:
            return match.group(0)
        match = re.search(r"\b(?:OFFICE|CONF(?:ERENCE)?|LAB|ROOM)\s+(\d{3}[A-Z]?\d?)\b", normalized)
        if match:
            return match.group(1)
        match = re.search(r"\b(\d{3}[A-Z])\b", normalized)
        return match.group(0) if match else ""

    def _type_from_text(self, text: str) -> str:
        normalized = text.upper()
        if "OFF" in normalized:
            return "office"
        if "OFFICE" in normalized:
            return "office"
        if "CONF" in normalized:
            return "conference"
        if "RLAB" in normalized or "LAB" in normalized:
            return "lab"
        if "WORKSTATION" in normalized or "WORKSTATIONS" in normalized:
            return "open_area"
        if "RECEPTION" in normalized or "LOBBY" in normalized or "HUB" in normalized:
            return "circulation"
        if "ELEV" in normalized:
            return "elevator"
        if "STOR" in normalized:
            return "storage"
        if "STW" in normalized or "STAIR" in normalized:
            return "stair"
        if "JAN" in normalized:
            return "service"
        if "BSVC" in normalized or "U/ME" in normalized or "SHAFT" in normalized:
            return "building_service"
        return "room"

    def _safe_id(self, label: str) -> str:
        return re.sub(r"[^a-z0-9_]+", "_", label.lower()).strip("_") or "unlabeled"

    def _filter_room_kinds(self, rooms: list[FloorRoom]) -> list[FloorRoom]:
        filtered = [
            room
            for room in rooms
            if room.room_type not in {"open_area", "circulation"}
        ]
        return filtered if filtered else rooms


class OpenCvPointSuggester:
    """Suggest mapping points from narrow walkable corridor bands in a floorplan image."""

    def __init__(
        self,
        config: OpenCvPointSuggestionConfig | None = None,
        room_extractor: OpenCvRoomExtractor | None = None,
    ):
        self.config = config or OpenCvPointSuggestionConfig()
        self.room_extractor = room_extractor or OpenCvRoomExtractor()

    def suggest(self, *, floor_id: str, image_path: Path) -> PointSuggestionResult:
        cv2, np = self.room_extractor._load_cv2()
        gray = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise ValueError(f"Could not read floorplan image: {image_path}")

        height, width = gray.shape[:2]
        dark = self.room_extractor._dark_line_mask(cv2, np, gray)
        dark = self.room_extractor._remove_technical_guides(cv2, np, gray, dark)
        wall_mask = self.room_extractor._build_wall_mask(cv2, np, dark)
        wall_mask = self.room_extractor._filter_wall_components(cv2, np, wall_mask)

        kernel_size = max(1, self.config.wall_dilation_px)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_size, kernel_size))
        wall_mask = cv2.dilate(wall_mask, kernel, iterations=1)
        free_space = cv2.bitwise_not(wall_mask)
        interior = self.room_extractor._remove_border_connected_space(cv2, np, free_space)
        corridor_mask = interior.copy()
        corridor_mask = self._build_corridor_mask(
            cv2=cv2,
            np=np,
            interior=interior,
            width=width,
            height=height,
        )
        skeleton = self._skeletonize(cv2=cv2, np=np, binary_mask=corridor_mask)
        distance_map = cv2.distanceTransform(corridor_mask, cv2.DIST_L2, 3)

        points = self._points_from_skeleton(
            cv2=cv2,
            np=np,
            skeleton=skeleton,
            corridor_mask=corridor_mask,
            distance_map=distance_map,
            width=width,
            height=height,
        )

        warnings = []
        if not points:
            warnings.append("No strong corridor centerline points were found automatically.")

        return PointSuggestionResult(
            floor_id=floor_id,
            image_width=width,
            image_height=height,
            points=tuple(points),
            warnings=tuple(warnings),
        )

    def _build_corridor_mask(self, *, cv2, np, interior, width: int, height: int):
        binary = (interior > 0).astype(np.uint8)
        if not np.any(binary):
            return interior.copy()

        left, right, up, down = self._axis_run_lengths(np=np, binary=binary)
        horizontal_span = left + right - 1
        vertical_span = up + down - 1

        base_size = min(width, height)
        min_width = max(8, round(base_size * self.config.corridor_min_width_ratio))
        max_width = max(min_width + 4, round(base_size * self.config.corridor_max_width_ratio))
        min_run = max(max_width + 10, round(base_size * self.config.corridor_min_run_ratio))
        balance_tolerance = max(3, round(base_size * self.config.centerline_balance_ratio))

        horizontal_band = (
            (binary == 1)
            & (vertical_span >= min_width)
            & (vertical_span <= max_width)
            & (horizontal_span >= min_run)
            & (horizontal_span >= vertical_span * self.config.corridor_aspect_ratio)
        )
        vertical_band = (
            (binary == 1)
            & (horizontal_span >= min_width)
            & (horizontal_span <= max_width)
            & (vertical_span >= min_run)
            & (vertical_span >= horizontal_span * self.config.corridor_aspect_ratio)
        )
        horizontal_centerline = horizontal_band & (np.abs(up - down) <= balance_tolerance * 2)
        vertical_centerline = vertical_band & (np.abs(left - right) <= balance_tolerance * 2)
        junction_band = (
            (binary == 1)
            & (horizontal_span >= min_run * 0.45)
            & (vertical_span >= min_run * 0.45)
            & (np.abs(left - right) <= balance_tolerance * 2)
            & (np.abs(up - down) <= balance_tolerance * 2)
            & (np.minimum(horizontal_span, vertical_span) <= max_width * 1.8)
        )

        corridor_mask = np.zeros_like(interior)
        corridor_mask[horizontal_band | vertical_band | horizontal_centerline | vertical_centerline | junction_band] = 255

        close_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        open_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        corridor_mask = cv2.morphologyEx(corridor_mask, cv2.MORPH_CLOSE, close_kernel, iterations=1)
        corridor_mask = cv2.morphologyEx(corridor_mask, cv2.MORPH_OPEN, open_kernel, iterations=1)
        corridor_mask = self._filter_corridor_components(cv2=cv2, np=np, corridor_mask=corridor_mask)

        return corridor_mask

    def _axis_run_lengths(self, *, np, binary):
        height, width = binary.shape
        left = np.zeros((height, width), dtype=np.int32)
        right = np.zeros((height, width), dtype=np.int32)
        up = np.zeros((height, width), dtype=np.int32)
        down = np.zeros((height, width), dtype=np.int32)

        for y in range(height):
            run = 0
            for x in range(width):
                if binary[y, x]:
                    run += 1
                else:
                    run = 0
                left[y, x] = run
            run = 0
            for x in range(width - 1, -1, -1):
                if binary[y, x]:
                    run += 1
                else:
                    run = 0
                right[y, x] = run

        for x in range(width):
            run = 0
            for y in range(height):
                if binary[y, x]:
                    run += 1
                else:
                    run = 0
                up[y, x] = run
            run = 0
            for y in range(height - 1, -1, -1):
                if binary[y, x]:
                    run += 1
                else:
                    run = 0
                down[y, x] = run

        return left, right, up, down

    def _filter_corridor_components(self, *, cv2, np, corridor_mask):
        count, labels, stats, _ = cv2.connectedComponentsWithStats(corridor_mask, connectivity=8)
        min_area = corridor_mask.shape[0] * corridor_mask.shape[1] * self.config.min_corridor_component_area_ratio
        filtered = np.zeros_like(corridor_mask)
        for idx in range(1, count):
            area = float(stats[idx, cv2.CC_STAT_AREA])
            if area >= min_area:
                filtered[labels == idx] = 255
        return filtered

    def _skeletonize(self, *, cv2, np, binary_mask):
        working = binary_mask.copy()
        skeleton = np.zeros_like(working)
        element = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
        while cv2.countNonZero(working) > 0:
            opened = cv2.morphologyEx(working, cv2.MORPH_OPEN, element)
            residue = cv2.subtract(working, opened)
            skeleton = cv2.bitwise_or(skeleton, residue)
            working = cv2.erode(working, element)
        return skeleton

    def _points_from_skeleton(
        self,
        *,
        cv2,
        np,
        skeleton,
        corridor_mask,
        distance_map,
        width: int,
        height: int,
    ) -> list[SuggestedPoint]:
        stride = max(6, round(min(width, height) / 80))
        interval_spacing = max(20, round(min(width, height) * self.config.interval_spacing_ratio))
        min_spacing = max(18, round(min(width, height) * self.config.min_point_spacing_ratio))
        border_margin = max(8, round(min(width, height) * self.config.border_margin_ratio))
        candidates: list[tuple[str, float, float, float]] = []

        for y in range(1, height - 1, stride):
            for x in range(1, width - 1, stride):
                if skeleton[y, x] == 0:
                    continue
                if (
                    x < border_margin
                    or y < border_margin
                    or x > width - border_margin
                    or y > height - border_margin
                ):
                    continue
                neighborhood = skeleton[y - 1 : y + 2, x - 1 : x + 2]
                neighbors = int(np.count_nonzero(neighborhood)) - 1
                clearance = float(distance_map[y, x])
                if clearance <= 1.5:
                    continue

                kind = None
                score = clearance * 10
                if neighbors >= 3:
                    kind = "junction"
                    score += 30
                elif neighbors == 1:
                    if clearance < min_spacing * self.config.endpoint_clearance_ratio:
                        continue
                    kind = "endpoint"
                    score += 18
                else:
                    is_local_peak = self._is_local_peak(distance_map=distance_map, x=x, y=y, radius=max(4, stride))
                    if is_local_peak:
                        kind = "corridor"
                        score += 8

                if kind is not None:
                    centered = self._snap_to_corridor_center(
                        cv2=cv2,
                        np=np,
                        corridor_mask=corridor_mask,
                        x=x,
                        y=y,
                        radius=max(6, stride),
                    )
                    candidates.append((kind, centered[0], centered[1], score))

        candidates.sort(key=lambda item: item[3], reverse=True)
        kept: list[tuple[str, float, float, float]] = []
        for candidate in candidates:
            if any(
                ((existing[1] - candidate[1]) ** 2 + (existing[2] - candidate[2]) ** 2) ** 0.5 < min_spacing
                for existing in kept
            ):
                continue
            kept.append(candidate)
            if len(kept) >= self.config.max_points:
                break

        interval_candidates = self._sample_interval_points(
            cv2=cv2,
            np=np,
            skeleton=skeleton,
            corridor_mask=corridor_mask,
            distance_map=distance_map,
            spacing=interval_spacing,
            border_margin=border_margin,
        )
        for candidate in interval_candidates:
            if len(kept) >= self.config.max_points:
                break
            if any(
                ((existing[1] - candidate[1]) ** 2 + (existing[2] - candidate[2]) ** 2) ** 0.5 < min_spacing * 1.15
                for existing in kept
            ):
                continue
            kept.append(candidate)

        return [
            SuggestedPoint(
                point_id=f"suggested_point_{index + 1}",
                x=(x / width) * 100,
                y=(y / height) * 100,
                kind=kind,
                score=score,
            )
            for index, (kind, x, y, score) in enumerate(kept)
        ]

    def _is_local_peak(self, *, distance_map, x: int, y: int, radius: int) -> bool:
        value = float(distance_map[y, x])
        for offset_y in range(-radius, radius + 1):
            sample_y = y + offset_y
            if sample_y < 0 or sample_y >= distance_map.shape[0]:
                continue
            for offset_x in range(-radius, radius + 1):
                sample_x = x + offset_x
                if sample_x < 0 or sample_x >= distance_map.shape[1] or (sample_x == x and sample_y == y):
                    continue
                if float(distance_map[sample_y, sample_x]) > value:
                    return False
        return True

    def _snap_to_corridor_center(self, *, cv2, np, corridor_mask, x: int, y: int, radius: int) -> tuple[float, float]:
        best = (float(x), float(y), -1.0)
        for offset_y in range(-radius, radius + 1):
            sample_y = y + offset_y
            if sample_y < 0 or sample_y >= corridor_mask.shape[0]:
                continue
            for offset_x in range(-radius, radius + 1):
                sample_x = x + offset_x
                if sample_x < 0 or sample_x >= corridor_mask.shape[1] or corridor_mask[sample_y, sample_x] == 0:
                    continue
                score = (
                    distanceToBlockedArray(corridor_mask, sample_x, sample_y, -1, 0)
                    + distanceToBlockedArray(corridor_mask, sample_x, sample_y, 1, 0)
                    + distanceToBlockedArray(corridor_mask, sample_x, sample_y, 0, -1)
                    + distanceToBlockedArray(corridor_mask, sample_x, sample_y, 0, 1)
                )
                if score > best[2]:
                    best = (float(sample_x), float(sample_y), float(score))
        return (best[0], best[1])

    def _sample_interval_points(
        self,
        *,
        cv2,
        np,
        skeleton,
        corridor_mask,
        distance_map,
        spacing: int,
        border_margin: int,
    ) -> list[tuple[str, float, float, float]]:
        height, width = skeleton.shape[:2]
        points = cv2.findNonZero(skeleton)
        if points is None:
            return []

        bucket_winners: dict[tuple[int, int], tuple[int, int, float]] = {}
        for point in points.reshape(-1, 2):
            x = int(point[0])
            y = int(point[1])
            if (
                x < border_margin
                or y < border_margin
                or x >= width - border_margin
                or y >= height - border_margin
            ):
                continue
            clearance = float(distance_map[y, x])
            if clearance <= 1.5:
                continue
            bucket = (x // spacing, y // spacing)
            existing = bucket_winners.get(bucket)
            if existing is None or clearance > existing[2]:
                bucket_winners[bucket] = (x, y, clearance)

        samples: list[tuple[str, float, float, float]] = []
        snap_radius = max(6, spacing // 3)
        for x, y, clearance in bucket_winners.values():
            centered = self._snap_to_corridor_center(
                cv2=cv2,
                np=np,
                corridor_mask=corridor_mask,
                x=x,
                y=y,
                radius=snap_radius,
            )
            samples.append(("corridor", centered[0], centered[1], clearance * 7))

        samples.sort(key=lambda item: item[3], reverse=True)
        return samples


class TorchscriptFloorplanSegmentationPredictor:
    """Runs a local TorchScript floorplan segmentation model from disk."""

    def __init__(self, config: LocalModelPointSuggestionConfig):
        self.config = config
        self._model = None

    def predict(self, *, image_path: Path) -> SegmentationPrediction:
        cv2, np, torch = self._load_dependencies()
        model_path = self.config.model_path
        if model_path is None or not model_path.exists():
            raise RoomExtractionDependencyError(
                "No local floorplan segmentation model was found on disk."
            )

        gray = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise ValueError(f"Could not read floorplan image: {image_path}")

        height, width = gray.shape[:2]
        resized = cv2.resize(
            gray,
            (self.config.input_image_size, self.config.input_image_size),
            interpolation=cv2.INTER_AREA,
        )
        tensor = torch.from_numpy(resized.astype("float32") / 255.0).unsqueeze(0).unsqueeze(0)

        model = self._load_model(torch)
        with torch.no_grad():
            raw_output = model(tensor)

        corridor_scores = self._corridor_scores_from_output(torch=torch, output=raw_output)
        if corridor_scores is None:
            raise RoomExtractionDependencyError(
                "The local floorplan segmentation model output could not be interpreted."
            )

        corridor_scores = corridor_scores.squeeze().detach().cpu().numpy()
        corridor_scores = cv2.resize(
            corridor_scores,
            (width, height),
            interpolation=cv2.INTER_LINEAR,
        )
        corridor_mask = np.zeros((height, width), dtype=np.uint8)
        corridor_mask[corridor_scores >= self.config.segmentation_threshold] = 255
        return SegmentationPrediction(corridor_mask=corridor_mask)

    def _load_dependencies(self):
        try:
            import cv2
            import numpy as np
            import torch
        except ImportError as exc:
            raise RoomExtractionDependencyError(
                "Local model point suggestion requires torch and opencv-python-headless."
            ) from exc
        return cv2, np, torch

    def _load_model(self, torch):
        if self._model is None:
            model_path = self.config.model_path
            if model_path is None:
                raise RoomExtractionDependencyError(
                    "No local floorplan segmentation model was configured."
                )
            self._model = torch.jit.load(str(model_path), map_location="cpu")
            self._model.eval()
        return self._model

    def _corridor_scores_from_output(self, *, torch, output):
        if isinstance(output, dict):
            if "corridor" in output:
                return self._normalize_channel_tensor(torch, output["corridor"])
            if "logits" in output:
                return self._corridor_scores_from_output(torch=torch, output=output["logits"])
            if "mask" in output:
                return self._corridor_scores_from_output(torch=torch, output=output["mask"])
            return None

        if not hasattr(output, "dim"):
            return None

        tensor = output
        if tensor.dim() == 2:
            return tensor.unsqueeze(0).unsqueeze(0)
        if tensor.dim() == 3:
            tensor = tensor.unsqueeze(0)
        if tensor.dim() != 4:
            return None

        if tensor.shape[1] == 1:
            return torch.sigmoid(tensor)

        probabilities = torch.softmax(tensor, dim=1)
        corridor_index = min(
            self.config.corridor_channel_index,
            probabilities.shape[1] - 1,
        )
        return probabilities[:, corridor_index : corridor_index + 1, :, :]

    def _normalize_channel_tensor(self, torch, tensor):
        if hasattr(tensor, "dim"):
            if tensor.dim() == 2:
                return tensor.unsqueeze(0).unsqueeze(0)
            if tensor.dim() == 3:
                return tensor.unsqueeze(0)
            if tensor.dim() == 4:
                return tensor
        return None


class GeminiPointSuggester:
    """Suggests navigation points from a floorplan image using Gemini vision."""

    def __init__(
        self,
        *,
        client: PointSuggestionVisionClient,
        config: GeminiPointSuggestionConfig | None = None,
        prompt_path: Path | None = None,
        fallback_suggester: PointSuggester | None = None,
    ):
        self.client = client
        self.config = config or GeminiPointSuggestionConfig()
        self.prompt_path = prompt_path or Path("app/domain/floor/prompts/point_suggestion_prompt.txt")
        self.fallback_suggester = fallback_suggester

    def suggest(self, *, floor_id: str, image_path: Path) -> PointSuggestionResult:
        started_at = time.monotonic()
        print(f"[PointSuggestion] start provider={self._provider_label()} floor_id={floor_id} image_path={image_path}")
        room_extractor = OpenCvRoomExtractor()
        cv2, np = room_extractor._load_cv2()
        image = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise ValueError(f"Could not read floorplan image: {image_path}")
        height, width = image.shape[:2]
        print(f"[PointSuggestion] image_loaded width={width} height={height}")
        heuristic = OpenCvPointSuggester()
        phase_started_at = time.monotonic()
        corridor_mask = self._build_corridor_mask(
            cv2=cv2,
            np=np,
            room_extractor=room_extractor,
            heuristic=heuristic,
            image=image,
            width=width,
            height=height,
        )
        print(
            f"[PointSuggestion] corridor_mask_ready elapsed_seconds={time.monotonic() - phase_started_at:.2f}"
        )
        phase_started_at = time.monotonic()
        distance_map = cv2.distanceTransform(corridor_mask, cv2.DIST_L2, 3)
        candidates = self._build_candidate_points(
            cv2=cv2,
            np=np,
            heuristic=heuristic,
            corridor_mask=corridor_mask,
            distance_map=distance_map,
            width=width,
            height=height,
        )
        print(
            f"[PointSuggestion] candidates_ready count={len(candidates)} "
            f"elapsed_seconds={time.monotonic() - phase_started_at:.2f}"
        )
        mime_type = "image/png"
        prompt = self._build_prompt(image_path=image_path, candidate_count=len(candidates))
        phase_started_at = time.monotonic()
        image_bytes, mime_type = self._candidate_overlay_image_bytes(
            image_path=image_path,
            candidates=candidates,
        )
        print(
            f"[PointSuggestion] overlay_ready bytes={len(image_bytes)} mime_type={mime_type} "
            f"elapsed_seconds={time.monotonic() - phase_started_at:.2f}"
        )

        try:
            phase_started_at = time.monotonic()
            payload = self.client.suggest_points(
                model=self.config.model,
                prompt=prompt,
                image_bytes=image_bytes,
                mime_type=mime_type,
                temperature=self.config.temperature,
                schema=self._selection_schema(),
                num_ctx=None,
            )
            print(
                f"[PointSuggestion] model_payload_received elapsed_seconds={time.monotonic() - phase_started_at:.2f}"
            )
            phase_started_at = time.monotonic()
            return self._result_from_payload(
                floor_id=floor_id,
                image_path=image_path,
                payload=payload,
                candidates=candidates,
                corridor_mask=corridor_mask,
                distance_map=distance_map,
                heuristic=heuristic,
                width=width,
                height=height,
            )
        except Exception as exc:
            if self.fallback_suggester is None:
                raise
            fallback = self.fallback_suggester.suggest(floor_id=floor_id, image_path=image_path)
            return PointSuggestionResult(
                floor_id=fallback.floor_id,
                image_width=fallback.image_width,
                image_height=fallback.image_height,
                points=fallback.points,
                warnings=(
                    f"{self._provider_label()} point suggestion failed ({exc}); using heuristic point suggestions.",
                *fallback.warnings,
            ),
        )
        finally:
            print(f"[PointSuggestion] end provider={self._provider_label()} elapsed_seconds={time.monotonic() - started_at:.2f}")

    def _provider_label(self) -> str:
        return "Gemini"

    def _should_add_fill_points(self) -> bool:
        return True

    def _minimum_spacing(self, *, width: int, height: int) -> int:
        return max(20, round(min(width, height) * 0.08))

    def _selection_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "selections": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "integer"},
                            "kind": {"type": "string"},
                            "confidence": {"type": "number"},
                            "reason": {"type": "string"},
                            "move_direction": {"type": "string"},
                            "move_amount": {"type": "string"},
                        },
                        "required": [
                            "id",
                            "kind",
                            "confidence",
                            "reason",
                            "move_direction",
                            "move_amount",
                        ],
                    },
                },
                "warnings": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
            "required": ["selections", "warnings"],
        }

    def _build_prompt(self, *, image_path: Path, candidate_count: int) -> str:
        base_prompt = self.prompt_path.read_text(encoding="utf-8").strip()
        return (
            f"{base_prompt}\n\n"
            f"Image filename: {image_path.name}\n"
            f"Candidate points visible in image: {candidate_count}\n"
            f"Valid candidate IDs: integers from 1 to {candidate_count} only\n"
            f"Requested minimum selected points: {self.config.min_points}\n"
            f"Requested maximum selected points: {self.config.max_points}\n"
        )

    def _build_refine_prompt(
        self,
        *,
        image_path: Path,
        candidate_count: int,
        previous_payload: dict[str, Any],
        pass_index: int,
    ) -> str:
        selections = previous_payload.get("selections", [])
        lines = []
        for selection in selections:
            try:
                point_id = int(selection.get("id", 0))
            except (TypeError, ValueError):
                continue
            lines.append(
                f'- id {point_id}: kind={selection.get("kind", "unknown")}, '
                f'confidence={selection.get("confidence", 0)}, '
                f'move_direction={selection.get("move_direction", "none")}, '
                f'move_amount={selection.get("move_amount", "none")}, '
                f'reason="{selection.get("reason", "")}"'
            )
        prior = "\n".join(lines) if lines else "- none"
        return (
            "You are reviewing a previous candidate selection pass for indoor navigation points.\n\n"
            "Use the same candidate IDs visible in the image. Revise the prior selection to keep only the strongest "
            "navigation decision points. Remove weak picks, keep good picks, and add any obviously missing candidate IDs "
            "that represent real junctions, major turns, meaningful dead ends, or lobby decision points.\n\n"
            "Do not invent IDs. Do not output coordinates. Keep movement adjustments small.\n\n"
            f"Image filename: {image_path.name}\n"
            f"Candidate points visible in image: {candidate_count}\n"
            f"Valid candidate IDs: integers from 1 to {candidate_count} only\n"
            f"Refinement pass: {pass_index}\n"
            f"Requested minimum selected points: {self.config.min_points}\n"
            f"Requested maximum selected points: {self.config.max_points}\n\n"
            "Previous selections:\n"
            f"{prior}\n\n"
            "Return only JSON using the same schema as before."
        )

    def _candidate_overlay_image_bytes(
        self,
        *,
        image_path: Path,
        candidates: list[SuggestedPoint],
    ) -> tuple[bytes, str]:
        room_extractor = OpenCvRoomExtractor()
        try:
            cv2, np = room_extractor._load_cv2()
        except RoomExtractionDependencyError:
            return image_path.read_bytes(), "image/png"

        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None:
            return image_path.read_bytes(), "image/png"

        height, width = image.shape[:2]
        overlay = image.copy()
        for index, candidate in enumerate(candidates, start=1):
            x = int(round((candidate.x / 100.0) * width))
            y = int(round((candidate.y / 100.0) * height))
            cv2.circle(overlay, (x, y), 10, (76, 94, 224), -1)
            cv2.circle(overlay, (x, y), 14, (255, 255, 255), 2)
            cv2.putText(
                overlay,
                str(index),
                (x + 10, y - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (50, 60, 120),
                2,
                cv2.LINE_AA,
            )

        success, encoded = cv2.imencode(".png", overlay)
        if not success:
            return image_path.read_bytes(), "image/png"
        return encoded.tobytes(), "image/png"

    def _result_from_payload(
        self,
        *,
        floor_id: str,
        image_path: Path,
        payload: dict[str, Any],
        candidates: list[SuggestedPoint],
        corridor_mask,
        distance_map,
        heuristic,
        width: int,
        height: int,
    ) -> PointSuggestionResult:
        started_at = time.monotonic()
        cv2, np = OpenCvRoomExtractor()._load_cv2()

        selections = payload.get("selections", [])
        warnings = [str(item) for item in payload.get("warnings", [])]
        normalized_points: list[SuggestedPoint] = []
        rejected_points = 0
        for selection in selections:
            try:
                candidate_index = int(selection.get("id", 0)) - 1
                confidence = max(0.0, min(1.0, float(selection.get("confidence", 0.0))))
            except (TypeError, ValueError):
                continue
            if candidate_index < 0 or candidate_index >= len(candidates):
                rejected_points += 1
                continue
            candidate = candidates[candidate_index]
            x, y = candidate.x, candidate.y
            x, y = self._apply_selection_adjustment(
                x_percent=x,
                y_percent=y,
                move_direction=str(selection.get("move_direction", "none")).strip().lower(),
                move_amount=str(selection.get("move_amount", "none")).strip().lower(),
                width=width,
                height=height,
            )
            snapped = self._snap_percent_point_to_corridor(
                cv2=cv2,
                np=np,
                heuristic=heuristic,
                corridor_mask=corridor_mask,
                distance_map=distance_map,
                x_percent=x,
                y_percent=y,
                width=width,
                height=height,
            )
            if snapped is None:
                rejected_points += 1
                continue
            normalized_points.append(
                SuggestedPoint(
                    point_id=f"suggested_point_{candidate_index + 1}",
                    x=snapped[0],
                    y=snapped[1],
                    kind=str(selection.get("kind", candidate.kind)).strip().lower() or candidate.kind,
                    score=confidence * 100.0 + snapped[2],
                )
                )

        print(
            f"[PointSuggestion] payload_normalized selected={len(selections)} accepted={len(normalized_points)} "
            f"rejected={rejected_points}"
        )
        normalized_points = self._prune_nearby_points(
            points=normalized_points,
            width=width,
            height=height,
            minimum_spacing=self._minimum_spacing(width=width, height=height),
        )
        print(f"[PointSuggestion] points_after_prune count={len(normalized_points)}")
        fill_points: list[SuggestedPoint] = []
        if self._should_add_fill_points():
            fill_points = self._fill_long_corridors(
                cv2=cv2,
                np=np,
                heuristic=heuristic,
                corridor_mask=corridor_mask,
                distance_map=distance_map,
                anchors=normalized_points,
                width=width,
                height=height,
            )
        print(f"[PointSuggestion] fill_points_generated count={len(fill_points)}")
        normalized_points = self._prune_nearby_points(
            points=[*normalized_points, *fill_points],
            width=width,
            height=height,
            minimum_spacing=self._minimum_spacing(width=width, height=height),
        )[: self.config.max_points]
        normalized_points.sort(key=lambda point: point.score, reverse=True)
        if rejected_points:
            warnings.append(
                f"Filtered out {rejected_points} {self._provider_label()} suggestions that did not land on strong corridor geometry."
            )
        if len(normalized_points) < self.config.min_points:
            warnings.append(
                f"{self._provider_label()} returned only {len(normalized_points)} points; results may need manual additions."
            )

        result = PointSuggestionResult(
            floor_id=floor_id,
            image_width=width,
            image_height=height,
            points=tuple(normalized_points),
            warnings=tuple(warnings),
        )
        print(f"[PointSuggestion] result_ready elapsed_seconds={time.monotonic() - started_at:.2f}")
        return result

    def _build_candidate_points(
        self,
        *,
        cv2,
        np,
        heuristic,
        corridor_mask,
        distance_map,
        width: int,
        height: int,
    ) -> list[SuggestedPoint]:
        candidate_heuristic = OpenCvPointSuggester(
            OpenCvPointSuggestionConfig(
                max_points=30,
                min_point_spacing_ratio=0.045,
                interval_spacing_ratio=0.08,
                corridor_min_run_ratio=0.04,
            )
        )
        skeleton = candidate_heuristic._skeletonize(cv2=cv2, np=np, binary_mask=corridor_mask)
        candidates = candidate_heuristic._points_from_skeleton(
            cv2=cv2,
            np=np,
            skeleton=skeleton,
            corridor_mask=corridor_mask,
            distance_map=distance_map,
            width=width,
            height=height,
        )
        return sorted(candidates, key=lambda point: point.score, reverse=True)[:18]

    def _apply_selection_adjustment(
        self,
        *,
        x_percent: float,
        y_percent: float,
        move_direction: str,
        move_amount: str,
        width: int,
        height: int,
    ) -> tuple[float, float]:
        step_lookup = {"none": 0.0, "slight": 1.5, "medium": 3.0}
        step = step_lookup.get(move_amount, 0.0)
        dx = 0.0
        dy = 0.0
        if "left" in move_direction:
            dx -= step
        if "right" in move_direction:
            dx += step
        if move_direction.startswith("up") or move_direction == "up":
            dy -= step
        if "down" in move_direction:
            dy += step
        return (
            max(0.0, min(100.0, x_percent + dx)),
            max(0.0, min(100.0, y_percent + dy)),
        )

    def _build_corridor_mask(self, *, cv2, np, room_extractor, heuristic, image, width: int, height: int):
        dark = room_extractor._dark_line_mask(cv2, np, image)
        dark = room_extractor._remove_technical_guides(cv2, np, image, dark)
        wall_mask = room_extractor._build_wall_mask(cv2, np, dark)
        wall_mask = room_extractor._filter_wall_components(cv2, np, wall_mask)
        kernel_size = max(1, heuristic.config.wall_dilation_px)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_size, kernel_size))
        wall_mask = cv2.dilate(wall_mask, kernel, iterations=1)
        free_space = cv2.bitwise_not(wall_mask)
        interior = room_extractor._remove_border_connected_space(cv2, np, free_space)
        return heuristic._build_corridor_mask(
            cv2=cv2,
            np=np,
            interior=interior,
            width=width,
            height=height,
        )

    def _snap_percent_point_to_corridor(
        self,
        *,
        cv2,
        np,
        heuristic,
        corridor_mask,
        distance_map,
        x_percent: float,
        y_percent: float,
        width: int,
        height: int,
    ) -> tuple[float, float, float] | None:
        x_px = int(round((x_percent / 100.0) * width))
        y_px = int(round((y_percent / 100.0) * height))
        search_radius = max(14, round(min(width, height) * 0.035))
        best: tuple[int, int, float] | None = None
        for offset_y in range(-search_radius, search_radius + 1):
            sample_y = y_px + offset_y
            if sample_y < 0 or sample_y >= height:
                continue
            for offset_x in range(-search_radius, search_radius + 1):
                sample_x = x_px + offset_x
                if sample_x < 0 or sample_x >= width or corridor_mask[sample_y, sample_x] == 0:
                    continue
                clearance = float(distance_map[sample_y, sample_x])
                if clearance <= 1.5:
                    continue
                distance_penalty = ((sample_x - x_px) ** 2 + (sample_y - y_px) ** 2) ** 0.5
                score = clearance * 8 - distance_penalty
                if best is None or score > best[2]:
                    best = (sample_x, sample_y, score)
        if best is None:
            return None
        snapped = heuristic._snap_to_corridor_center(
            cv2=cv2,
            np=np,
            corridor_mask=corridor_mask,
            x=best[0],
            y=best[1],
            radius=max(6, search_radius // 2),
        )
        clearance_bonus = float(distance_map[int(round(snapped[1])), int(round(snapped[0]))]) * 4
        return ((snapped[0] / width) * 100.0, (snapped[1] / height) * 100.0, clearance_bonus)

    def _prune_nearby_points(
        self,
        *,
        points: list[SuggestedPoint],
        width: int,
        height: int,
        minimum_spacing: int,
    ) -> list[SuggestedPoint]:
        kept: list[SuggestedPoint] = []
        for point in sorted(points, key=lambda item: item.score, reverse=True):
            px = (point.x / 100.0) * width
            py = (point.y / 100.0) * height
            too_close = False
            for existing in kept:
                ex = (existing.x / 100.0) * width
                ey = (existing.y / 100.0) * height
                if ((ex - px) ** 2 + (ey - py) ** 2) ** 0.5 < minimum_spacing:
                    too_close = True
                    break
            if not too_close:
                kept.append(point)
        return kept

    def _fill_long_corridors(
        self,
        *,
        cv2,
        np,
        heuristic,
        corridor_mask,
        distance_map,
        anchors: list[SuggestedPoint],
        width: int,
        height: int,
    ) -> list[SuggestedPoint]:
        if len(anchors) < 2:
            return []

        min_dimension = min(width, height)
        min_fill_distance = max(80, round(min_dimension * 0.18))
        second_fill_distance = max(150, round(min_dimension * 0.32))
        max_offset_ratio = 0.12
        fill_points: list[SuggestedPoint] = []

        def pixel(point: SuggestedPoint) -> tuple[float, float]:
            return ((point.x / 100.0) * width, (point.y / 100.0) * height)

        sorted_pairs: list[tuple[float, SuggestedPoint, SuggestedPoint]] = []
        for index, left in enumerate(anchors):
            left_x, left_y = pixel(left)
            for right in anchors[index + 1 :]:
                right_x, right_y = pixel(right)
                dx = right_x - left_x
                dy = right_y - left_y
                distance = (dx * dx + dy * dy) ** 0.5
                if distance < min_fill_distance:
                    continue
                axis_offset = min(abs(dx), abs(dy))
                if axis_offset / max(distance, 1) > max_offset_ratio:
                    continue
                if not self._segment_stays_in_corridor(
                    corridor_mask=corridor_mask,
                    start=(left_x, left_y),
                    end=(right_x, right_y),
                ):
                    continue
                sorted_pairs.append((distance, left, right))

        sorted_pairs.sort(key=lambda item: item[0], reverse=True)
        used_pairs: set[tuple[str, str]] = set()
        for distance, left, right in sorted_pairs:
            pair_key = tuple(sorted((left.point_id, right.point_id)))
            if pair_key in used_pairs:
                continue
            used_pairs.add(pair_key)
            count = 2 if distance >= second_fill_distance else 1
            for step in range(1, count + 1):
                t = step / (count + 1)
                left_x, left_y = pixel(left)
                right_x, right_y = pixel(right)
                target_x = left_x + (right_x - left_x) * t
                target_y = left_y + (right_y - left_y) * t
                snapped = self._snap_percent_point_to_corridor(
                    cv2=cv2,
                    np=np,
                    heuristic=heuristic,
                    corridor_mask=corridor_mask,
                    distance_map=distance_map,
                    x_percent=(target_x / width) * 100.0,
                    y_percent=(target_y / height) * 100.0,
                    width=width,
                    height=height,
                )
                if snapped is None:
                    continue
                fill_points.append(
                    SuggestedPoint(
                        point_id=f"fill_{left.point_id}_{right.point_id}_{step}",
                        x=snapped[0],
                        y=snapped[1],
                        kind="corridor",
                        score=35.0 + snapped[2],
                    )
                )
        return fill_points

    def _segment_stays_in_corridor(
        self,
        *,
        corridor_mask,
        start: tuple[float, float],
        end: tuple[float, float],
    ) -> bool:
        length = max(((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5, 1.0)
        samples = max(10, int(length / 8))
        inside = 0
        for index in range(samples + 1):
            t = index / samples
            x = int(round(start[0] + (end[0] - start[0]) * t))
            y = int(round(start[1] + (end[1] - start[1]) * t))
            y = max(0, min(corridor_mask.shape[0] - 1, y))
            x = max(0, min(corridor_mask.shape[1] - 1, x))
            if corridor_mask[y, x] > 0:
                inside += 1
        return inside / (samples + 1) >= 0.88


class NanoBananaPointSuggester:
    """Suggests navigation points by asking Gemini Flash Image to mark the floorplan."""

    def __init__(
        self,
        *,
        client: Any,
        config: NanoBananaPointSuggestionConfig | None = None,
        fallback_suggester: PointSuggester | None = None,
    ):
        self.client = client
        self.config = config or NanoBananaPointSuggestionConfig()
        self.fallback_suggester = fallback_suggester

    def suggest(self, *, floor_id: str, image_path: Path) -> PointSuggestionResult:
        started_at = time.monotonic()
        print(
            f"[PointSuggestion] start provider=NanoBanana floor_id={floor_id} "
            f"image_path={image_path}"
        )
        try:
            cv2, np = OpenCvRoomExtractor()._load_cv2()
            original = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
            if original is None:
                raise ValueError(f"Could not read floorplan image: {image_path}")
            height, width = original.shape[:2]
            image_bytes = image_path.read_bytes()
            mime_type = mimetypes.guess_type(str(image_path))[0] or "image/png"
            marked_bytes, marked_mime_type = self.client.mark_points(
                model=self.config.model,
                prompt=self._build_marking_prompt(image_path=image_path),
                image_bytes=image_bytes,
                mime_type=mime_type,
                temperature=self.config.temperature,
            )
            debug_path = self._save_marked_debug_image(
                image_path=image_path,
                marked_bytes=marked_bytes,
                marked_mime_type=marked_mime_type,
            )
            points = self._points_from_marked_image(
                cv2=cv2,
                np=np,
                original=original,
                marked_bytes=marked_bytes,
            )
            warnings = [
                "Nano Banana point suggestions are extracted from generated visual markers; review before saving."
            ]
            if marked_mime_type:
                warnings.append(f"Nano Banana returned {marked_mime_type}.")
            if debug_path is not None:
                warnings.append(f"Nano Banana marked image saved to {debug_path}.")
            if len(points) < self.config.min_points:
                warnings.append(
                    f"Nano Banana returned only {len(points)} points; add missing junctions manually."
                )
            result = PointSuggestionResult(
                floor_id=floor_id,
                image_width=width,
                image_height=height,
                points=tuple(points),
                warnings=tuple(warnings),
            )
            print(
                f"[PointSuggestion] end provider=NanoBanana points={len(result.points)} "
                f"elapsed_seconds={time.monotonic() - started_at:.2f}"
            )
            return result
        except Exception as exc:
            if self.fallback_suggester is None:
                raise
            fallback = self.fallback_suggester.suggest(floor_id=floor_id, image_path=image_path)
            return PointSuggestionResult(
                floor_id=fallback.floor_id,
                image_width=fallback.image_width,
                image_height=fallback.image_height,
                points=fallback.points,
                warnings=(
                    f"Nano Banana point suggestion failed ({exc}); using heuristic point suggestions.",
                    *fallback.warnings,
                ),
            )

    def _build_marking_prompt(self, *, image_path: Path) -> str:
        return (
            "Edit this floorplan image by adding navigation graph points.\n"
            "Keep the floorplan geometry, scale, crop, and orientation unchanged.\n"
            "Add one small solid bright magenta dot (#ff00ff) only at each true public hallway/corridor "
            "intersection or junction.\n"
            "A valid point is in open walkable corridor space, centered where corridor centerlines meet and "
            "a person can choose between corridor branches.\n"
            "Do not mark room doors, door thresholds, room entrances, room centers, offices, labs, stairs, "
            "elevators, restrooms, closets, shafts, labels, walls, columns, furniture, fixtures, dead ends, "
            "straight corridor segments, or simple bends.\n"
            "Do not draw paths, dashed lines, polygons, labels, numbers, arrows, or evenly spaced dots.\n"
            "Use as many dots as there are real corridor junctions, and no extra dots.\n"
            "Return the edited image only."
        )

    def _save_marked_debug_image(
        self,
        *,
        image_path: Path,
        marked_bytes: bytes,
        marked_mime_type: str,
    ) -> Path | None:
        suffix = mimetypes.guess_extension(marked_mime_type) or ".png"
        if suffix == ".jpe":
            suffix = ".jpg"
        debug_dir = image_path.parent / "debug_point_suggestion"
        debug_dir.mkdir(parents=True, exist_ok=True)
        debug_path = debug_dir / f"nano_banana_marked{suffix}"
        debug_path.write_bytes(marked_bytes)
        return debug_path

    def _points_from_marked_image(
        self,
        *,
        cv2,
        np,
        original,
        marked_bytes: bytes,
    ) -> list[SuggestedPoint]:
        encoded = np.frombuffer(marked_bytes, dtype=np.uint8)
        marked = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        if marked is None:
            raise RoomExtractionDependencyError("Could not decode Nano Banana marked image.")

        marked_height, marked_width = marked.shape[:2]
        original_for_diff = original
        if original_for_diff.shape[:2] != marked.shape[:2]:
            original_for_diff = cv2.resize(original_for_diff, (marked_width, marked_height))

        marker_mask = self._marker_mask(cv2=cv2, np=np, image=marked)
        original_marker_mask = self._marker_mask(cv2=cv2, np=np, image=original_for_diff)
        new_marker_mask = cv2.bitwise_and(marker_mask, cv2.bitwise_not(original_marker_mask))

        kernel_size = max(3, round(min(marked_width, marked_height) * 0.002))
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
        new_marker_mask = cv2.morphologyEx(new_marker_mask, cv2.MORPH_OPEN, kernel)
        new_marker_mask = cv2.morphologyEx(new_marker_mask, cv2.MORPH_CLOSE, kernel)

        contours, _ = cv2.findContours(new_marker_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        min_area = max(12.0, marked_width * marked_height * 0.000006)
        max_area = max(200.0, marked_width * marked_height * 0.004)
        raw_points: list[SuggestedPoint] = []
        for index, contour in enumerate(contours, start=1):
            area = float(cv2.contourArea(contour))
            if area < min_area or area > max_area:
                continue
            moments = cv2.moments(contour)
            if not moments.get("m00"):
                continue
            center_x = float(moments["m10"] / moments["m00"])
            center_y = float(moments["m01"] / moments["m00"])
            raw_points.append(
                SuggestedPoint(
                    point_id=f"suggested_point_{index}",
                    x=(center_x / marked_width) * 100.0,
                    y=(center_y / marked_height) * 100.0,
                    kind="junction",
                    score=min(100.0, 70.0 + area / max(min_area, 1.0)),
                )
            )

        raw_points.sort(key=lambda point: point.score, reverse=True)
        return self._prune_marked_points(
            points=raw_points,
            width=marked_width,
            height=marked_height,
            minimum_spacing=max(44, round(min(marked_width, marked_height) * 0.065)),
        )

    def _marker_mask(self, *, cv2, np, image):
        b, g, r = cv2.split(image)
        r_i = r.astype("int16")
        b_i = b.astype("int16")
        red_or_magenta_bgr = (
            (r > 170)
            & (g < 115)
            & (((b < 135) & (r_i - b_i > 45)) | ((b > 120) & (abs(r_i - b_i) < 95)))
        )
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        red_low = cv2.inRange(hsv, (0, 80, 120), (12, 255, 255))
        red_high = cv2.inRange(hsv, (168, 80, 120), (180, 255, 255))
        magenta = cv2.inRange(hsv, (132, 70, 120), (168, 255, 255))
        hsv_mask = (red_low > 0) | (red_high > 0) | (magenta > 0)
        mask = (red_or_magenta_bgr | hsv_mask).astype("uint8") * 255
        return mask

    def _prune_marked_points(
        self,
        *,
        points: list[SuggestedPoint],
        width: int,
        height: int,
        minimum_spacing: int,
    ) -> list[SuggestedPoint]:
        kept: list[SuggestedPoint] = []
        for point in points:
            px = (point.x / 100.0) * width
            py = (point.y / 100.0) * height
            if all(
                (((existing.x / 100.0) * width - px) ** 2 + ((existing.y / 100.0) * height - py) ** 2) ** 0.5
                >= minimum_spacing
                for existing in kept
            ):
                kept.append(point)
        return kept


class OllamaPointSuggester(GeminiPointSuggester):
    """Suggests points with a local Ollama vision model using iterative candidate selection."""

    def __init__(
        self,
        *,
        client: PointSuggestionVisionClient,
        config: OllamaPointSuggestionConfig | None = None,
        prompt_path: Path | None = None,
        fallback_suggester: PointSuggester | None = None,
    ):
        self.client = client
        self.config = config or OllamaPointSuggestionConfig()
        self.prompt_path = prompt_path or Path("app/domain/floor/prompts/point_suggestion_prompt.txt")
        self.fallback_suggester = fallback_suggester

    def suggest(self, *, floor_id: str, image_path: Path) -> PointSuggestionResult:
        room_extractor = OpenCvRoomExtractor()
        cv2, np = room_extractor._load_cv2()
        image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"Could not read floorplan image: {image_path}")
        height, width = image.shape[:2]
        cols, rows = self._grid_spec()
        grid_image = self._draw_grid_overlay(cv2=cv2, image=image, cols=cols, rows=rows)
        success, encoded = cv2.imencode(".png", grid_image)
        if not success:
            raise RoomExtractionDependencyError("Could not encode grid overlay for Ollama point suggestion.")
        full_image_bytes = encoded.tobytes()
        tile_payloads = self._tile_payloads(cv2=cv2, image=grid_image, cols=cols, rows=rows)
        selection_schema = self._cell_selection_schema()

        try:
            tile_notes: list[str] = []
            candidate_cells: list[str] = []
            for index, tile in enumerate(tile_payloads, start=1):
                print(f"[OllamaPointSuggestion] tile_pass index={index} range={tile['range_label']}")
                text = self.client.analyze_text(
                    model=self.config.model,
                    prompt=self._build_tile_analysis_prompt(range_label=tile["range_label"]),
                    image_bytes=tile["image_bytes"],
                    mime_type="image/png",
                    temperature=self.config.temperature,
                    num_ctx=self.config.num_ctx,
                )
                tile_notes.append(f"{tile['range_label']}: {text}")
                candidate_cells.extend(self._extract_grid_cells(text=text, cols=cols, rows=rows))

            candidate_cells = self._dedupe_cells(candidate_cells)
            if not candidate_cells:
                raise RoomExtractionDependencyError("Tile analysis did not produce any valid grid cells.")

            print(f"[OllamaPointSuggestion] tile_candidates {candidate_cells}")
            payload = self.client.suggest_points(
                model=self.config.model,
                prompt=self._build_final_grid_prompt(
                    image_path=image_path,
                    cols=cols,
                    rows=rows,
                    candidate_cells=candidate_cells,
                    tile_notes=tile_notes,
                ),
                image_bytes=full_image_bytes,
                mime_type="image/png",
                temperature=self.config.temperature,
                schema=selection_schema,
                num_ctx=self.config.num_ctx,
            )
            return self._result_from_cell_payload(
                floor_id=floor_id,
                width=width,
                height=height,
                payload=payload,
                cols=cols,
                rows=rows,
            )
        except Exception as exc:
            if self.fallback_suggester is None:
                raise
            fallback = self.fallback_suggester.suggest(floor_id=floor_id, image_path=image_path)
            return PointSuggestionResult(
                floor_id=fallback.floor_id,
                image_width=fallback.image_width,
                image_height=fallback.image_height,
                points=fallback.points,
                warnings=(
                    f"Ollama point suggestion failed ({exc}); using heuristic point suggestions.",
                    *fallback.warnings,
                ),
            )

    def _provider_label(self) -> str:
        return "Ollama"

    def _should_add_fill_points(self) -> bool:
        return False

    def _minimum_spacing(self, *, width: int, height: int) -> int:
        return max(36, round(min(width, height) * 0.13))

    def _grid_spec(self) -> tuple[list[str], list[int]]:
        return ([chr(ord("A") + index) for index in range(12)], list(range(1, 9)))

    def _draw_grid_overlay(self, *, cv2, image, cols: list[str], rows: list[int]):
        height, width = image.shape[:2]
        cell_w = width / len(cols)
        cell_h = height / len(rows)
        overlay = image.copy()
        line_color = (150, 175, 215)
        text_color = (30, 55, 105)
        label_bg = (255, 255, 255)
        for index in range(1, len(cols)):
            x = round(index * cell_w)
            cv2.line(overlay, (x, 0), (x, height), line_color, 2, cv2.LINE_AA)
        for index in range(1, len(rows)):
            y = round(index * cell_h)
            cv2.line(overlay, (0, y), (width, y), line_color, 2, cv2.LINE_AA)
        for index, col in enumerate(cols):
            x = round(index * cell_w + 10)
            cv2.rectangle(overlay, (x - 4, 4), (x + 28, 34), label_bg, -1)
            cv2.putText(overlay, col, (x, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.9, text_color, 2, cv2.LINE_AA)
        for index, row in enumerate(rows):
            y = round(index * cell_h + 34)
            cv2.rectangle(overlay, (4, y - 24), (40, y + 6), label_bg, -1)
            cv2.putText(overlay, str(row), (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, text_color, 2, cv2.LINE_AA)
        return overlay

    def _tile_payloads(self, *, cv2, image, cols: list[str], rows: list[int]) -> list[dict[str, Any]]:
        height, width = image.shape[:2]
        mid_x = width // 2
        mid_y = height // 2
        overlap_x = round(width * 0.1)
        overlap_y = round(height * 0.1)
        tiles = [
            ("A1-F4", 0, 0, min(width, mid_x + overlap_x), min(height, mid_y + overlap_y)),
            ("G1-L4", max(0, mid_x - overlap_x), 0, width, min(height, mid_y + overlap_y)),
            ("A5-F8", 0, max(0, mid_y - overlap_y), min(width, mid_x + overlap_x), height),
            ("G5-L8", max(0, mid_x - overlap_x), max(0, mid_y - overlap_y), width, height),
        ]
        payloads: list[dict[str, Any]] = []
        for range_label, x0, y0, x1, y1 in tiles:
            cropped = image[y0:y1, x0:x1]
            success, encoded = cv2.imencode(".png", cropped)
            if not success:
                continue
            payloads.append(
                {
                    "range_label": range_label,
                    "image_bytes": encoded.tobytes(),
                }
            )
        return payloads

    def _build_tile_analysis_prompt(self, *, range_label: str) -> str:
        return (
            "This image is a top-down architectural floor map / floor plan, not a photograph.\n"
            "Walls are drawn as thin dark lines. Hallways are the long walkable circulation spaces between rooms.\n"
            "Room numbers, room names, and printed text on the plan are labels only. Do not treat them as coordinates.\n"
            "Analyze this floor map crop with the visible alphanumeric grid.\n"
            f"This crop shows the grid section {range_label}.\n"
            "List the grid cells in this crop that appear to contain major corridor junctions or major corridor endpoints.\n"
            "Use plain text only.\n"
            "A major junction means a T-junction, cross-junction, or strong corridor meeting point.\n"
            "A major endpoint means the end of a main corridor branch.\n"
            "Ignore room labels such as 705, 721, 750W1 and similar printed text.\n"
            "Do not list room centers.\n"
            "Do not try to distribute points evenly.\n"
            "Return a short list like: B3 junction, D4 endpoint."
        )

    def _extract_grid_cells(self, *, text: str, cols: list[str], rows: list[int]) -> list[str]:
        pattern = re.compile(r"\b([A-L](?:[1-8]))\b", re.IGNORECASE)
        valid = {f"{col}{row}" for col in cols for row in rows}
        cells: list[str] = []
        for match in pattern.findall(text):
            cell = match.upper()
            if cell in valid:
                cells.append(cell)
        return cells

    def _dedupe_cells(self, cells: list[str]) -> list[str]:
        seen: set[str] = set()
        ordered: list[str] = []
        for cell in cells:
            if cell not in seen:
                seen.add(cell)
                ordered.append(cell)
        return ordered

    def _build_final_grid_prompt(
        self,
        *,
        image_path: Path,
        cols: list[str],
        rows: list[int],
        candidate_cells: list[str],
        tile_notes: list[str],
    ) -> str:
        return (
            "This image is a top-down architectural floor map / floor plan, not a photograph.\n"
            "Walls are thin dark lines. Hallways are the long walkable circulation spaces between rooms.\n"
            "Printed room labels and numbers are not coordinates and must be ignored.\n"
            "Analyze this full indoor floorplan with a visible alphanumeric grid overlay.\n"
            "You are given candidate cells extracted from tiled sub-images. Choose only the final major corridor junctions "
            "or major corridor endpoints for indoor navigation.\n"
            "A major junction means a T-junction, cross-junction, or strong corridor meeting point on the main circulation path.\n"
            "A major endpoint means the end of a main corridor branch.\n"
            "Do not return room centers.\n"
            "Avoid adjacent cells unless they clearly mark different major decision points.\n"
            f"Image filename: {image_path.name}\n"
            f"Valid grid cells: {cols[0]}{rows[0]}..{cols[-1]}{rows[-1]}\n"
            f"Candidate cells from tile analysis: {', '.join(candidate_cells)}\n"
            "Tile notes:\n"
            + "\n".join(f"- {note}" for note in tile_notes)
            + "\n\nReturn only JSON in this format:\n"
            '{"cells":[{"cell":"A1","kind":"junction|endpoint","reason":"short"}],"warnings":["optional"]}'
            "\nRules:\n"
            "- Use only candidate cells from the provided candidate list.\n"
            "- Prefer 4 to 8 cells.\n"
            "- No markdown.\n"
            "- No extra text."
        )

    def _cell_selection_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "cells": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "cell": {"type": "string"},
                            "kind": {"type": "string"},
                            "reason": {"type": "string"},
                        },
                        "required": ["cell", "kind", "reason"],
                    },
                },
                "warnings": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
            "required": ["cells"],
        }

    def _result_from_cell_payload(
        self,
        *,
        floor_id: str,
        width: int,
        height: int,
        payload: dict[str, Any],
        cols: list[str],
        rows: list[int],
    ) -> PointSuggestionResult:
        cell_w = width / len(cols)
        cell_h = height / len(rows)
        points: list[SuggestedPoint] = []
        warnings = [str(item) for item in payload.get("warnings", [])]
        for index, item in enumerate(payload.get("cells", []), start=1):
            cell = str(item.get("cell", "")).strip().upper()
            if len(cell) < 2:
                continue
            col = cell[0]
            try:
                row = int(cell[1:])
            except ValueError:
                continue
            if col not in cols or row not in rows:
                continue
            col_index = cols.index(col)
            row_index = rows.index(row)
            x = ((col_index + 0.5) * cell_w / width) * 100.0
            y = ((row_index + 0.5) * cell_h / height) * 100.0
            points.append(
                SuggestedPoint(
                    point_id=f"grid_cell_{cell}",
                    x=x,
                    y=y,
                    kind=str(item.get("kind", "junction")).strip().lower() or "junction",
                    score=100.0 - index,
                )
            )
        points = self._prune_nearby_points(
            points=points,
            width=width,
            height=height,
            minimum_spacing=self._minimum_spacing(width=width, height=height),
        )[: self.config.max_points]
        if len(points) < self.config.min_points:
            warnings.append(
                f"Ollama returned only {len(points)} grid cells; results may need manual additions."
            )
        return PointSuggestionResult(
            floor_id=floor_id,
            image_width=width,
            image_height=height,
            points=tuple(points),
            warnings=tuple(warnings),
        )

    def _build_candidate_points(
        self,
        *,
        cv2,
        np,
        heuristic,
        corridor_mask,
        distance_map,
        width: int,
        height: int,
    ) -> list[SuggestedPoint]:
        base_candidates = super()._build_candidate_points(
            cv2=cv2,
            np=np,
            heuristic=heuristic,
            corridor_mask=corridor_mask,
            distance_map=distance_map,
            width=width,
            height=height,
        )
        primary = [candidate for candidate in base_candidates if candidate.kind == "junction"]
        secondary = [candidate for candidate in base_candidates if candidate.kind == "endpoint"]
        tertiary = [candidate for candidate in base_candidates if candidate.kind == "corridor"]

        filtered = self._select_spread_candidates(
            candidates=primary,
            width=width,
            height=height,
            limit=6,
            spacing=max(42, round(min(width, height) * 0.15)),
        )
        if len(filtered) < 4:
            filtered.extend(
                self._select_spread_candidates(
                    candidates=secondary,
                    width=width,
                    height=height,
                    limit=6 - len(filtered),
                    spacing=max(42, round(min(width, height) * 0.15)),
                    existing=filtered,
                )
            )
        if len(filtered) < 4:
            filtered.extend(
                self._select_spread_candidates(
                    candidates=tertiary,
                    width=width,
                    height=height,
                    limit=6 - len(filtered),
                    spacing=max(48, round(min(width, height) * 0.18)),
                    existing=filtered,
                )
            )
        print(
            f"[OllamaPointSuggestion] decision_candidates total={len(base_candidates)} "
            f"junction_like={len(filtered)}"
        )
        return filtered[:6]

    def _select_spread_candidates(
        self,
        *,
        candidates: list[SuggestedPoint],
        width: int,
        height: int,
        limit: int,
        spacing: int,
        existing: list[SuggestedPoint] | None = None,
    ) -> list[SuggestedPoint]:
        kept: list[SuggestedPoint] = []
        anchors = list(existing or [])
        for candidate in sorted(candidates, key=lambda item: item.score, reverse=True):
            if len(kept) >= limit:
                break
            px = (candidate.x / 100.0) * width
            py = (candidate.y / 100.0) * height
            too_close = False
            for other in [*anchors, *kept]:
                ox = (other.x / 100.0) * width
                oy = (other.y / 100.0) * height
                if ((ox - px) ** 2 + (oy - py) ** 2) ** 0.5 < spacing:
                    too_close = True
                    break
            if not too_close:
                kept.append(candidate)
        return kept


class LocalModelPointSuggester:
    """Uses a local floorplan segmentation model when available, with heuristic fallback."""

    def __init__(
        self,
        config: LocalModelPointSuggestionConfig | None = None,
        *,
        fallback_suggester: OpenCvPointSuggester | None = None,
        predictor: FloorplanSegmentationPredictor | None = None,
    ):
        self.config = config or LocalModelPointSuggestionConfig()
        self.fallback_suggester = fallback_suggester or OpenCvPointSuggester()
        self.predictor = predictor

    def suggest(self, *, floor_id: str, image_path: Path) -> PointSuggestionResult:
        predictor = self.predictor
        if predictor is None:
            model_path = self.config.model_path
            if model_path is None or not model_path.exists():
                return self._fallback_result(
                    floor_id=floor_id,
                    image_path=image_path,
                    warning="Local floorplan segmentation model not available; using heuristic point suggestions.",
                )
            predictor = TorchscriptFloorplanSegmentationPredictor(self.config)

        try:
            prediction = predictor.predict(image_path=image_path)
            result = self._points_from_corridor_mask(
                floor_id=floor_id,
                corridor_mask=prediction.corridor_mask,
            )
            if result.points:
                warnings = tuple(prediction.warnings) + tuple(result.warnings)
                return PointSuggestionResult(
                    floor_id=result.floor_id,
                    image_width=result.image_width,
                    image_height=result.image_height,
                    points=result.points,
                    warnings=warnings,
                )
            return self._fallback_result(
                floor_id=floor_id,
                image_path=image_path,
                warning="Local segmentation model produced no strong corridor points; using heuristic suggestions.",
            )
        except Exception as exc:
            return self._fallback_result(
                floor_id=floor_id,
                image_path=image_path,
                warning=f"Local segmentation model failed ({exc}); using heuristic point suggestions.",
            )

    def _points_from_corridor_mask(self, *, floor_id: str, corridor_mask) -> PointSuggestionResult:
        cv2, np = self.fallback_suggester.room_extractor._load_cv2()
        normalized_mask = self._normalize_mask(cv2=cv2, np=np, mask=corridor_mask)
        height, width = normalized_mask.shape[:2]
        filtered_mask = self.fallback_suggester._filter_corridor_components(
            cv2=cv2,
            np=np,
            corridor_mask=normalized_mask,
        )
        if cv2.countNonZero(filtered_mask) == 0:
            return PointSuggestionResult(
                floor_id=floor_id,
                image_width=width,
                image_height=height,
                points=(),
                warnings=("The local model corridor mask was empty after filtering.",),
            )

        skeleton = self.fallback_suggester._skeletonize(
            cv2=cv2,
            np=np,
            binary_mask=filtered_mask,
        )
        distance_map = cv2.distanceTransform(filtered_mask, cv2.DIST_L2, 3)
        points = self.fallback_suggester._points_from_skeleton(
            cv2=cv2,
            np=np,
            skeleton=skeleton,
            corridor_mask=filtered_mask,
            distance_map=distance_map,
            width=width,
            height=height,
        )
        warnings = ()
        if not points:
            warnings = ("The local segmentation model did not yield usable guide points.",)
        return PointSuggestionResult(
            floor_id=floor_id,
            image_width=width,
            image_height=height,
            points=tuple(points),
            warnings=warnings,
        )

    def _normalize_mask(self, *, cv2, np, mask):
        if hasattr(mask, "detach"):
            mask = mask.detach().cpu().numpy()
        mask = np.asarray(mask)
        if mask.ndim > 2:
            mask = np.squeeze(mask)
        if mask.ndim != 2:
            raise RoomExtractionDependencyError(
                "Local floorplan segmentation model must return a 2D corridor mask."
            )
        normalized = np.zeros_like(mask, dtype=np.uint8)
        normalized[mask > 0] = 255
        close_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        return cv2.morphologyEx(normalized, cv2.MORPH_CLOSE, close_kernel, iterations=1)

    def _fallback_result(self, *, floor_id: str, image_path: Path, warning: str) -> PointSuggestionResult:
        fallback = self.fallback_suggester.suggest(floor_id=floor_id, image_path=image_path)
        return PointSuggestionResult(
            floor_id=fallback.floor_id,
            image_width=fallback.image_width,
            image_height=fallback.image_height,
            points=fallback.points,
            warnings=(warning, *fallback.warnings),
        )


def distanceToBlockedArray(mask, x: int, y: int, step_x: int, step_y: int, limit: int = 128) -> int:
    distance = 0
    current_x = x
    current_y = y
    height, width = mask.shape[:2]
    while distance < limit:
        current_x += step_x
        current_y += step_y
        distance += 1
        if (
            current_x < 0
            or current_y < 0
            or current_x >= width
            or current_y >= height
            or mask[current_y, current_x] == 0
        ):
            return distance - 1
    return limit
