# Old Codebase Assessment

This document identifies reusable components, tightly coupled areas, duplicated logic, and missing abstractions in the old Ogen codebase.

Important constraint: the new system should keep the existing localization RAG pipeline behavior and the existing image description prompt.

The `old/` directory is reference-only. References to `old/...` below identify source behavior to preserve, not files the new app should import from or modify.

## Reusable Components

### Localization Prompt

`old/localization/prompts/image_description_prompt.txt`

Use this prompt text as-is, copied into the new app at `app/domain/localization/prompts/image_description_prompt.txt`. It defines the downstream description schema expected by the localization pipeline:

- `view_type`
- `visual_feature`
- `type`
- `description`
- `relative_position_laterality`
- `relative_position_distance`
- `relative_position_verticality`
- `distance_from_camera_m`
- `any_text`
- `Long form open description`
- `Location relative to other objects in the environment`
- `floor_pattern`
- `lighting_ceiling`
- `wall color`
- `additional_notes`
- `image_summary`

The most important downstream fields are `visual_feature`, `type`, and `Long form open description`.

### Description Generation

`old/localization/RAG/descriptions.py`

Reusable functions:

- `load_prompt()`
- `list_images()`
- `_encode_image()`
- `_parse_json_response()`
- `_node_record_from_filename()`
- `_query_record_from_filename()`
- `describe_images()`

`describe_images()` is reusable for generating node and query descriptions. It reads images, base64 encodes them, sends them to OpenAI with the image description prompt, parses JSON, and stores filename-derived metadata.

Keep the filename conventions:

- Node image: `node<NUMBER>_<north|south|east|west>.<ext>`
- Query image: filename contains one or more node numbers plus a direction

### Localization Index Building

`old/localization/scripts/build_index.py`

Reusable logic:

- load node descriptions
- embed each node `visual_feature[*]["Long form open description"]`
- upsert each embedded feature into Pinecone
- store metadata: `location`, `direction`, `filename`, `vlm_model`, `text`
- use vector ids shaped like `<location>_<direction>__vf_<idx>__<model_tag>`

This should become a reusable index builder rather than remain only a CLI script.

### RAG Localization Pipeline

`old/localization/RAG/pipeline.py`

This is the canonical localization algorithm and should be preserved.

Important functions and behavior:

- `softmax_aggregate()`: log-sum-exp style score aggregation
- `run_localization()`: orchestrates retrieval, aggregation, final reasoning, CSV output, and optional distance estimation
- query feature embeddings use `Long form open description`
- Pinecone query uses `top_k`
- Pinecone query filters by `vlm_model`
- match scores are weighted by `1 / (frequency + 1)`, where frequency is the feature type frequency across node metadata
- scores are grouped by node id
- top candidate nodes are sent to the final reasoning LLM

The new system should wrap this behavior, not rewrite it.

### Final Localization Reasoning

`old/localization/RAG/runners.py`

Reusable function:

- `run_openai()`

This builds the final prompt for candidate-constrained localization. It passes:

- relative floor relationships
- query description JSON
- candidate node metadata
- allowed candidate choices

The output schema is:

```json
{
  "identified_location": "<numbers only>",
  "facing_direction": "<north|south|east|west>",
  "reasoning": "<brief explanation>",
  "full_answer": "<short restatement of the prediction>"
}
```

### Optional Distance Estimation

`old/localization/RAG/distance.py`

Reusable pieces:

- `estimate_distance()`
- `build_distance_prompt()`
- `read_points_dict()`
- `normalize_coordinate_key()`

This should remain optional. It is not needed for the core route planning flow, but it can enrich localization output.

### Evaluation

`old/localization/RAG/evaluation.py`

Reusable for offline experiments:

- `evaluate_predictions()`
- `extract_numbers()`
- `extract_direction()`

It derives ground truth from query image filenames and can evaluate location, direction, total accuracy, and optional distance error.

### Navigation Logic

`old/navigation/assistive_navigation_ui.py`

Reusable logic, but it should be extracted out of Streamlit:

- `shortest_path_dijkstra()`
- `compute_rotation()`
- `build_path_segments()`
- `summarize_visual_features()`
- `build_node_context()`
- `build_llm_prompt()`

The graph-first navigation approach is the better foundation: compute the route deterministically, then use an LLM to phrase assistive instructions.

## Tightly Coupled Or Messy Parts

### `run_localization()` Does Too Much

`old/localization/RAG/pipeline.py`

`run_localization()` mixes:

- config-derived path handling
- file loading
- embedding model loading
- Pinecone initialization
- retrieval
- score aggregation
- final LLM reasoning
- optional distance estimation
- CSV writing
- console logging

Recommendation: keep the algorithm but wrap it behind a `LocalizationService` or `RagLocalizer`. Let callers receive structured results instead of coupling everything to CSV output.

### OpenAI Calls Are Embedded In Domain Logic

Files:

- `old/localization/RAG/descriptions.py`
- `old/localization/RAG/runners.py`
- `old/localization/RAG/distance.py`

Each file constructs an `OpenAI` client directly. This makes testing and provider swapping harder.

Recommendation: add an LLM client abstraction, while keeping prompt contents and pipeline semantics unchanged.

### Navigation Scripts Mix Many Concerns

`old/navigation/generate_navigation_instructions.py`

This file handles:

- provider selection
- pricing
- floorplan discovery
- JSON graph loading
- path-pair enumeration
- prompting
- JSON cleanup
- CSV output
- cost logging
- rate limiting

Recommendation: keep it only as a migration reference. Move real navigation logic into domain/services modules.

### Streamlit UIs Contain Core Logic

Files:

- `old/navigation/navigation_ui.py`
- `old/navigation/assistive_navigation_ui.py`

The UIs contain routing, route validation, LLM calls, drawing, session state, JSON parsing, and asset discovery.

Recommendation: Streamlit should call services. It should not own shortest-path logic, route context building, or LLM prompt construction.

### Missing `analyze_navigation.py`

Files importing it:

- `old/navigation/navigation_ui.py`
- `old/navigation/assistive_navigation_ui.py`

Both import `FloorMap`; `navigation_ui.py` also imports `PathValidator`. The file is not present in this checkout.

Recommendation: replace it with explicit modules:

- `FloorGraph`
- `GraphRouter`
- `PathValidator`

### Asset Paths Are Inconsistent

Examples:

- localization stores data under `old/localization/data/<floor>/...`
- navigation expects `floorplans/`
- navigation expects `json graphs/`
- assistive navigation expects `nodes jsons/`
- assistive navigation expects `nodes images/`

Recommendation: introduce a `FloorRepository` that exposes all floor assets through one floor id.

## Duplicated Logic

### JSON Cleanup

Repeated in:

- `old/localization/RAG/descriptions.py`
- `old/localization/RAG/distance.py`
- `old/navigation/generate_navigation_instructions.py`
- `old/navigation/navigation_ui.py`
- `old/navigation/assistive_navigation_ui.py`

Recommendation: create one `JsonResponseParser.extract_json_object()` helper.

### Image Base64 Encoding

Repeated in:

- `old/localization/RAG/descriptions.py`
- `old/navigation/generate_navigation_instructions.py`

Recommendation: create an `ImagePayloadBuilder` or put it behind the LLM client.

### Model Client Setup

Split across:

- `old/navigation/generate_navigation_instructions.py`
- `old/localization/RAG/descriptions.py`
- `old/localization/RAG/runners.py`
- `old/localization/RAG/distance.py`

Recommendation: create `LLMClient`, `OpenAIClient`, and `GeminiClient`.

### Floor Asset Discovery

Repeated in:

- `old/navigation/generate_navigation_instructions.py`
- `old/navigation/navigation_ui.py`
- `old/navigation/assistive_navigation_ui.py`

Recommendation: create `FloorRepository`.

### Map Drawing

Duplicated in:

- `old/navigation/navigation_ui.py`
- `old/navigation/assistive_navigation_ui.py`

Recommendation: create a UI-only `MapRenderer`.

### Environment Loading

Repeated in:

- localization scripts
- navigation scripts
- Streamlit UIs

Recommendation: centralize app settings and secrets loading.

## Missing Abstractions

### `JsonResponseParser`

Responsible for:

- stripping Markdown fences
- extracting JSON object boundaries
- parsing JSON
- giving consistent parse errors

### `LLMClient`

Responsible for:

- text calls
- vision calls
- JSON-mode calls
- usage reporting
- provider-specific encoding
- model-specific response normalization

### `VectorStore`

Responsible for:

- creating an index
- upserting feature vectors
- querying vectors
- filtering by metadata

Pinecone becomes one implementation: `PineconeVectorStore`.

### `FloorRepository`

Responsible for:

- locating floorplan images
- loading/storing graph JSON
- loading/storing node images
- loading/storing query images
- loading/storing node descriptions
- loading/storing relative location text
- loading/storing coordinate CSVs

### `NodeDescriptionStore`

Responsible for indexing node descriptions by:

- floor id
- node id
- direction

This bridges localization descriptions into navigation landmark context.

### `FloorGraph`

Responsible for:

- nodes
- edges
- neighbors
- `get_connection(a, b)`
- path length
- direction metadata

### `GraphRouter`

Responsible for:

- deterministic shortest path
- Dijkstra
- route segment creation
- turn calculation
- approximate step counts

### `LocalizationService`

Responsible for:

- accepting a floor id and live/query image
- generating a query description with the preserved image prompt
- calling the preserved RAG localization pipeline
- returning structured `LocalizationResult`

### `NavigationService`

Responsible for:

- navigating from a known node
- navigating from an unknown image by calling localization first
- coordinating route generation, route context, and instruction generation

### `InstructionService`

Responsible for:

- converting a deterministic route plus landmarks into accessible instructions
- ensuring the LLM does not invent a path
- returning structured `NavigationPlan`
