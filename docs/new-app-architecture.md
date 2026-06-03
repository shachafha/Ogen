# New App Architecture

This document proposes a clean architecture for a new app based on the old localization and navigation system.

Hard requirement: keep the existing localization RAG pipeline behavior and keep the existing image description prompt.

The RAG implementation can be wrapped and reorganized, but the algorithmic behavior should remain the same:

1. VLM image description using `app/domain/localization/prompts/image_description_prompt.txt`
2. Feature-level embedding of `Long form open description`
3. Pinecone top-k retrieval over node visual features in one shared global index
4. Feature-frequency weighting
5. `softmax_aggregate` node scoring
6. Final candidate-constrained LLM reasoning

The `old/` directory is reference-only. Use it to understand behavior, not as a runtime dependency or implementation target.

## Development Environment

Use a repo-local virtual environment for all Python commands:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Tests and local server commands should run through `.venv/bin/python`, for example:

```bash
.venv/bin/python -m unittest discover -q
.venv/bin/python -m uvicorn app.api.server:app --reload
```

Do not commit `.venv/`; it is ignored local developer state.

## App Capabilities

The new app should support:

1. creating a floor map
2. localizing a user
3. navigating from a known location
4. navigating from an unknown location
5. guided mapping for a new floor plan
6. creating and deleting floor-plan nodes

## Guided Floor Mapping Flow

The new app should guide a mapper through the whole floor setup process. The mapper should not need to know the internal file layout, prompt details, or vector-index details.

```text
Upload floor plan
  -> create Floor record
  -> store floorplan image
  -> initialize editable floor graph

Select node on floor plan
  -> create node with x/y floorplan coordinates
  -> app assigns node_id, for example node_12
  -> app prompts mapper to stand at that physical location

Capture four guided node images
  -> north image
  -> east image
  -> south image
  -> west image
  -> save images as node12_north.jpg, node12_east.jpg, node12_south.jpg, node12_west.jpg

Generate descriptions
  -> use app/domain/localization/prompts/image_description_prompt.txt
  -> save prompt-compatible NodeDescription records

Index node features
  -> embed each visual feature's Long form open description
  -> upsert into one shared Pinecone index
  -> include floor_id in vector metadata

Edit floor map
  -> user can add nodes
  -> user can delete nodes
  -> user can add/delete edges
  -> deleting a node also removes its node images, descriptions, graph edges, and vector records
```

Nodes should have a lifecycle:

```text
draft -> images_captured -> described -> indexed
```

A node is incomplete until all four directional images exist and have descriptions. Incomplete nodes can appear in the floor editor, but they should be excluded from localization indexing until complete.

Node numbering is phase-aware:

- Before description extraction starts, the floor is still a draft graph. If a mapper deletes a node, remaining nodes should be compacted back into ordered ids (`node_1`, `node_2`, `node_3`, ...). Edge references and any already captured draft node images should be renamed to match.
- Once any node descriptions exist, node ids and `location` numbers become stable localization identifiers. From that point onward, deleting a node must not renumber other nodes. The next new node uses `max(existing_location) + 1`.

## Shared Pinecone Index

All floors should use the same Pinecone index. Floor separation happens through metadata filtering, not separate indexes.

Required vector metadata:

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

Vector ids should be globally unique:

```text
<floor_id>__<location>_<direction>__vf_<idx>__<model_tag>
```

Localization retrieval must filter by floor and model tag:

```json
{
  "floor_id": "lighthouse_3",
  "vlm_model": "gpt_5_mini"
}
```

## High-Level Architecture

```text
UI / API
  -> Application Services
    -> FloorMapService
    -> LocalizationService
    -> NavigationService
    -> InstructionService
  -> Domain Modules
    -> Floor graph
    -> Localization RAG
    -> Route planning
    -> Route context
  -> Infrastructure
    -> LLM clients
    -> Pinecone vector store
    -> File/object storage
    -> Database/repositories
```

## Suggested Folder Structure

```text
app/
  api/
    routes/
      floors.py
      localization.py
      navigation.py
    schemas.py
    server.py

  services/
    floor_map_service.py
    localization_service.py
    navigation_service.py
    instruction_service.py

  domain/
    floor/
      models.py
      repository.py
      graph.py
      validation.py
      mapping_workflow.py
    localization/
      models.py
      pipeline.py
      retrieval.py
      reasoning.py
      embedding.py
      distance.py
      json_utils.py
      description_generation.py
      indexing.py
      prompts/
        image_description_prompt.txt
    navigation/
      models.py
      router.py
      route_context.py
      instruction_prompt.py

  infrastructure/
    llm/
      client.py
      openai_client.py
      gemini_client.py
      json_parser.py
    vector_store/
      pinecone_store.py
    storage/
      filesystem.py
      object_store.py
    persistence/
      db.py
      repositories.py

  jobs/
    generate_descriptions.py
    build_floor_index.py
    evaluate_localization.py

  ui/
    streamlit_app.py
    components/
      floor_editor.py
      map_view.py
      navigation_view.py

data/
  floors/
    <floor_id>/
      floorplan.png
      floor.json
      graph.json
      node_images/
      query_images/
      descriptions/
        node_images_gpt_5_mini.json
        query_images_gpt_5_mini.json
        node_relative_locations.txt
      coordinates/
        nodes_locations_coordinates.csv
        query_locations_coordinates.csv

configs/
  app.yaml
  localization.yaml
```

## Module Breakdown

### `app/api`

Responsibility: expose app operations over HTTP or another external interface.

Suggested endpoints:

- `POST /floors`: create a floor
- `POST /floors/{floor_id}/nodes`: add a node
- `DELETE /floors/{floor_id}/nodes/{node_id}`: delete a node and its dependent assets
- `POST /floors/{floor_id}/edges`: add an edge
- `DELETE /floors/{floor_id}/edges/{edge_id}`: delete an edge
- `POST /floors/{floor_id}/nodes/{node_id}/capture-session`: start or resume guided four-direction capture
- `POST /floors/{floor_id}/node-images`: upload node images
- `POST /floors/{floor_id}/descriptions`: generate node descriptions
- `POST /floors/{floor_id}/index`: build localization index
- `POST /localize`: localize from an image
- `POST /navigate/known`: navigate from a known node
- `POST /navigate/unknown`: localize first, then navigate

The API should call services only. It should not call Pinecone, OpenAI, or graph internals directly.

### `app/services/floor_map_service.py`

Responsibility: create and maintain floor maps.

Suggested interface:

```python
class FloorMapService:
    def create_floor(self, metadata, floorplan_image) -> Floor: ...
    def add_node(self, floor_id, node) -> Node: ...
    def delete_node(self, floor_id, node_id) -> NodeDeletionResult: ...
    def add_edge(self, floor_id, edge) -> Edge: ...
    def delete_edge(self, floor_id, edge_id) -> EdgeDeletionResult: ...
    def start_node_capture_session(self, floor_id, node_id) -> CaptureSession: ...
    def upload_node_image(self, floor_id, node_id, direction, image) -> NodeImage: ...
    def generate_node_descriptions(self, floor_id) -> DescriptionBatch: ...
    def build_localization_index(self, floor_id) -> IndexBuildResult: ...
    def validate_floor(self, floor_id) -> ValidationReport: ...
```

Responsibilities:

- store floorplan images
- store graph nodes and edges
- store node images by node and direction
- enforce four directional images per node before indexing
- trigger VLM description generation with the preserved prompt
- trigger Pinecone upserts into the shared index with `floor_id` metadata
- remove graph edges, images, descriptions, and vector records when a node is deleted
- validate required assets before localization/navigation

### `app/services/localization_service.py`

Responsibility: localize a live/query image.

Suggested interface:

```python
class LocalizationService:
    def localize_from_image(self, floor_id, image, include_distance=False) -> LocalizationResult: ...
    def localize_from_description(self, floor_id, query_description, include_distance=False) -> LocalizationResult: ...
```

Responsibilities:

- call `ImageDescriptionGenerator` for new query images
- call `RagLocalizer`
- return structured predictions
- hide RAG internals from the API/UI

Output shape:

```json
{
  "floor_id": "lighthouse_3",
  "node_id": "node_12",
  "location": 12,
  "facing_direction": "north",
  "reasoning": "...",
  "top_candidates": [],
  "query_description_id": "...",
  "distance": null
}
```

### `app/services/navigation_service.py`

Responsibility: route and navigate.

Suggested interface:

```python
class NavigationService:
    def navigate_from_known_location(self, floor_id, start_node, target_node) -> NavigationPlan: ...
    def navigate_from_unknown_location(self, floor_id, query_image, target_node) -> NavigationPlan: ...
```

Responsibilities:

- known navigation: route directly from `start_node`
- unknown navigation: call `LocalizationService` first
- call `GraphRouter`
- call `RouteContextBuilder`
- call `InstructionService`
- return a complete navigation plan

### `app/services/instruction_service.py`

Responsibility: generate assistive instructions from a deterministic route.

Suggested interface:

```python
class InstructionService:
    def generate_instructions(self, route, route_context) -> AssistiveInstructionPlan: ...
```

Rules:

- the LLM should not compute the path
- the LLM must use the exact provided route
- the LLM should only use landmarks in `route_context`
- the LLM should use concise, non-visual assistive wording

This is based on the better approach observed in the reference file `old/navigation/assistive_navigation_ui.py`; production code should implement it under `app/`.

### `app/domain/localization/description_generation.py`

Responsibility: generate image descriptions.

Based on:

- `old/localization/RAG/descriptions.py`
- `old/localization/prompts/image_description_prompt.txt`

Active implementation:

- `app/domain/localization/description_generation.py`
- `app/domain/localization/prompts/image_description_prompt.txt`

Suggested interface:

```python
class ImageDescriptionGenerator:
    def describe_node_images(self, floor_id) -> list[NodeDescription]: ...
    def describe_query_image(self, floor_id, image) -> QueryDescription: ...
```

Must preserve:

- image description prompt
- JSON schema
- filename conventions
- `visual_feature` shape
- `Long form open description`

### `app/domain/localization/indexing.py`

Responsibility: build and update the localization vector index.

Based on:

- `old/localization/scripts/build_index.py`

Active implementation:

- `app/domain/localization/indexing.py`

Suggested interface:

```python
class LocalizationIndexBuilder:
    def build_index(self, floor_id) -> IndexBuildResult: ...
    def upsert_node_description(self, floor_id, node_description) -> None: ...
```

Must preserve:

- embedding of each node feature's `Long form open description`
- metadata fields
- model tag filtering support
- one shared Pinecone index for all floors
- required `floor_id` metadata on every vector
- retrieval-time filters for both `floor_id` and `vlm_model`

### `app/domain/localization/pipeline.py`

Responsibility: run the preserved RAG localization pipeline.

Based on:

- `old/localization/RAG/pipeline.py`
- `old/localization/RAG/runners.py`
- `old/localization/RAG/frequency.py`
- `old/localization/RAG/embedding.py`
- `old/localization/RAG/pinecone_index.py`

Active implementation:

- `app/domain/localization/pipeline.py`
- `app/domain/localization/retrieval.py`
- `app/domain/localization/reasoning.py`
- `app/domain/localization/embedding.py`
- `app/domain/localization/distance.py`
- `app/domain/localization/indexing.py`

Suggested interface:

```python
class RagLocalizer:
    def localize(self, floor_id, query_description, include_distance=False) -> LocalizationResult: ...
```

Must preserve:

- query visual feature loop
- `Long form open description` embedding
- Pinecone `top_k`
- shared-index metadata filter by `floor_id`
- `vlm_model` filter
- feature frequency weighting
- `softmax_aggregate`
- candidate-constrained final LLM reasoning

### `app/domain/floor/graph.py`

Responsibility: represent floor graph and graph operations.

Suggested interface:

```python
class FloorGraph:
    def neighbors(self, node_id) -> list[Edge]: ...
    def get_connection(self, a, b) -> Edge | None: ...
    def shortest_path(self, start_node, target_node) -> Route: ...
    def path_length(self, path_nodes) -> float: ...
```

Graph JSON should support:

- `nodes`
- `edges`
- `len`
- `dir`
- `frame`

### `app/domain/navigation/router.py`

Responsibility: deterministic route planning.

Based on:

- `shortest_path_dijkstra()` from `old/navigation/assistive_navigation_ui.py`
- `compute_rotation()` from `old/navigation/assistive_navigation_ui.py`
- `build_path_segments()` from `old/navigation/assistive_navigation_ui.py`

These are reference sources only. Implement the router under `app/domain/navigation/router.py`.

Suggested interface:

```python
class GraphRouter:
    def route(self, floor_graph, start_node, target_node) -> Route: ...
```

This module should not call an LLM.

### `app/domain/navigation/route_context.py`

Responsibility: attach landmarks and orientation cues to a deterministic route.

Based on:

- `summarize_visual_features()` from `old/navigation/assistive_navigation_ui.py`
- `build_node_context()` from `old/navigation/assistive_navigation_ui.py`

These are reference sources only. Implement route context under `app/domain/navigation/route_context.py`.

Suggested interface:

```python
class RouteContextBuilder:
    def build(self, route, node_description_store) -> RouteContext: ...
```

This should read localization-generated node descriptions directly.

### `app/infrastructure/llm`

Responsibility: provider abstraction.

Suggested files:

- `client.py`: shared interface
- `openai_client.py`: OpenAI implementation
- `gemini_client.py`: Gemini implementation
- `json_parser.py`: shared JSON cleanup and parsing

This removes repeated OpenAI/Gemini setup and JSON cleanup.

### `app/infrastructure/vector_store`

Responsibility: vector database abstraction.

Suggested files:

- `pinecone_store.py`

Interface:

```python
class VectorStore:
    def ensure_index(self, name, dimension) -> None: ...
    def upsert(self, index_name, vectors) -> None: ...
    def query(self, index_name, vector, top_k, filter) -> list[VectorMatch]: ...
```

## Data Flows

### 1. Creating A Floor Map

```text
User uploads floorplan
  -> FloorMapService.create_floor()
  -> FloorRepository stores floorplan.png

User marks nodes and edges in guided editor
  -> FloorMapService.add_node()
  -> FloorMapService.add_edge()
  -> FloorRepository stores graph.json

User captures four directional node images
  -> FloorMapService.start_node_capture_session()
  -> FloorMapService.upload_node_image()
  -> FloorRepository stores node_images/node12_north.jpg, node12_east.jpg, node12_south.jpg, node12_west.jpg

Generate node descriptions
  -> FloorMapService.generate_node_descriptions()
  -> ImageDescriptionGenerator
  -> same image_description_prompt.txt
  -> descriptions/node_images_gpt_5_mini.json

Build localization index
  -> FloorMapService.build_localization_index()
  -> LocalizationIndexBuilder
  -> embedding model
  -> shared Pinecone vector index
  -> vectors include floor_id metadata

Delete a node
  -> FloorMapService.delete_node()
  -> remove graph node and incident edges
  -> remove four directional node images
  -> remove node descriptions
  -> delete matching vectors from shared Pinecone index by floor_id + node_id metadata
  -> compact node numbers only if the floor is still before description extraction
```

### 2. Localizing A User

```text
User camera image
  -> LocalizationService.localize_from_image()
  -> ImageDescriptionGenerator.describe_query_image()
  -> QueryDescription JSON
  -> RagLocalizer.localize()
    -> embed query visual features
    -> query Pinecone
    -> weight by node feature type frequency
    -> aggregate node scores with softmax_aggregate
    -> choose top-k candidates
    -> final LLM reasoning over candidate node metadata
  -> LocalizationResult
```

### 3. Navigating From A Known Location

```text
floor_id + start_node + target_node
  -> NavigationService.navigate_from_known_location()
  -> FloorRepository.load_graph()
  -> GraphRouter.route()
  -> RouteContextBuilder.build()
  -> InstructionService.generate_instructions()
  -> NavigationPlan
```

### 4. Navigating From An Unknown Location

```text
floor_id + query_image + target_node
  -> NavigationService.navigate_from_unknown_location()
  -> LocalizationService.localize_from_image()
  -> LocalizationResult.predicted_node
  -> GraphRouter.route(predicted_node, target_node)
  -> RouteContextBuilder.build()
  -> InstructionService.generate_instructions()
  -> NavigationPlan
```

## Recommended Data Models

### Floor

```python
class Floor:
    id: str
    name: str
    floorplan_path: str
    graph_path: str
    shared_index_name: str
    meters_per_pixel: float | None
```

### Node

```python
class Node:
    id: str
    location: int
    x: float
    y: float
    corridors: list[str]
```

### Edge

```python
class Edge:
    a: str
    b: str
    corridor: str
    length: float
    direction: str
```

### NodeDescription

```python
class NodeDescription:
    floor_id: str
    node_id: str
    location: int
    direction: str
    filename: str
    description: dict
```

### QueryDescription

```python
class QueryDescription:
    floor_id: str
    filename: str | None
    description: dict
```

### LocalizationResult

```python
class LocalizationResult:
    floor_id: str
    node_id: str
    location: int
    facing_direction: str
    reasoning: str
    top_candidates: list[CandidateNode]
    query_description: QueryDescription
    distance: DistanceEstimate | None
```

### Route

```python
class Route:
    floor_id: str
    start_node: str
    target_node: str
    waypoints: list[str]
    segments: list[RouteSegment]
    total_distance_m: float
```

### RouteSegment

```python
class RouteSegment:
    from_node: str
    to_node: str
    direction: str
    distance_m: float
    approx_steps: int
    turn_hint: str
```

### NavigationPlan

```python
class NavigationPlan:
    floor_id: str
    start_node: str
    target_node: str
    localization: LocalizationResult | None
    route: Route
    instructions: AssistiveInstructionPlan
```

## Design Decisions

### Use Graph Routing, Not LLM Routing

The new app should not rely on an LLM to infer the shortest path from a floorplan image. The older navigation prompt can be useful for experiments, but production navigation should use deterministic graph routing.

The LLM should be used for:

- image description
- final localization reasoning over RAG candidates
- assistive instruction phrasing

The LLM should not be used for:

- shortest path computation
- graph validity
- edge continuity

### Use One Source Of Node Descriptions

Navigation should consume the same node descriptions created by localization:

```text
data/floors/<floor_id>/descriptions/node_images_gpt_5_mini.json
```

Do not maintain a separate `nodes jsons` folder.

### Keep The RAG Pipeline Stable

Wrap the existing pipeline in a service, but preserve:

- prompt
- description schema
- embedding fields
- vector metadata
- shared-index filter by floor_id
- weighting
- score aggregation
- candidate-constrained final reasoning

### Separate UI From Logic

Streamlit or web UI should only:

- collect input
- call services
- display map, localization result, route, and instructions

It should not:

- compute shortest paths
- build RAG prompts
- parse raw LLM JSON
- directly call Pinecone
- directly call OpenAI/Gemini
