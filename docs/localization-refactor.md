# Localization Refactor

The localization pipeline has been reimplemented for the new app under `app/domain/localization/`.

The legacy `old/` folder is reference-only and should not be modified or imported by the new app.

## New File Structure

```text
app/
  domain/
    localization/
      __init__.py
      models.py
      embedding.py
      retrieval.py
      reasoning.py
      distance.py
      indexing.py
      description_generation.py
      json_utils.py
      pipeline.py
      prompts/
        image_description_prompt.txt
```

## Module Responsibilities

### `models.py`

Defines the input and output data structures used by the pipeline:

- `VisualFeature`
- `NodeDescription`
- `QueryDescription`
- `CandidateNode`
- `RetrievalResult`
- `ReasoningResult`
- `DistanceEstimate`
- `LocalizationRequest`
- `LocalizationResult`

This module is intentionally dependency-light. It should not call OpenAI, Pinecone, or embedding models.

### `embedding.py`

Owns text embedding.

Main interface:

```python
class TextEmbedder(Protocol):
    def encode(self, text: str) -> list[float]: ...
```

Default adapter:

```python
class SentenceTransformerEmbedder:
    def encode(self, text: str) -> list[float]: ...
    def dimension(self) -> int: ...
```

### `retrieval.py`

Owns vector retrieval and score aggregation.

This preserves the existing RAG retrieval logic:

1. loop over query `visual_feature`
2. embed each feature's `Long form open description`
3. query vector index with `top_k`
4. filter by `vlm_model`
5. weight scores by `1 / (feature_type_frequency + 1)`
6. aggregate per-node scores with `softmax_aggregate`
7. return top candidates

Core class:

```python
class NodeFeatureRetriever:
    def retrieve(self, query: QueryDescription) -> RetrievalResult: ...
```

### `reasoning.py`

Owns final candidate-constrained LLM reasoning.

This preserves the existing final localization prompt semantics:

- query image description
- relative floor relationships
- candidate node metadata
- candidate-only answer constraint
- strict JSON output

Core class:

```python
class LocalizationReasoner:
    def reason(
        self,
        *,
        query_description: dict,
        retrieval: RetrievalResult,
        relative_locations_text: str,
    ) -> ReasoningResult: ...
```

### `distance.py`

Owns optional query-to-node distance estimation.

Core class:

```python
class LlmDistanceEstimator:
    def estimate(
        self,
        *,
        node_description: NodeDescription,
        query_description: QueryDescription,
    ) -> DistanceEstimate: ...
```

### `indexing.py`

Owns node visual feature indexing.

This preserves the existing indexing strategy:

- one vector per node visual feature
- feature text is `Long form open description`
- vector id shape: `<floor_id>__<location>_<direction>__vf_<idx>__<model_tag>`
- metadata includes `floor_id`, `node_id`, `location`, `direction`, `filename`, `vlm_model`, `feature_index`, `feature_type`, and `text`
- all floors live in one shared Pinecone index
- retrieval filters by both `floor_id` and `vlm_model`

Core class:

```python
class NodeFeatureIndexer:
    def index_nodes(self, nodes: list[NodeDescription]) -> list[IndexedFeature]: ...
```

### `description_generation.py`

Owns VLM image description generation.

The prompt has been copied into the new app at:

```text
app/domain/localization/prompts/image_description_prompt.txt
```

Core class:

```python
class ImageDescriptionGenerator:
    def describe_file(self, image_path: Path) -> dict: ...
```

### `json_utils.py`

Owns JSON cleanup and parsing for LLM responses.

Core class:

```python
class JsonResponseParser:
    @staticmethod
    def parse_object(raw_text: str) -> dict[str, Any]: ...
```

### `pipeline.py`

Coordinates retrieval, reasoning, and optional distance estimation.

Core class:

```python
class LocalizationPipeline:
    def localize(self, request: LocalizationRequest) -> list[LocalizationResult]: ...
```

The pipeline does not load files, write CSVs, create OpenAI clients, or create Pinecone clients. Those are now external responsibilities.

## Module Communication

```text
QueryDescription
  -> NodeFeatureRetriever.retrieve()
  -> RetrievalResult
  -> LocalizationReasoner.reason()
  -> ReasoningResult
  -> optional DistanceEstimator.estimate()
  -> LocalizationResult
```

Indexing is separate:

```text
list[NodeDescription]
  -> NodeFeatureIndexer.index_nodes()
  -> vector index upserts
```

Description generation is separate:

```text
image file
  -> ImageDescriptionGenerator.describe_file()
  -> prompt-compatible description dict
  -> NodeDescription or QueryDescription
```

## Preserved Logic

The refactor keeps:

- the same image description prompt text
- the same description schema
- feature-level retrieval over `Long form open description`
- the same feature-frequency weighting formula
- the same `softmax_aggregate` algorithm
- the same Pinecone model metadata filter, expanded for the new shared index: `{"floor_id": floor_id, "vlm_model": model_tag}`
- the same final localization reasoning prompt semantics
- the same optional distance estimation prompt semantics
