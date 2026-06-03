# Interface Specification

This document defines concrete production interfaces for the new Ogen app.

Hard requirement: the localization implementation must preserve the existing RAG pipeline behavior and the existing image description prompt:

- active prompt: `app/domain/localization/prompts/image_description_prompt.txt`
- reference prompt source: `old/localization/prompts/image_description_prompt.txt`
- RAG flow: VLM description -> feature embedding -> Pinecone retrieval from one shared index -> floor/model metadata filtering -> frequency weighting -> `softmax_aggregate` -> final candidate-constrained LLM reasoning

The `old/` directory is reference-only. Production code should depend on modules under `app/`, not import from or read assets out of `old/`.

## Runtime Environment

Use the repo-local virtual environment for development, tests, and local API runs:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -q
.venv/bin/python -m uvicorn app.api.server:app --reload
```

Production deployments may use containers or managed Python runtimes, but local commands in this repository should prefer `.venv/bin/python` so dependency versions stay isolated.

## Conventions

### Identifiers

Use stable string ids across all modules:

```text
floor_id: "lighthouse_3"
node_id: "node_12"
direction: "north" | "south" | "east" | "west"
cardinal_direction: "N" | "S" | "E" | "W"
image_id: "img_01HZ..."
description_id: "desc_01HZ..."
index_name: "ogen-localization"
```

Node image filenames should remain compatible with the old localization pipeline:

```text
node12_north.jpg
node12_south.jpg
node12_east.jpg
node12_west.jpg
```

### Module Boundary Rule

Modules communicate through typed data structures, not raw file paths, except repositories and infrastructure adapters.

Allowed raw path usage:

- `FloorRepository`
- `ImageStorage`
- `DescriptionStorage`
- `VectorStore`
- batch jobs

Not allowed:

- API handlers directly reading `data/floors/...`
- UI calling Pinecone or OpenAI directly
- navigation modules parsing localization JSON files directly
- localization modules knowing about Streamlit or API request objects

## Public API

These are HTTP-style contracts. They can be implemented in FastAPI, Flask, or another web layer. The important thing is that the request/response shapes remain stable.

## Localization API

### `POST /v1/floors/{floor_id}/localize`

Localize a user from a new image.

#### Request

Multipart form:

```text
image: binary file
include_distance: boolean, optional, default false
client_request_id: string, optional
```

Alternative JSON request if the image has already been uploaded:

```json
{
  "image_id": "img_01HZABC",
  "include_distance": false,
  "client_request_id": "req_123"
}
```

#### Response

```json
{
  "localization_id": "loc_01HZABC",
  "floor_id": "lighthouse_3",
  "query_image": {
    "image_id": "img_01HZABC",
    "filename": "query_2026_04_07_120000.jpg",
    "content_type": "image/jpeg",
    "width": 1280,
    "height": 720
  },
  "query_description": {
    "description_id": "desc_01HZABC",
    "model": "gpt-5-mini",
    "model_tag": "gpt_5_mini",
    "schema_version": "image_description_v1"
  },
  "prediction": {
    "node_id": "node_12",
    "location": 12,
    "facing_direction": "north",
    "confidence": null,
    "reasoning": "The query shares the distinctive glass partition, EXIT sign, and corridor layout with node 12 facing north."
  },
  "top_candidates": [
    {
      "node_id": "node_12",
      "location": 12,
      "facing_direction": "north",
      "score": 2.381144,
      "filename": "node12_north.jpg"
    }
  ],
  "distance": null,
  "status": "ok"
}
```

If `include_distance=true`, `distance` is:

```json
{
  "distance_m": 1.4,
  "relative_location": "query appears slightly forward of the node camera",
  "confidence": 0.62,
  "reason": "The same doorway and sign are closer in the query image.",
  "key_cues": ["doorway distance shift", "EXIT sign alignment"]
}
```

### `POST /v1/floors/{floor_id}/localize/from-description`

Run localization from an existing query description, without regenerating a VLM description.

#### Request

```json
{
  "query_description_id": "desc_01HZABC",
  "include_distance": false
}
```

#### Response

Same as `POST /v1/floors/{floor_id}/localize`.

### `GET /v1/localizations/{localization_id}`

Fetch a previous localization result.

#### Response

Same as localization response above.

## Navigation API

### `POST /v1/floors/{floor_id}/navigate/known`

Navigate from a known node.

#### Request

```json
{
  "start_node_id": "node_3",
  "target_node_id": "node_12",
  "start_facing_direction": "east",
  "instruction_mode": "assistive",
  "include_landmarks": true
}
```

`start_facing_direction` is optional. If omitted, the route still works, but the first turn hint may be less specific.

#### Response

```json
{
  "navigation_id": "nav_01HZABC",
  "floor_id": "lighthouse_3",
  "mode": "known_start",
  "localization": null,
  "route": {
    "start_node_id": "node_3",
    "target_node_id": "node_12",
    "waypoints": ["node_3", "node_4", "node_5", "node_12"],
    "total_distance_m": 3.94,
    "segments": [
      {
        "from_node_id": "node_3",
        "to_node_id": "node_4",
        "direction": "east",
        "direction_code": "E",
        "distance_m": 1.16,
        "approx_steps": 2,
        "turn_hint": "continue straight",
        "edge_id": "edge_node_3_node_4"
      }
    ]
  },
  "route_context": {
    "nodes": [
      {
        "node_id": "node_3",
        "travel_direction": "east",
        "description_found": true,
        "landmarks": [
          {
            "type": "sign",
            "cue": "EXIT sign",
            "laterality": "center",
            "distance": "far",
            "text": "EXIT"
          }
        ]
      }
    ]
  },
  "instructions": {
    "overview": "Continue east along the corridor to node 12.",
    "mobility_notes": ["Use the centered EXIT sign as a confirmation cue."],
    "steps": [
      {
        "from_node_id": "node_3",
        "to_node_id": "node_4",
        "instruction": "Continue east for about 2 steps.",
        "direction": "east",
        "approx_steps": 2,
        "landmarks": ["EXIT sign"],
        "orientation_cues": ["confirmation cue ahead"],
        "caution": ""
      }
    ],
    "arrival": {
      "node_id": "node_12",
      "instruction": "You have arrived at node 12."
    }
  },
  "status": "ok"
}
```

### `POST /v1/floors/{floor_id}/navigate/unknown`

Localize the user first, then navigate from the predicted node.

#### Request

Multipart form:

```text
image: binary file
target_node_id: string
include_distance: boolean, optional, default false
instruction_mode: "assistive", optional, default "assistive"
include_landmarks: boolean, optional, default true
client_request_id: string, optional
```

Alternative JSON request using a previous localization:

```json
{
  "localization_id": "loc_01HZABC",
  "target_node_id": "node_12",
  "instruction_mode": "assistive",
  "include_landmarks": true
}
```

#### Response

Same as known navigation response, except `mode` is `unknown_start` and `localization` contains the localization result summary:

```json
{
  "navigation_id": "nav_01HZABC",
  "floor_id": "lighthouse_3",
  "mode": "unknown_start",
  "localization": {
    "localization_id": "loc_01HZABC",
    "node_id": "node_3",
    "location": 3,
    "facing_direction": "east",
    "reasoning": "The query matches node 3 facing east."
  },
  "route": {},
  "route_context": {},
  "instructions": {},
  "status": "ok"
}
```

### `POST /v1/floors/{floor_id}/route`

Return a deterministic route without LLM-generated instructions.

#### Request

```json
{
  "start_node_id": "node_3",
  "target_node_id": "node_12",
  "start_facing_direction": "east"
}
```

#### Response

```json
{
  "floor_id": "lighthouse_3",
  "route": {
    "start_node_id": "node_3",
    "target_node_id": "node_12",
    "waypoints": ["node_3", "node_4", "node_5", "node_12"],
    "total_distance_m": 3.94,
    "segments": []
  },
  "status": "ok"
}
```

## Floor Map API

### `POST /v1/floors`

Create a floor.

#### Request

Multipart form:

```text
name: string
floor_id: string, optional
floorplan: binary file
meters_per_pixel: number, optional
```

#### Response

```json
{
  "floor_id": "lighthouse_3",
  "name": "Lighthouse - Floor 3",
  "floorplan_image_id": "img_floorplan_01HZABC",
  "index_name": "ogen-localization",
  "meters_per_pixel": 0.022,
  "status": "created"
}
```

### `POST /v1/floors/{floor_id}/nodes`

Create a node on the floor plan.

#### Request

```json
{
  "x": 792.0,
  "y": 490.0,
  "type": "location",
  "corridors": ["h_1"]
}
```

#### Response

```json
{
  "floor_id": "lighthouse_3",
  "node_id": "node_12",
  "location": 12,
  "capture_required": ["north", "east", "south", "west"],
  "status": "created"
}
```

### `DELETE /v1/floors/{floor_id}/nodes/{node_id}`

Delete a node and all dependent assets.

#### Response

```json
{
  "floor_id": "lighthouse_3",
  "node_id": "node_12",
  "deleted": {
    "graph_node": true,
    "incident_edges": 3,
    "node_images": 4,
    "descriptions": 4,
    "vectors": 28
  },
  "renumbered_nodes": {},
  "status": "deleted"
}
```

Deleting a node must remove or invalidate:

- graph node
- incident graph edges
- four directional node images
- generated node descriptions
- matching vectors in the shared Pinecone index

Node numbering rule:

- Before description extraction starts, the floor is still a draft graph. Deleting a node should compact remaining node ids and locations into ordered values. Example: deleting `node_2` from `node_1`, `node_2`, `node_3` leaves `node_1`, `node_2`, where old `node_3` becomes `node_2`. The response should include the mapping in `renumbered_nodes`.
- After any node descriptions exist, node ids are frozen because descriptions, filenames, routes, and Pinecone metadata depend on them. Deleting `node_2` leaves a gap, and the next created node uses the next highest number.

Draft deletion response example:

```json
{
  "floor_id": "lighthouse_3",
  "node_id": "node_2",
  "deleted": {
    "graph_node": true,
    "incident_edges": 2,
    "node_images": 0,
    "descriptions": 0,
    "vectors": null
  },
  "renumbered_nodes": {
    "node_3": "node_2",
    "node_4": "node_3"
  },
  "status": "deleted"
}
```

### `POST /v1/floors/{floor_id}/nodes/{node_id}/capture-session`

Start or resume guided four-direction capture for a node.

#### Response

```json
{
  "floor_id": "lighthouse_3",
  "node_id": "node_12",
  "required_directions": ["north", "east", "south", "west"],
  "captured_directions": ["north"],
  "next_direction": "east",
  "instructions": [
    "Stand at node_12.",
    "Point the camera east.",
    "Capture one stable image of the corridor or surrounding environment."
  ],
  "status": "in_progress"
}
```

### `PUT /v1/floors/{floor_id}/graph`

Replace the floor graph.

#### Request

```json
{
  "frame": {
    "north": "up",
    "south": "down",
    "east": "right",
    "west": "left"
  },
  "nodes": {
    "node_1": {
      "id": "node_1",
      "location": 1,
      "type": "location",
      "corridors": ["h_1"],
      "x": 166.0,
      "y": 485.0
    }
  },
  "edges": [
    {
      "id": "edge_node_1_node_2",
      "a": "node_1",
      "b": "node_2",
      "corridor": "h_1",
      "len": 1.75,
      "dir": "E"
    }
  ]
}
```

#### Response

```json
{
  "floor_id": "lighthouse_3",
  "graph_version": 3,
  "node_count": 35,
  "edge_count": 86,
  "status": "ok"
}
```

### `POST /v1/floors/{floor_id}/node-images`

Upload one guided node image for localization.

#### Request

Multipart form:

```text
node_id: "node_12"
direction: "north"
image: binary file
```

#### Response

```json
{
  "image_id": "img_01HZABC",
  "floor_id": "lighthouse_3",
  "node_id": "node_12",
  "location": 12,
  "direction": "north",
  "filename": "node12_north.jpg",
  "status": "uploaded"
}
```

When all four directions are uploaded, the node becomes eligible for description generation. It should not be indexed until all required descriptions exist.

### `POST /v1/floors/{floor_id}/descriptions/node-images`

Generate VLM descriptions for node images.

#### Request

```json
{
  "model": "gpt-5-mini",
  "force_regenerate": false,
  "node_ids": ["node_12"],
  "directions": ["north", "south", "east", "west"]
}
```

`node_ids` and `directions` are optional. If omitted, process all node images.

#### Response

```json
{
  "job_id": "job_01HZABC",
  "floor_id": "lighthouse_3",
  "model": "gpt-5-mini",
  "model_tag": "gpt_5_mini",
  "status": "queued"
}
```

### `POST /v1/floors/{floor_id}/index`

Build or rebuild this floor's vectors inside the shared localization index.

#### Request

```json
{
  "embedding_model": "all-MiniLM-L6-v2",
  "description_model_tag": "gpt_5_mini",
  "index_name": "ogen-localization",
  "force_rebuild": false
}
```

#### Response

```json
{
  "job_id": "job_01HZDEF",
  "floor_id": "lighthouse_3",
  "index_name": "ogen-localization",
  "status": "queued"
}
```

All vectors must include:

```json
{
  "floor_id": "lighthouse_3",
  "node_id": "node_12",
  "location": 12,
  "direction": "north",
  "filename": "node12_north.jpg",
  "vlm_model": "gpt_5_mini",
  "feature_index": 3,
  "feature_type": "sign",
  "text": "Long form feature description..."
}
```

Localization retrieval must filter:

```json
{
  "floor_id": "lighthouse_3",
  "vlm_model": "gpt_5_mini"
}
```

## Core Data Structures

These are Python-style structures. Implement them as dataclasses, Pydantic models, or equivalent typed records.

### `Floor`

```python
class Floor:
    floor_id: str
    name: str
    shared_index_name: str
    floorplan_image_id: str
    graph_version: int
    meters_per_pixel: float | None
    created_at: str
    updated_at: str
```

### `FloorGraph`

```python
class FloorGraph:
    floor_id: str
    version: int
    frame: MapFrame
    nodes: dict[str, Node]
    edges: list[Edge]
```

### `MapFrame`

```python
class MapFrame:
    north: str = "up"
    south: str = "down"
    east: str = "right"
    west: str = "left"
```

### `Node`

```python
class Node:
    node_id: str
    location: int
    type: str
    corridors: list[str]
    x: float
    y: float
```

Persistence format should stay compatible with old graph JSON:

```json
{
  "id": "node_12",
  "type": "location",
  "corridors": ["h_1"],
  "x": 792.0,
  "y": 490.0
}
```

### `Edge`

```python
class Edge:
    edge_id: str
    a: str
    b: str
    corridor: str
    length_m: float
    direction_code: str
```

Persistence format should stay compatible with old graph JSON:

```json
{
  "a": "node_1",
  "b": "node_2",
  "corridor": "h_1",
  "len": 1.75,
  "dir": "E"
}
```

### `ImageAsset`

```python
class ImageAsset:
    image_id: str
    floor_id: str
    role: str
    filename: str
    content_type: str
    storage_uri: str
    width: int | None
    height: int | None
    node_id: str | None
    direction: str | None
    created_at: str
```

`role` values:

```text
floorplan
node_image
query_image
```

### `NodeImage`

```python
class NodeImage:
    image_id: str
    floor_id: str
    node_id: str
    location: int
    direction: str
    filename: str
    storage_uri: str
```

### `QueryImage`

```python
class QueryImage:
    image_id: str
    floor_id: str
    filename: str
    storage_uri: str
    content_type: str
```

### `ImageDescription`

Base structure:

```python
class ImageDescription:
    description_id: str
    floor_id: str
    image_id: str
    image_role: str
    model: str
    model_tag: str
    prompt_version: str
    schema_version: str
    description: dict
    created_at: str
```

The `description` dict must use the preserved image prompt schema.

### `NodeDescription`

```python
class NodeDescription(ImageDescription):
    node_id: str
    location: int
    direction: str
    filename: str
```

### `QueryDescription`

```python
class QueryDescription(ImageDescription):
    filename: str | None
    true_nodes: list[int] | None
    true_direction: str | None
```

`true_nodes` and `true_direction` are only expected for offline evaluation data.

### `VisualFeature`

This is the typed view of entries inside `description["visual_feature"]`.

```python
class VisualFeature:
    type: str
    description: str
    relative_position_laterality: str
    relative_position_distance: str
    relative_position_verticality: str
    distance_from_camera_m: float | None
    any_text: str
    long_form_open_description: str
    location_relative_to_other_objects: str
```

When serializing back to old-compatible JSON, use the exact old keys:

```json
{
  "Long form open description": "...",
  "Location relative to other objects in the environment": "..."
}
```

### `CandidateNode`

```python
class CandidateNode:
    node_id: str
    location: int
    facing_direction: str
    filename: str
    score: float
```

### `LocalizationResult`

```python
class LocalizationResult:
    localization_id: str
    floor_id: str
    query_image: QueryImage
    query_description: QueryDescription
    node_id: str
    location: int
    facing_direction: str
    reasoning: str
    full_model_answer: str
    top_candidates: list[CandidateNode]
    distance: DistanceEstimate | None
    created_at: str
```

### `DistanceEstimate`

```python
class DistanceEstimate:
    distance_m: float | None
    relative_location: str
    confidence: float | None
    reason: str
    key_cues: list[str]
```

### `Route`

```python
class Route:
    floor_id: str
    start_node_id: str
    target_node_id: str
    waypoints: list[str]
    segments: list[RouteSegment]
    total_distance_m: float
```

### `RouteSegment`

```python
class RouteSegment:
    from_node_id: str
    to_node_id: str
    edge_id: str
    direction: str
    direction_code: str
    distance_m: float
    approx_steps: int
    turn_hint: str
```

### `RouteContext`

```python
class RouteContext:
    floor_id: str
    route_id: str
    nodes: list[RouteNodeContext]
```

### `RouteNodeContext`

```python
class RouteNodeContext:
    node_id: str
    travel_direction: str
    description_found: bool
    landmarks: list[LandmarkCue]
```

### `LandmarkCue`

```python
class LandmarkCue:
    type: str
    cue: str
    laterality: str
    distance: str
    text: str
```

### `AssistiveInstructionPlan`

```python
class AssistiveInstructionPlan:
    overview: str
    mobility_notes: list[str]
    steps: list[InstructionStep]
    arrival: ArrivalInstruction
    raw_model_json: str
```

### `InstructionStep`

```python
class InstructionStep:
    from_node_id: str
    to_node_id: str
    instruction: str
    direction: str
    approx_steps: int
    landmarks: list[str]
    orientation_cues: list[str]
    caution: str
```

### `NavigationPlan`

```python
class NavigationPlan:
    navigation_id: str
    floor_id: str
    mode: str
    localization: LocalizationResult | None
    route: Route
    route_context: RouteContext
    instructions: AssistiveInstructionPlan
    created_at: str
```

`mode` values:

```text
known_start
unknown_start
```

## Internal Service Interfaces

### `ImageDescriptionGenerator`

```python
class ImageDescriptionGenerator:
    def describe_node_image(self, floor_id: str, node_image: NodeImage) -> NodeDescription: ...
    def describe_node_images(self, floor_id: str, node_images: list[NodeImage]) -> list[NodeDescription]: ...
    def describe_query_image(self, floor_id: str, query_image: QueryImage) -> QueryDescription: ...
```

Implementation requirements:

- use the preserved prompt
- use `gpt-5-mini` by default
- preserve old JSON schema
- persist generated descriptions through `DescriptionRepository`

### `LocalizationIndexBuilder`

```python
class LocalizationIndexBuilder:
    def build_floor_index(self, floor_id: str, model_tag: str = "gpt_5_mini") -> IndexBuildResult: ...
    def upsert_node_description(self, floor_id: str, description: NodeDescription) -> None: ...
```

Implementation requirements:

- embed `feature["Long form open description"]`
- write metadata required by the RAG pipeline
- use the shared localization index
- write `floor_id` and `node_id` metadata for every vector
- delete/rebuild vectors by `floor_id` when a floor is reindexed

### `RagLocalizer`

```python
class RagLocalizer:
    def localize(self, floor_id: str, query_description: QueryDescription, include_distance: bool = False) -> LocalizationResult: ...
```

Implementation requirements:

- preserve old RAG behavior
- return structured results instead of writing only CSV
- optionally still support batch CSV output through a job wrapper

### `GraphRouter`

```python
class GraphRouter:
    def route(self, graph: FloorGraph, start_node_id: str, target_node_id: str, start_facing_direction: str | None = None) -> Route: ...
```

Implementation requirements:

- use deterministic shortest path
- do not call an LLM
- use edge `len` values as weights
- preserve cardinal directions from graph edge `dir`

### `RouteContextBuilder`

```python
class RouteContextBuilder:
    def build(self, floor_id: str, route: Route) -> RouteContext: ...
```

Implementation requirements:

- load node descriptions from the same localization description store
- select the description matching route travel direction when available
- summarize stable landmarks into `LandmarkCue`

### `InstructionService`

```python
class InstructionService:
    def generate(self, route: Route, context: RouteContext, mode: str = "assistive") -> AssistiveInstructionPlan: ...
```

Implementation requirements:

- use the route exactly
- never ask the LLM to compute the route
- only pass landmarks from `RouteContext`
- parse JSON through `JsonResponseParser`

### `LocalizationService`

```python
class LocalizationService:
    def localize_from_image(self, floor_id: str, image_input: ImageInput, include_distance: bool = False) -> LocalizationResult:
        query_image = image_repository.save_query_image(floor_id, image_input)
        query_description = description_generator.describe_query_image(floor_id, query_image)
        return rag_localizer.localize(floor_id, query_description, include_distance)

    def localize_from_description(self, floor_id: str, query_description_id: str, include_distance: bool = False) -> LocalizationResult:
        query_description = description_repository.get_query_description(query_description_id)
        return rag_localizer.localize(floor_id, query_description, include_distance)
```

### `NavigationService`

```python
class NavigationService:
    def navigate_from_known_location(self, floor_id: str, start_node_id: str, target_node_id: str, start_facing_direction: str | None = None) -> NavigationPlan:
        graph = floor_repository.load_graph(floor_id)
        route = graph_router.route(graph, start_node_id, target_node_id, start_facing_direction)
        context = route_context_builder.build(floor_id, route)
        instructions = instruction_service.generate(route, context)
        return NavigationPlan(...)

    def navigate_from_unknown_location(self, floor_id: str, image_input: ImageInput, target_node_id: str, include_distance: bool = False) -> NavigationPlan:
        localization = localization_service.localize_from_image(floor_id, image_input, include_distance)
        graph = floor_repository.load_graph(floor_id)
        route = graph_router.route(graph, localization.node_id, target_node_id, localization.facing_direction)
        context = route_context_builder.build(floor_id, route)
        instructions = instruction_service.generate(route, context)
        return NavigationPlan(...)
```

## Module Communication

### Localize From Image

```text
API
  -> LocalizationService
    -> ImageRepository.save_query_image
    -> ImageDescriptionGenerator.describe_query_image
      -> LLMClient.vision_json
      -> DescriptionRepository.save_query_description
    -> RagLocalizer.localize
      -> DescriptionRepository.load_node_descriptions
      -> FloorRepository.load_relative_locations
      -> EmbeddingModel.encode
      -> VectorStore.query
      -> LLMClient.text_json
      -> LocalizationRepository.save_result
  -> API response
```

### Navigate From Known Location

```text
API
  -> NavigationService
    -> FloorRepository.load_graph
    -> GraphRouter.route
    -> RouteContextBuilder.build
      -> DescriptionRepository.load_node_descriptions
    -> InstructionService.generate
      -> LLMClient.text_json
    -> NavigationRepository.save_plan
  -> API response
```

### Navigate From Unknown Location

```text
API
  -> NavigationService
    -> LocalizationService.localize_from_image
    -> FloorRepository.load_graph
    -> GraphRouter.route using LocalizationResult.node_id
    -> RouteContextBuilder.build
    -> InstructionService.generate
    -> NavigationRepository.save_plan
  -> API response
```

### Create Floor And Build Index

```text
API
  -> FloorMapService
    -> FloorRepository.create_floor
    -> ImageRepository.save_floorplan
    -> FloorRepository.save_graph
    -> ImageRepository.save_node_images
    -> ImageDescriptionGenerator.describe_node_images
      -> LLMClient.vision_json
      -> DescriptionRepository.save_node_descriptions
    -> LocalizationIndexBuilder.build_floor_index
      -> DescriptionRepository.load_node_descriptions
      -> EmbeddingModel.encode
      -> VectorStore.upsert
  -> API response or job status
```

## Error Contracts

All public APIs should return structured errors.

```json
{
  "status": "error",
  "error": {
    "code": "floor_not_found",
    "message": "Floor 'lighthouse_3' was not found.",
    "details": {}
  }
}
```

Recommended error codes:

```text
floor_not_found
graph_not_found
node_not_found
target_not_found
missing_node_descriptions
missing_relative_locations
missing_localization_index
image_decode_failed
description_generation_failed
localization_failed
no_route_found
instruction_generation_failed
llm_json_parse_failed
vector_store_unavailable
```

## Versioning

Store these versions on outputs:

```text
prompt_version: image_description_prompt_v1
description_schema_version: image_description_v1
localization_pipeline_version: rag_softmax_aggregate_v1
navigation_router_version: dijkstra_graph_v1
instruction_prompt_version: assistive_instruction_v1
```

Do not silently change the image description prompt or RAG pipeline behavior without incrementing versions.
