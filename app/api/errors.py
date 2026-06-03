from fastapi import HTTPException

from app.domain.navigation.graph import NavigationGraphError
from app.domain.navigation.router import NoRouteError
from app.domain.floor.room_extraction import RoomExtractionDependencyError
from app.repositories.floor_repository import RepositoryError
from app.services.floor_mapping_service import MappingConfigurationError
from app.services.localization_service import LocalizationConfigurationError


def to_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, NoRouteError):
        return HTTPException(
            status_code=404,
            detail={"code": "no_route_found", "message": str(exc), "details": {}},
        )
    if isinstance(exc, NavigationGraphError):
        return HTTPException(
            status_code=400,
            detail={"code": "invalid_graph", "message": str(exc), "details": {}},
        )
    if isinstance(exc, RepositoryError):
        return HTTPException(
            status_code=404,
            detail={"code": "floor_asset_not_found", "message": str(exc), "details": {}},
        )
    if isinstance(exc, LocalizationConfigurationError):
        return HTTPException(
            status_code=501,
            detail={
                "code": "localization_not_configured",
                "message": str(exc),
                "details": {},
            },
        )
    if isinstance(exc, MappingConfigurationError):
        return HTTPException(
            status_code=501,
            detail={
                "code": "mapping_not_configured",
                "message": str(exc),
                "details": {},
            },
        )
    if isinstance(exc, RoomExtractionDependencyError):
        return HTTPException(
            status_code=501,
            detail={
                "code": "room_extraction_not_configured",
                "message": str(exc),
                "details": {},
            },
        )
    return HTTPException(
        status_code=500,
        detail={"code": "internal_error", "message": str(exc), "details": {}},
    )
