from app.domain.navigation.models import FinalApproach, InstructionStep, NavigationPlan, Route


class NavigationInstructionBuilder:
    """Builds deterministic route instructions from graph route segments."""

    def build(self, route: Route) -> NavigationPlan:
        steps = []
        for index, segment in enumerate(route.segments, start=1):
            instruction = self._segment_instruction(segment)
            steps.append(
                InstructionStep(
                    sequence=index,
                    instruction=instruction,
                    from_node_id=segment.from_node_id,
                    to_node_id=segment.to_node_id,
                    direction=segment.direction,
                    distance_m=segment.distance_m,
                    approx_steps=segment.approx_steps,
                    turn_hint=segment.turn_hint,
                )
            )

        if route.final_approach is not None:
            steps.append(self._final_approach_step(len(steps) + 1, route.final_approach))

        overview = self._overview(route, steps)
        return NavigationPlan(
            floor_id=route.floor_id,
            route=route,
            overview=overview,
            steps=steps,
        )

    def _segment_instruction(self, segment) -> str:
        prefix = ""
        if segment.turn_hint and segment.turn_hint != "continue straight":
            prefix = f"{segment.turn_hint.capitalize()}, then "

        return (
            f"{prefix}continue {segment.direction} from {segment.from_node_id} "
            f"to {segment.to_node_id} for about {segment.approx_steps} steps."
        )

    def _final_approach_step(self, sequence: int, final_approach: FinalApproach) -> InstructionStep:
        return InstructionStep(
            sequence=sequence,
            instruction=final_approach.instruction,
            from_node_id=final_approach.from_node_id,
            direction=final_approach.direction_hint,
        )

    def _overview(self, route: Route, steps: list[InstructionStep]) -> str:
        if not steps:
            return f"You are already at {route.target.label}."

        target = route.target.node_id or route.target.label
        return (
            f"Route from {route.start_node_id} to {target}: "
            f"{len(route.segments)} graph segment(s), "
            f"{route.total_graph_distance_m:.2f} meters on the graph."
        )
