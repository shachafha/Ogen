import json
import math
from typing import Protocol

from app.domain.localization.json_utils import JsonResponseParser
from app.domain.localization.models import DistanceEstimate, NodeDescription, QueryDescription
from app.domain.localization.reasoning import TextReasoningClient


class DistanceEstimator(Protocol):
    def estimate(
        self,
        *,
        node_description: NodeDescription,
        query_description: QueryDescription,
    ) -> DistanceEstimate:
        ...


class LlmDistanceEstimator:
    def __init__(self, *, client: TextReasoningClient, model: str):
        self.client = client
        self.model = model

    def estimate(
        self,
        *,
        node_description: NodeDescription,
        query_description: QueryDescription,
    ) -> DistanceEstimate:
        raw_response = self.client.complete(
            model=self.model,
            messages=[
                {
                    "role": "user",
                    "content": self._build_prompt(node_description, query_description),
                }
            ],
        )
        parsed = JsonResponseParser.parse_object(raw_response)

        distance_m = self._optional_float(parsed.get("distance_m", parsed.get("distance", "")))
        confidence = self._optional_float(parsed.get("confidence"))
        key_cues = parsed.get("key_cues", [])
        if not isinstance(key_cues, list):
            key_cues = [str(key_cues)]

        return DistanceEstimate(
            distance_m=distance_m,
            relative_location=str(
                parsed.get(
                    "relative_location",
                    parsed.get("relative location of query to node image", ""),
                )
            ),
            confidence=confidence,
            reason=str(parsed.get("reason", "")),
            key_cues=[str(item) for item in key_cues],
        )

    def _build_prompt(
        self,
        node_description: NodeDescription,
        query_description: QueryDescription,
    ) -> str:
        return (
            "You are a visual localization expert. You will receive textual DESCRIPTIONS of "
            "two images of the same corridor taken from different camera positions.\n"
            "- NODE description = anchor view\n"
            "- QUERY description = current view\n\n"
            "Goal: estimate the physical forward/backward distance between the query camera "
            "and the node camera in meters along the axis of the FINAL facing direction.\n"
            "There is only one direction axis to use: the returned facing direction.\n"
            "- Positive distance means the query is FORWARD along that facing direction.\n"
            "- Negative distance means the query is BACKWARD along that facing direction.\n"
            "Examples:\n"
            '- facing_direction="north", distance_m=2.0 means 2 meters north of the node.\n'
            '- facing_direction="south", distance_m=-2.0 also means 2 meters north of the node.\n\n'
            "Important instructions:\n"
            "- Use only distinctive and reliable overlapping features.\n"
            "- Do not rely on repetitive or ambiguous features such as generic doors.\n"
            "- Leverage any `distance_from_camera_m` values in the descriptions.\n"
            "- Compare how far the same distinctive features appear in each description.\n"
            "- If no distinctive features overlap, make the best estimate you can and say so.\n\n"
            "NODE description:\n"
            f"{json.dumps(node_description.description, ensure_ascii=False)}\n\n"
            "QUERY description:\n"
            f"{json.dumps(query_description.description, ensure_ascii=False)}\n\n"
            "Return strict JSON only in this form:\n"
            "{\n"
            '  "distance_m": <number>,\n'
            '  "axis_explanation": "<short phrase like forward/backward along facing axis>",\n'
            '  "reason": "<short explanation>",\n'
            '  "confidence": <0..1 number>,\n'
            '  "key_cues": ["cue1", "cue2"]\n'
            "}"
        )

    @staticmethod
    def _optional_float(value) -> float | None:
        try:
            parsed = float(value)
            if math.isnan(parsed):
                return None
            return parsed
        except (TypeError, ValueError):
            return None
