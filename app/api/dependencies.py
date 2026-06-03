import os
from functools import lru_cache
from pathlib import Path

from app.config import load_env
from app.domain.localization.description_generation import (
    ImageDescriptionGenerator,
    OpenAIVisionDescriptionClient,
)
from app.domain.localization.embedding import SentenceTransformerEmbedder
from app.domain.localization.indexing import NodeFeatureIndexer
from app.domain.floor.room_extraction import (
    GeminiPointSuggestionClient,
    GeminiPointSuggestionConfig,
    GeminiPointSuggester,
    LocalModelPointSuggester,
    LocalModelPointSuggestionConfig,
    NanoBananaPointSuggestionConfig,
    NanoBananaPointSuggester,
    OllamaPointSuggestionClient,
    OllamaPointSuggestionConfig,
    OllamaPointSuggester,
    OpenCvPointSuggester,
    OpenCvRoomExtractor,
)
from app.infrastructure.vector_store.pinecone_index import PineconeIndexAdapter
from app.repositories.floor_repository import FloorRepository
from app.services.floor_mapping_service import FloorMappingService
from app.services.localization_service import LocalizationService
from app.services.wayfinding_service import WayfindingService


@lru_cache
def get_floor_repository() -> FloorRepository:
    load_env()
    repository_backend = os.getenv("OGEN_REPOSITORY_BACKEND", "local").strip().lower()
    if repository_backend == "supabase":
        from app.infrastructure.storage.supabase_storage import SupabaseStorageClient
        from app.repositories.supabase_floor_repository import SupabaseFloorRepository

        database_url = os.getenv("SUPABASE_DATABASE_URL") or os.getenv("DATABASE_URL")
        supabase_url = os.getenv("SUPABASE_URL")
        service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        storage_bucket = os.getenv("SUPABASE_STORAGE_BUCKET", "ogen-floor-assets")
        if not database_url:
            raise RuntimeError("SUPABASE_DATABASE_URL or DATABASE_URL is required for Supabase repository.")
        if not supabase_url:
            raise RuntimeError("SUPABASE_URL is required for Supabase repository.")
        if not service_role_key:
            raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY is required for Supabase repository.")
        return SupabaseFloorRepository(
            database_url=database_url,
            storage=SupabaseStorageClient(
                url=supabase_url,
                service_role_key=service_role_key,
                bucket=storage_bucket,
                public_base_url=os.getenv("SUPABASE_STORAGE_PUBLIC_BASE_URL"),
            ),
            shared_index_name=os.getenv("OGEN_PINECONE_INDEX_NAME", "ogen-localization"),
        )

    return FloorRepository(
        shared_index_name=os.getenv("OGEN_PINECONE_INDEX_NAME", "ogen-localization")
    )


def _description_generator():
    openai_api_key = os.getenv("OPENAI_API_KEY")
    description_model = os.getenv("OGEN_DESCRIPTION_MODEL", "gpt-5-mini")
    if openai_api_key:
        return ImageDescriptionGenerator(
            client=OpenAIVisionDescriptionClient(openai_api_key),
            model=description_model,
            prompt_path=Path("app/domain/localization/prompts/image_description_prompt.txt"),
        )
    return None


def _vector_cleanup():
    pinecone_api_key = os.getenv("PINECONE_API_KEY")
    shared_index_name = os.getenv("OGEN_PINECONE_INDEX_NAME", "ogen-localization")
    vector_cleanup = None
    if pinecone_api_key:
        vector_cleanup = PineconeIndexAdapter(
            api_key=pinecone_api_key,
            index_name=shared_index_name,
        )
    return vector_cleanup


def get_localization_service() -> LocalizationService:
    return LocalizationService(floor_repository=get_floor_repository())


@lru_cache
def get_floor_mapping_service() -> FloorMappingService:
    load_env()
    description_model = os.getenv("OGEN_DESCRIPTION_MODEL", "gpt-5-mini")
    description_model_tag = os.getenv("OGEN_DESCRIPTION_MODEL_TAG", "gpt_5_mini")
    fallback_suggester = OpenCvPointSuggester()
    segmentation_model_path = os.getenv("OGEN_FLOORPLAN_SEGMENTATION_MODEL_PATH")
    point_provider = os.getenv("OGEN_POINT_SUGGESTION_PROVIDER", "").strip().lower()
    gemini_api_key = os.getenv("GEMINI_API_KEY")
    point_suggester = None

    if point_provider in {"nano-banana", "nanobanana", "gemini-image"} and gemini_api_key:
        point_suggester = NanoBananaPointSuggester(
            client=GeminiPointSuggestionClient(
                gemini_api_key,
                timeout_seconds=int(os.getenv("OGEN_NANO_BANANA_TIMEOUT_SECONDS", "90")),
            ),
            config=NanoBananaPointSuggestionConfig(
                model=os.getenv("OGEN_NANO_BANANA_POINT_MODEL", "gemini-3.1-flash-image"),
                min_points=int(os.getenv("OGEN_NANO_BANANA_MIN_POINTS", "4")),
                temperature=float(os.getenv("OGEN_NANO_BANANA_TEMPERATURE", "0.1")),
                timeout_seconds=int(os.getenv("OGEN_NANO_BANANA_TIMEOUT_SECONDS", "90")),
            ),
            fallback_suggester=fallback_suggester,
        )
    elif point_provider == "ollama":
        point_suggester = OllamaPointSuggester(
            client=OllamaPointSuggestionClient(
                os.getenv("OGEN_OLLAMA_HOST", "http://127.0.0.1:11434"),
                timeout_seconds=int(os.getenv("OGEN_OLLAMA_TIMEOUT_SECONDS", "90")),
            ),
            config=OllamaPointSuggestionConfig(
                model=os.getenv("OGEN_OLLAMA_POINT_MODEL", "gemma4:e2b"),
                min_points=int(os.getenv("OGEN_OLLAMA_MIN_POINTS", "8")),
                max_points=int(os.getenv("OGEN_OLLAMA_MAX_POINTS", "18")),
                temperature=float(os.getenv("OGEN_OLLAMA_TEMPERATURE", "0.2")),
                timeout_seconds=int(os.getenv("OGEN_OLLAMA_TIMEOUT_SECONDS", "90")),
                refine_passes=int(os.getenv("OGEN_OLLAMA_REFINE_PASSES", "1")),
                num_ctx=int(os.getenv("OGEN_OLLAMA_NUM_CTX", "32768")),
            ),
            fallback_suggester=fallback_suggester,
        )
    elif gemini_api_key:
        point_suggester = GeminiPointSuggester(
            client=GeminiPointSuggestionClient(
                gemini_api_key,
                timeout_seconds=int(os.getenv("OGEN_GEMINI_TIMEOUT_SECONDS", "45")),
            ),
            config=GeminiPointSuggestionConfig(
                model=os.getenv("OGEN_GEMINI_POINT_MODEL", "gemini-2.5-flash"),
                min_points=int(os.getenv("OGEN_GEMINI_MIN_POINTS", "8")),
                max_points=int(os.getenv("OGEN_GEMINI_MAX_POINTS", "18")),
                temperature=float(os.getenv("OGEN_GEMINI_TEMPERATURE", "0.2")),
                timeout_seconds=int(os.getenv("OGEN_GEMINI_TIMEOUT_SECONDS", "45")),
            ),
            fallback_suggester=fallback_suggester,
        )
    else:
        point_suggester = LocalModelPointSuggester(
            config=LocalModelPointSuggestionConfig(
                model_path=Path(segmentation_model_path)
                if segmentation_model_path
                else None,
            ),
            fallback_suggester=fallback_suggester,
        )

    return FloorMappingService(
        floor_repository=get_floor_repository(),
        description_generator=_description_generator(),
        vector_cleanup=_vector_cleanup(),
        room_extractor=OpenCvRoomExtractor(),
        point_suggester=point_suggester,
        description_model=description_model,
        description_model_tag=description_model_tag,
    )


@lru_cache
def get_floor_mapping_service_with_indexing() -> FloorMappingService:
    load_env()
    pinecone_api_key = os.getenv("PINECONE_API_KEY")
    description_model = os.getenv("OGEN_DESCRIPTION_MODEL", "gpt-5-mini")
    description_model_tag = os.getenv("OGEN_DESCRIPTION_MODEL_TAG", "gpt_5_mini")
    embedding_model = os.getenv("OGEN_EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    shared_index_name = os.getenv("OGEN_PINECONE_INDEX_NAME", "ogen-localization")
    segmentation_model_path = os.getenv("OGEN_FLOORPLAN_SEGMENTATION_MODEL_PATH")
    point_provider = os.getenv("OGEN_POINT_SUGGESTION_PROVIDER", "").strip().lower()
    gemini_api_key = os.getenv("GEMINI_API_KEY")

    vector_cleanup = _vector_cleanup()
    node_indexer = None
    fallback_suggester = OpenCvPointSuggester()
    if pinecone_api_key and vector_cleanup is not None:
        node_indexer = NodeFeatureIndexer(
            embedder=SentenceTransformerEmbedder(embedding_model),
            index=vector_cleanup,
            description_model_tag=description_model_tag,
        )

    if point_provider in {"nano-banana", "nanobanana", "gemini-image"} and gemini_api_key:
        point_suggester = NanoBananaPointSuggester(
            client=GeminiPointSuggestionClient(
                gemini_api_key,
                timeout_seconds=int(os.getenv("OGEN_NANO_BANANA_TIMEOUT_SECONDS", "90")),
            ),
            config=NanoBananaPointSuggestionConfig(
                model=os.getenv("OGEN_NANO_BANANA_POINT_MODEL", "gemini-3.1-flash-image"),
                min_points=int(os.getenv("OGEN_NANO_BANANA_MIN_POINTS", "4")),
                temperature=float(os.getenv("OGEN_NANO_BANANA_TEMPERATURE", "0.1")),
                timeout_seconds=int(os.getenv("OGEN_NANO_BANANA_TIMEOUT_SECONDS", "90")),
            ),
            fallback_suggester=fallback_suggester,
        )
    elif point_provider == "ollama":
        point_suggester = OllamaPointSuggester(
            client=OllamaPointSuggestionClient(
                os.getenv("OGEN_OLLAMA_HOST", "http://127.0.0.1:11434"),
                timeout_seconds=int(os.getenv("OGEN_OLLAMA_TIMEOUT_SECONDS", "90")),
            ),
            config=OllamaPointSuggestionConfig(
                model=os.getenv("OGEN_OLLAMA_POINT_MODEL", "gemma4:e2b"),
                min_points=int(os.getenv("OGEN_OLLAMA_MIN_POINTS", "8")),
                max_points=int(os.getenv("OGEN_OLLAMA_MAX_POINTS", "18")),
                temperature=float(os.getenv("OGEN_OLLAMA_TEMPERATURE", "0.2")),
                timeout_seconds=int(os.getenv("OGEN_OLLAMA_TIMEOUT_SECONDS", "90")),
                refine_passes=int(os.getenv("OGEN_OLLAMA_REFINE_PASSES", "1")),
                num_ctx=int(os.getenv("OGEN_OLLAMA_NUM_CTX", "32768")),
            ),
            fallback_suggester=fallback_suggester,
        )
    elif gemini_api_key:
        point_suggester = GeminiPointSuggester(
            client=GeminiPointSuggestionClient(
                gemini_api_key,
                timeout_seconds=int(os.getenv("OGEN_GEMINI_TIMEOUT_SECONDS", "45")),
            ),
            config=GeminiPointSuggestionConfig(
                model=os.getenv("OGEN_GEMINI_POINT_MODEL", "gemini-2.5-flash"),
                min_points=int(os.getenv("OGEN_GEMINI_MIN_POINTS", "8")),
                max_points=int(os.getenv("OGEN_GEMINI_MAX_POINTS", "18")),
                temperature=float(os.getenv("OGEN_GEMINI_TEMPERATURE", "0.2")),
                timeout_seconds=int(os.getenv("OGEN_GEMINI_TIMEOUT_SECONDS", "45")),
            ),
            fallback_suggester=fallback_suggester,
        )
    else:
        point_suggester = LocalModelPointSuggester(
            config=LocalModelPointSuggestionConfig(
                model_path=Path(segmentation_model_path)
                if segmentation_model_path
                else None,
            ),
            fallback_suggester=fallback_suggester,
        )

    return FloorMappingService(
        floor_repository=get_floor_repository(),
        description_generator=_description_generator(),
        node_indexer=node_indexer,
        vector_cleanup=vector_cleanup,
        room_extractor=OpenCvRoomExtractor(),
        point_suggester=point_suggester,
        description_model=description_model,
        description_model_tag=description_model_tag,
    )


def get_wayfinding_service() -> WayfindingService:
    return WayfindingService(
        floor_repository=get_floor_repository(),
        localization_service=get_localization_service(),
    )
