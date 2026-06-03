import json
import os
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api.dependencies import (
    get_floor_mapping_service,
    get_floor_mapping_service_with_indexing,
    get_floor_repository,
    get_localization_service,
    get_wayfinding_service,
)
from app.api.errors import to_http_error
from app.api.schemas import (
    ApiResponse,
    CaptureSessionResponse,
    CreateFloorMapResponse,
    EdgeCreateRequest,
    GenerateDescriptionsRequest,
    IndexFloorRequest,
    NavigateKnownRequest,
    NavigationTargetPayload,
    NodeCreateRequest,
    NodeCreateResponse,
    NodeUpdateRequest,
    NodeImageUploadResponse,
    SaveRoomsRequest,
)
from app.domain.floor.models import (
    CAPTURE_DIRECTIONS,
    Direction,
    EdgeCreate,
    FloorRoom,
    FloorCreate,
    NodeCreate,
)
from app.domain.navigation import (
    FloorPoint,
    NavigationRequest,
    NavigationService,
    NavigationTarget,
)
from app.repositories.floor_repository import FloorRepository
from app.services.floor_mapping_service import FloorMappingService
from app.services.localization_service import LocalizationService
from app.services.wayfinding_service import WayfindingRequest, WayfindingService


app = FastAPI(title="Ogen Backend API", version="0.1.0")
public_api_base_url = os.getenv("OGEN_PUBLIC_API_BASE_URL", "").rstrip("/")
allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "OGEN_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
def floorplan_url_for(floor_id: str) -> str:
    if public_api_base_url:
        return f"{public_api_base_url}/v1/floors/{floor_id}/floorplan"
    return f"/v1/floors/{floor_id}/floorplan"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/floors", response_model=ApiResponse)
def list_floors(
    floor_repository: FloorRepository = Depends(get_floor_repository),
) -> ApiResponse:
    try:
        floors = floor_repository.list_floors()
        return ApiResponse(
            data={
                "floors": [
                    {
                        "floor_id": floor.floor_id,
                        "name": floor.name,
                        "building_name": floor.building_name,
                        "level_label": floor.level_label,
                        "index_name": floor.index_name,
                        "meters_per_pixel": floor.meters_per_pixel,
                        "has_floorplan": floor.floorplan_path is not None,
                        "floorplan_url": None
                        if floor.floorplan_path is None
                        else floorplan_url_for(floor.floor_id),
                    }
                    for floor in floors
                ]
            }
        )
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.get("/v1/floors/{floor_id}", response_model=ApiResponse)
def get_floor(
    floor_id: str,
    floor_repository: FloorRepository = Depends(get_floor_repository),
) -> ApiResponse:
    try:
        floor = floor_repository.get_floor(floor_id)
        return ApiResponse(
            data={
                "floor_id": floor.floor_id,
                "name": floor.name,
                "building_name": floor.building_name,
                "level_label": floor.level_label,
                "index_name": floor.index_name,
                "meters_per_pixel": floor.meters_per_pixel,
                "has_floorplan": floor.floorplan_path is not None,
                "floorplan_url": None
                if floor.floorplan_path is None
                else floorplan_url_for(floor.floor_id),
            }
        )
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.delete("/v1/floors/{floor_id}", response_model=ApiResponse)
def delete_floor(
    floor_id: str,
    floor_repository: FloorRepository = Depends(get_floor_repository),
) -> ApiResponse:
    try:
        floor_repository.delete_floor(floor_id)
        return ApiResponse(data={"floor_id": floor_id, "deleted": True})
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.get("/v1/floors/{floor_id}/graph", response_model=ApiResponse)
def get_floor_graph(
    floor_id: str,
    floor_repository: FloorRepository = Depends(get_floor_repository),
) -> ApiResponse:
    try:
        graph = floor_repository.load_graph_payload(floor_id)
        return ApiResponse(data=graph)
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.get("/v1/floors/{floor_id}/floorplan")
def get_floorplan(
    floor_id: str,
    floor_repository: FloorRepository = Depends(get_floor_repository),
):
    try:
        image_path = floor_repository.load_floorplan_image_path(floor_id)
        media_type = "image/png"
        suffix = image_path.suffix.lower()
        if suffix in {".jpg", ".jpeg"}:
            media_type = "image/jpeg"
        return FileResponse(path=image_path, media_type=media_type, filename=image_path.name)
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.post("/v1/floors", response_model=CreateFloorMapResponse)
async def create_floor_map(
    floor_id: Annotated[str, Form()],
    name: Annotated[str, Form()],
    building_name: Annotated[str | None, Form()] = None,
    level_label: Annotated[str | None, Form()] = None,
    graph_json: Annotated[str | None, Form()] = None,
    meters_per_pixel: Annotated[float | None, Form()] = None,
    index_name: Annotated[str | None, Form()] = None,
    floorplan: UploadFile | None = File(default=None),
    floor_repository: FloorRepository = Depends(get_floor_repository),
) -> CreateFloorMapResponse:
    try:
        graph = json.loads(graph_json) if graph_json else None
        floorplan_bytes = await floorplan.read() if floorplan else None
        record = floor_repository.create_floor(
            floor_id=floor_id,
            name=name,
            building_name=building_name,
            level_label=level_label,
            graph=graph,
            floorplan_bytes=floorplan_bytes,
            floorplan_filename=floorplan.filename if floorplan else None,
            meters_per_pixel=meters_per_pixel,
            index_name=index_name,
        )
        return CreateFloorMapResponse(
            floor_id=record.floor_id,
            name=record.name,
            index_name=record.index_name,
            meters_per_pixel=record.meters_per_pixel,
        )
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.put("/v1/floors/{floor_id}", response_model=CreateFloorMapResponse)
async def update_floor_map(
    floor_id: str,
    name: Annotated[str | None, Form()] = None,
    building_name: Annotated[str | None, Form()] = None,
    level_label: Annotated[str | None, Form()] = None,
    meters_per_pixel: Annotated[float | None, Form()] = None,
    floorplan: UploadFile | None = File(default=None),
    floor_repository: FloorRepository = Depends(get_floor_repository),
) -> CreateFloorMapResponse:
    try:
        floorplan_bytes = await floorplan.read() if floorplan else None
        record = floor_repository.update_floor(
            floor_id,
            name=name,
            building_name=building_name,
            level_label=level_label,
            meters_per_pixel=meters_per_pixel,
            floorplan_bytes=floorplan_bytes,
            floorplan_filename=floorplan.filename if floorplan else None,
        )
        return CreateFloorMapResponse(
            floor_id=record.floor_id,
            name=record.name,
            index_name=record.index_name,
            meters_per_pixel=record.meters_per_pixel,
            status="updated",
        )
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.post("/v1/floors/{floor_id}/nodes", response_model=NodeCreateResponse)
def create_floor_node(
    floor_id: str,
    payload: NodeCreateRequest,
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service),
) -> NodeCreateResponse:
    try:
        node = floor_mapping_service.add_node(
            floor_id=floor_id,
            node=NodeCreate(
                x=payload.x,
                y=payload.y,
                type=payload.type,
                corridors=tuple(payload.corridors),
            ),
        )
        return NodeCreateResponse(
            floor_id=floor_id,
            node_id=node.node_id,
            location=node.location,
            capture_required=[direction.value for direction in CAPTURE_DIRECTIONS],
        )
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.delete("/v1/floors/{floor_id}/nodes/{node_id}", response_model=ApiResponse)
def delete_floor_node(
    floor_id: str,
    node_id: str,
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service),
) -> ApiResponse:
    try:
        result = floor_mapping_service.delete_node(floor_id=floor_id, node_id=node_id)
        return ApiResponse(data=result.to_dict())
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.put("/v1/floors/{floor_id}/nodes/{node_id}", response_model=ApiResponse)
def update_floor_node(
    floor_id: str,
    node_id: str,
    payload: NodeUpdateRequest,
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service),
) -> ApiResponse:
    try:
        node = floor_mapping_service.update_node_position(
            floor_id=floor_id,
            node_id=node_id,
            x=payload.x,
            y=payload.y,
        )
        return ApiResponse(data=node.to_graph_payload())
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.post("/v1/floors/{floor_id}/edges", response_model=ApiResponse)
def create_floor_edge(
    floor_id: str,
    payload: EdgeCreateRequest,
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service),
) -> ApiResponse:
    try:
        edges = floor_mapping_service.add_edge(
            floor_id=floor_id,
            edge=EdgeCreate(
                a=payload.a,
                b=payload.b,
                direction_code=payload.direction_code,
                length_m=payload.length_m,
                corridor=payload.corridor,
                bidirectional=payload.bidirectional,
            ),
        )
        return ApiResponse(data={"edges": [edge.to_graph_payload() for edge in edges]})
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.delete("/v1/floors/{floor_id}/edges/{edge_id}", response_model=ApiResponse)
def delete_floor_edge(
    floor_id: str,
    edge_id: str,
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service),
) -> ApiResponse:
    try:
        deleted = floor_mapping_service.delete_edge(floor_id=floor_id, edge_id=edge_id)
        return ApiResponse(data={"floor_id": floor_id, "edge_id": edge_id, "deleted": deleted})
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.post(
    "/v1/floors/{floor_id}/nodes/{node_id}/capture-session",
    response_model=CaptureSessionResponse,
)
def start_node_capture_session(
    floor_id: str,
    node_id: str,
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service),
) -> CaptureSessionResponse:
    try:
        session = floor_mapping_service.start_capture_session(floor_id=floor_id, node_id=node_id)
        return CaptureSessionResponse(
            floor_id=session.floor_id,
            node_id=session.node_id,
            required_directions=[direction.value for direction in session.state.required_directions],
            captured_directions=[direction.value for direction in session.state.captured_directions],
            next_direction=session.next_direction.value if session.next_direction else None,
            instructions=session.instructions,
            status="complete" if session.state.is_complete else "in_progress",
        )
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.post("/v1/floors/{floor_id}/node-images", response_model=NodeImageUploadResponse)
async def upload_node_image(
    floor_id: str,
    node_id: Annotated[str, Form()],
    direction: Annotated[Direction, Form()],
    image: UploadFile = File(),
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service),
) -> NodeImageUploadResponse:
    try:
        asset = floor_mapping_service.save_node_image(
            floor_id=floor_id,
            node_id=node_id,
            direction=direction,
            filename=image.filename or f"{node_id}_{direction.value}.jpg",
            content=await image.read(),
        )
        return NodeImageUploadResponse(
            floor_id=floor_id,
            node_id=node_id,
            location=asset.location,
            direction=asset.direction.value,
            filename=asset.filename,
            path=str(asset.path),
        )
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.post("/v1/floors/{floor_id}/descriptions/node-images", response_model=ApiResponse)
def generate_node_descriptions(
    floor_id: str,
    payload: GenerateDescriptionsRequest,
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service),
) -> ApiResponse:
    try:
        result = floor_mapping_service.generate_node_descriptions(
            floor_id=floor_id,
            node_id=payload.node_id,
            force=payload.force,
        )
        return ApiResponse(data=result.__dict__)
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.post("/v1/floors/{floor_id}/index", response_model=ApiResponse)
def index_floor(
    floor_id: str,
    payload: IndexFloorRequest,
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service_with_indexing),
) -> ApiResponse:
    try:
        _ = payload.force_rebuild
        result = floor_mapping_service.index_floor(floor_id=floor_id)
        return ApiResponse(data=result.__dict__)
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.post("/v1/floors/{floor_id}/rooms/extract", response_model=ApiResponse)
def extract_floor_rooms(
    floor_id: str,
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service),
) -> ApiResponse:
    try:
        result = floor_mapping_service.extract_rooms_from_floorplan(floor_id=floor_id)
        return ApiResponse(data=result.to_payload())
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.get("/v1/floors/{floor_id}/rooms", response_model=ApiResponse)
def get_floor_rooms(
    floor_id: str,
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service),
) -> ApiResponse:
    try:
        result = floor_mapping_service.load_rooms(floor_id=floor_id)
        return ApiResponse(data=result.to_payload())
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.put("/v1/floors/{floor_id}/rooms", response_model=ApiResponse)
def save_floor_rooms(
    floor_id: str,
    payload: SaveRoomsRequest,
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service),
) -> ApiResponse:
    try:
        result = floor_mapping_service.save_rooms(
            floor_id=floor_id,
            image_width=payload.image_width,
            image_height=payload.image_height,
            rooms=[
                FloorRoom(
                    room_id=room.id,
                    label=room.label,
                    room_type=room.type,
                    text=room.text,
                    polygon=tuple((point.x, point.y) for point in room.polygon),
                    confidence=room.confidence,
                )
                for room in payload.rooms
            ],
            warnings=payload.warnings,
        )
        return ApiResponse(data=result.to_payload())
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.post("/v1/floors/{floor_id}/points/suggest", response_model=ApiResponse)
def suggest_floor_points(
    floor_id: str,
    floor_mapping_service: FloorMappingService = Depends(get_floor_mapping_service),
) -> ApiResponse:
    try:
        result = floor_mapping_service.suggest_points_from_floorplan(floor_id=floor_id)
        return ApiResponse(data=result.to_payload())
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.post("/v1/floors/{floor_id}/localize", response_model=ApiResponse)
async def localize_user_from_image(
    floor_id: str,
    image: UploadFile = File(),
    include_distance: bool = Form(default=False),
    localization_service: LocalizationService = Depends(get_localization_service),
) -> ApiResponse:
    try:
        result = localization_service.localize_from_image(
            floor_id=floor_id,
            filename=image.filename or "query_image.jpg",
            content=await image.read(),
            include_distance=include_distance,
        )
        return ApiResponse(data=result)
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.post("/v1/floors/{floor_id}/navigate/known", response_model=ApiResponse)
def navigate_from_known_location(
    floor_id: str,
    payload: NavigateKnownRequest,
    floor_repository: FloorRepository = Depends(get_floor_repository),
) -> ApiResponse:
    try:
        graph = floor_repository.load_graph(floor_id)
        request = _navigation_request_from_known_payload(floor_id=floor_id, payload=payload)
        plan = NavigationService().navigate(graph, request)
        return ApiResponse(data=plan.to_dict())
    except Exception as exc:
        raise to_http_error(exc) from exc


@app.post("/v1/floors/{floor_id}/navigate/unknown", response_model=ApiResponse)
async def navigate_from_unknown_location(
    floor_id: str,
    target_json: Annotated[str, Form()],
    image: UploadFile = File(),
    include_distance: bool = Form(default=False),
    wayfinding_service: WayfindingService = Depends(get_wayfinding_service),
) -> ApiResponse:
    try:
        target_payload = NavigationTargetPayload.model_validate_json(target_json)
        result = wayfinding_service.navigate_from_image(
            WayfindingRequest(
                floor_id=floor_id,
                image_filename=image.filename or "query_image.jpg",
                image_content=await image.read(),
                target=_to_navigation_target(target_payload),
                include_distance=include_distance,
            )
        )
        return ApiResponse(data=result.to_dict())
    except Exception as exc:
        raise to_http_error(exc) from exc


def _navigation_request_from_known_payload(
    *,
    floor_id: str,
    payload: NavigateKnownRequest,
) -> NavigationRequest:
    return NavigationRequest(
        floor_id=floor_id,
        current_node_id=payload.current_node_id,
        target=_to_navigation_target(payload.target),
        current_facing_direction=payload.current_facing_direction,
    )


def _to_navigation_target(payload: NavigationTargetPayload) -> NavigationTarget:
    if payload.kind == "node":
        return NavigationTarget.node(
            node_id=payload.node_id or "",
            label=payload.label,
        )
    point = payload.point
    if point is None:
        raise ValueError("Point target requires point payload.")
    return NavigationTarget.at_point(
        point=FloorPoint(point.x, point.y),
        label=payload.label,
    )
