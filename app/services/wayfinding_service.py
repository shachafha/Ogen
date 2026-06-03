from dataclasses import dataclass
from typing import Any, Protocol

from app.domain.navigation import (
    NavigationPlan,
    NavigationRequest,
    NavigationService,
    NavigationTarget,
)
from app.repositories.floor_repository import FloorRepository


class ImageLocalizer(Protocol):
    def localize_from_image(
        self,
        *,
        floor_id: str,
        filename: str,
        content: bytes,
        include_distance: bool = False,
    ) -> dict[str, Any]:
        ...


@dataclass(frozen=True)
class WayfindingRequest:
    floor_id: str
    image_filename: str
    image_content: bytes
    target: NavigationTarget
    include_distance: bool = False


@dataclass(frozen=True)
class WayfindingResult:
    floor_id: str
    localization: dict[str, Any]
    navigation: NavigationPlan

    def to_dict(self) -> dict[str, Any]:
        payload = self.navigation.to_dict()
        payload["localization"] = self.localization
        payload["flow"] = "image -> localization -> node -> navigation -> instructions"
        return payload


class WayfindingService:
    """Orchestrates unknown-start navigation from a live image."""

    def __init__(
        self,
        *,
        floor_repository: FloorRepository,
        localization_service: ImageLocalizer,
        navigation_service: NavigationService | None = None,
    ):
        self.floor_repository = floor_repository
        self.localization_service = localization_service
        self.navigation_service = navigation_service or NavigationService()

    def navigate_from_image(self, request: WayfindingRequest) -> WayfindingResult:
        localization = self.localization_service.localize_from_image(
            floor_id=request.floor_id,
            filename=request.image_filename,
            content=request.image_content,
            include_distance=request.include_distance,
        )
        current_node_id = self._localized_node_id(localization)
        current_facing_direction = self._localized_direction(localization)

        graph = self.floor_repository.load_graph(request.floor_id)
        navigation = self.navigation_service.navigate(
            graph,
            NavigationRequest(
                floor_id=request.floor_id,
                current_node_id=current_node_id,
                target=request.target,
                current_facing_direction=current_facing_direction,
            ),
        )

        return WayfindingResult(
            floor_id=request.floor_id,
            localization=localization,
            navigation=navigation,
        )

    def _localized_node_id(self, localization: dict[str, Any]) -> str:
        prediction = localization.get("prediction", {})
        node_id = prediction.get("node_id")
        if node_id:
            return str(node_id)

        location = prediction.get("location")
        if location in (None, ""):
            raise ValueError("Localization result did not include a node id or location.")
        return f"node_{location}"

    def _localized_direction(self, localization: dict[str, Any]) -> str | None:
        prediction = localization.get("prediction", {})
        direction = prediction.get("facing_direction")
        return str(direction) if direction else None
