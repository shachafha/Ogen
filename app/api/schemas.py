from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    status: Literal["error"] = "error"
    error: ErrorBody


class CreateFloorMapResponse(BaseModel):
    floor_id: str
    name: str
    index_name: str
    meters_per_pixel: float | None = None
    status: Literal["created", "updated"] = "created"


class NodeCreateRequest(BaseModel):
    x: float
    y: float
    type: str = "location"
    corridors: list[str] = Field(default_factory=list)


class NodeCreateResponse(BaseModel):
    floor_id: str
    node_id: str
    location: int
    capture_required: list[str]
    status: Literal["created"] = "created"


class NodeUpdateRequest(BaseModel):
    x: float
    y: float


class EdgeCreateRequest(BaseModel):
    a: str
    b: str
    direction_code: Literal["N", "S", "E", "W"]
    length_m: float
    corridor: str = ""
    bidirectional: bool = True


class CaptureSessionResponse(BaseModel):
    floor_id: str
    node_id: str
    required_directions: list[str]
    captured_directions: list[str]
    next_direction: str | None
    instructions: list[str]
    status: Literal["in_progress", "complete"]


class NodeImageUploadResponse(BaseModel):
    floor_id: str
    node_id: str
    location: int
    direction: str
    filename: str
    path: str
    status: Literal["uploaded"] = "uploaded"


class GenerateDescriptionsRequest(BaseModel):
    node_id: str | None = None
    force: bool = False


class IndexFloorRequest(BaseModel):
    force_rebuild: bool = False


class RoomPolygonPointPayload(BaseModel):
    x: float
    y: float


class RoomPayload(BaseModel):
    id: str
    label: str
    type: str
    text: str = ""
    polygon: list[RoomPolygonPointPayload]
    confidence: float | None = None


class SaveRoomsRequest(BaseModel):
    image_width: int
    image_height: int
    rooms: list[RoomPayload]
    warnings: list[str] = Field(default_factory=list)


class FloorPointPayload(BaseModel):
    x: float
    y: float


class NavigationTargetPayload(BaseModel):
    kind: Literal["node", "point"]
    node_id: str | None = None
    point: FloorPointPayload | None = None
    label: str = "destination"

    @model_validator(mode="after")
    def validate_target(self) -> "NavigationTargetPayload":
        if self.kind == "node" and not self.node_id:
            raise ValueError("node target requires node_id")
        if self.kind == "point" and self.point is None:
            raise ValueError("point target requires point")
        return self


class NavigateKnownRequest(BaseModel):
    current_node_id: str
    target: NavigationTargetPayload
    current_facing_direction: str | None = None


class NavigateUnknownRequest(BaseModel):
    target: NavigationTargetPayload
    include_distance: bool = False


class ApiResponse(BaseModel):
    status: Literal["ok"] = "ok"
    data: dict[str, Any]
