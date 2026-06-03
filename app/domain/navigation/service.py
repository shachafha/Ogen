from app.domain.navigation.graph import FloorGraph
from app.domain.navigation.instructions import NavigationInstructionBuilder
from app.domain.navigation.models import NavigationPlan, NavigationRequest
from app.domain.navigation.router import GraphRouter


class NavigationService:
    def __init__(
        self,
        *,
        router: GraphRouter | None = None,
        instruction_builder: NavigationInstructionBuilder | None = None,
    ):
        self.router = router or GraphRouter()
        self.instruction_builder = instruction_builder or NavigationInstructionBuilder()

    def navigate(self, graph: FloorGraph, request: NavigationRequest) -> NavigationPlan:
        route = self.router.route(graph, request)
        return self.instruction_builder.build(route)
