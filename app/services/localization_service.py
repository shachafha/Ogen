import os
import logging
import random
from pathlib import Path

from app.domain.localization.description_generation import (
    ImageDescriptionGenerator,
    OpenAIVisionDescriptionClient,
)
from app.domain.localization.distance import LlmDistanceEstimator
from app.domain.localization.image_embedding import DINOv2ImageEmbedder
from app.domain.localization.embedding import SentenceTransformerEmbedder
from app.domain.localization.models import LocalizationRequest, NodeDescription, QueryDescription
from app.domain.localization.pipeline import LocalizationPipeline
from app.domain.localization.reasoning import LocalizationReasoner, OpenAIReasoningClient
from app.domain.localization.retrieval import (
    HybridNodeRetriever,
    NodeFeatureRetriever,
    NodeImageRetriever,
    RetrievalConfig,
)
from app.repositories.floor_repository import FloorRepository


class LocalizationConfigurationError(RuntimeError):
    pass


logger = logging.getLogger(__name__)


class LocalizationService:
    def __init__(
        self,
        *,
        floor_repository: FloorRepository,
        prompt_path: Path | str = "app/domain/localization/prompts/image_description_prompt.txt",
        description_model: str = "gpt-5-mini",
        description_model_tag: str = "gpt_5_mini",
        reasoning_model: str = "gpt-5",
        embedding_model: str = "all-MiniLM-L6-v2",
        topk: int = 10,
        retrieval_pool_topk: int = 15,
        image_embedding_model: str = "dinov2_vits14",
    ):
        self.floor_repository = floor_repository
        self.prompt_path = Path(prompt_path)
        self.description_model = description_model
        self.description_model_tag = description_model_tag
        self.reasoning_model = reasoning_model
        self.embedding_model = embedding_model
        self.topk = topk
        self.retrieval_pool_topk = retrieval_pool_topk
        self.image_embedding_model = image_embedding_model

    def localize_from_image(
        self,
        *,
        floor_id: str,
        filename: str,
        content: bytes,
        include_distance: bool = False,
    ) -> dict:
        if not os.getenv("OPENAI_API_KEY") or not os.getenv("PINECONE_API_KEY"):
            logger.warning(
                "Localization running in mock mode because required API keys are not configured",
                extra={"floor_id": floor_id},
            )
            return self._mock_localization_result(
                floor_id=floor_id,
                filename=filename,
                include_distance=include_distance,
            )

        query_image_path = self.floor_repository.save_query_image(floor_id, filename, content)
        query_description = self._describe_query(query_image_path)
        results = self._build_pipeline(floor_id, include_distance=include_distance).localize(
            LocalizationRequest(
                floor_id=floor_id,
                query=query_description,
                topk=self.topk,
                reasoning_runs=1,
                include_distance=include_distance,
            )
        )
        return results[0].to_dict()

    def _describe_query(self, image_path: Path) -> QueryDescription:
        api_key = os.environ["OPENAI_API_KEY"]
        generator = ImageDescriptionGenerator(
            client=OpenAIVisionDescriptionClient(api_key),
            model=self.description_model,
            prompt_path=self.prompt_path,
        )
        return QueryDescription(
            filename=image_path.name,
            image_path=str(image_path),
            description=generator.describe_file(image_path),
            model=self.description_model,
            model_tag=self.description_model_tag,
        )

    def _build_pipeline(self, floor_id: str, *, include_distance: bool) -> LocalizationPipeline:
        from pinecone import Pinecone

        floor = self.floor_repository.get_floor(floor_id)
        raw_nodes = self.floor_repository.load_node_descriptions(
            floor_id,
            model_tag=self.description_model_tag,
        )
        node_descriptions = []
        for item in raw_nodes:
            description = NodeDescription.from_record(item)
            node_descriptions.append(
                NodeDescription(
                    filename=description.filename,
                    image_path=str(floor.root / "node_images" / description.filename),
                    location=description.location,
                    direction=description.direction,
                    description=description.description,
                    model=description.model,
                    model_tag=description.model_tag,
                )
            )
        relative_locations_text = self.floor_repository.load_relative_locations(floor_id)
        embedder = SentenceTransformerEmbedder(self.embedding_model)
        pinecone = Pinecone(api_key=os.environ["PINECONE_API_KEY"])
        index = pinecone.Index(floor.index_name)
        reasoning_client = OpenAIReasoningClient(os.environ["OPENAI_API_KEY"])

        reasoner = LocalizationReasoner(client=reasoning_client, model=self.reasoning_model)
        distance_estimator = (
            LlmDistanceEstimator(client=reasoning_client, model=self.reasoning_model)
            if include_distance
            else None
        )
        rag_retriever = NodeFeatureRetriever(
            embedder=embedder,
            index=index,
            node_descriptions=node_descriptions,
            config=RetrievalConfig(
                floor_id=floor_id,
                topk=self.topk,
                rag_topk=self.retrieval_pool_topk,
                image_topk=self.retrieval_pool_topk,
                description_model_tag=self.description_model_tag,
            ),
        )
        image_retriever = self._build_image_retriever(
            node_descriptions=node_descriptions,
            floor_id=floor_id,
        )
        if image_retriever is None:
            logger.info(
                "Localization hybrid retrieval disabled; using Pinecone-only retrieval",
                extra={
                    "floor_id": floor_id,
                    "image_model": self.image_embedding_model,
                },
            )
        else:
            logger.info(
                "Localization hybrid retrieval enabled",
                extra={
                    "floor_id": floor_id,
                    "image_model": self.image_embedding_model,
                    "rag_pool_topk": self.retrieval_pool_topk,
                    "final_topk": self.topk,
                },
            )
        return LocalizationPipeline(
            retriever=HybridNodeRetriever(
                rag_retriever=rag_retriever,
                image_retriever=image_retriever,
            ),
            reasoner=reasoner,
            relative_locations_text=relative_locations_text,
            distance_estimator=distance_estimator,
        )

    def _require_env(self, name: str) -> None:
        if not os.getenv(name):
            raise LocalizationConfigurationError(f"{name} is not configured.")

    def _mock_localization_result(
        self,
        *,
        floor_id: str,
        filename: str,
        include_distance: bool,
    ) -> dict:
        graph = self.floor_repository.load_graph_payload(floor_id)
        node_payloads = list(graph.get("nodes", {}).values())
        if not node_payloads:
            raise LocalizationConfigurationError(
                "No nodes are available for mock localization on this floor."
            )

        chosen = random.choice(node_payloads)
        location = str(chosen.get("location", "")).strip()
        node_id = str(chosen.get("id", "")) or f"node_{location}"
        facing_direction = random.choice(["north", "east", "south", "west"])
        score_seed = random.uniform(0.72, 0.96)
        top_candidates = []
        for index, node in enumerate(node_payloads[:10]):
            candidate_location = str(node.get("location", "")).strip()
            candidate_node_id = str(node.get("id", "")) or f"node_{candidate_location}"
            top_candidates.append(
                {
                    "floor_id": floor_id,
                    "node_key": f"{candidate_location}_{facing_direction}",
                    "node_id": candidate_node_id,
                    "location": candidate_location,
                    "direction": facing_direction,
                    "score": round(max(score_seed - (index * 0.03), 0.35), 6),
                    "filename": "",
                }
            )

        distance = None
        if include_distance:
            distance_m = round(random.uniform(-4.5, 4.5), 2)
            distance = {
                "distance_m": distance_m,
                "relative_location": (
                    f"{abs(distance_m)} m {'forward' if distance_m >= 0 else 'backward'} "
                    f"along the {facing_direction} axis"
                ),
                "confidence": 0.42,
                "reason": "Mock localization result generated because API keys are missing.",
                "key_cues": ["mock-result"],
            }

        return {
            "floor_id": floor_id,
            "query_filename": filename,
            "prediction": {
                "node_id": node_id,
                "location": location,
                "facing_direction": facing_direction,
                "reasoning": "Mock localization result generated for UI testing.",
                "full_answer": f"Mock result: node {location} facing {facing_direction}",
            },
            "top_candidates": top_candidates,
            "distance": distance,
        }

    def _build_image_retriever(
        self,
        *,
        node_descriptions: list[NodeDescription],
        floor_id: str,
    ) -> NodeImageRetriever | None:
        try:
            embedder = DINOv2ImageEmbedder(self.image_embedding_model)
        except Exception as exc:
            logger.warning(
                "Could not initialize DINOv2 image retriever; falling back to Pinecone-only retrieval",
                extra={
                    "floor_id": floor_id,
                    "image_model": self.image_embedding_model,
                    "error": str(exc),
                },
            )
            return None

        return NodeImageRetriever(
            embedder=embedder,
            node_descriptions=node_descriptions,
            config=RetrievalConfig(
                floor_id=floor_id,
                topk=self.topk,
                rag_topk=self.retrieval_pool_topk,
                image_topk=self.retrieval_pool_topk,
                description_model_tag=self.description_model_tag,
            ),
        )
