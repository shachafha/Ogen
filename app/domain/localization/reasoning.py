import json
from typing import Protocol

from app.domain.localization.json_utils import JsonResponseParser
from app.domain.localization.models import (
    NodeDescription,
    ReasoningResult,
    RetrievalResult,
)


class TextReasoningClient(Protocol):
    def complete(self, *, model: str, messages: list[dict[str, str]]) -> str:
        ...


class OpenAIReasoningClient:
    def __init__(self, api_key: str):
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key)

    def complete(self, *, model: str, messages: list[dict[str, str]]) -> str:
        response = self._client.chat.completions.create(model=model, messages=messages)
        if getattr(response, "usage", None):
            usage = response.usage
            print(
                "Tokens used: "
                f"prompt={usage.prompt_tokens}, "
                f"completion={usage.completion_tokens}, "
                f"total={usage.total_tokens}"
            )
        return response.choices[0].message.content or ""


class LocalizationReasoner:
    """Final candidate-constrained LLM reasoning step."""

    def __init__(self, *, client: TextReasoningClient, model: str):
        self.client = client
        self.model = model

    def reason(
        self,
        *,
        query_description: dict,
        retrieval: RetrievalResult,
        relative_locations_text: str,
    ) -> ReasoningResult:
        messages = self._build_messages(
            query_description=query_description,
            retrieval=retrieval,
            relative_locations_text=relative_locations_text,
        )
        raw_response = self.client.complete(model=self.model, messages=messages)
        parsed = JsonResponseParser.parse_object(raw_response)
        return ReasoningResult(
            identified_location=str(parsed.get("identified_location", "")),
            facing_direction=str(parsed.get("facing_direction", "")).lower(),
            reasoning=str(parsed.get("reasoning", "")),
            full_answer=str(parsed.get("full_answer", raw_response)),
            raw_response=raw_response,
        )

    def _build_messages(
        self,
        *,
        query_description: dict,
        retrieval: RetrievalResult,
        relative_locations_text: str,
    ) -> list[dict[str, str]]:
        top_nodes = [
            candidate.description
            for candidate in retrieval.top_candidates
            if candidate.description is not None
        ]

        print(
            "Top nodes: "
            + ", ".join(f"{node.location} {node.direction}" for node in top_nodes)
        )

        prompt = self._build_prompt(
            query_description=query_description,
            relative_locations_text=relative_locations_text,
            top_nodes=top_nodes,
        )
        messages = [{"role": "user", "content": prompt}]

        for node in top_nodes:
            node_chunk = json.dumps(node.to_record(), ensure_ascii=False, indent=2)
            messages.append({"role": "user", "content": f"Node metadata:\n{node_chunk}"})

        messages.append(
            {
                "role": "user",
                "content": (
                    "Return strict JSON only:\n"
                    "{\n"
                    '  "identified_location": <numbers only>,\n'
                    '  "facing_direction": <north|south|east|west>,\n'
                    '  "reasoning": "<brief explanation>",\n'
                    '  "full_answer": "<short restatement of the prediction>"\n'
                    "}"
                ),
            }
        )
        return messages

    def _build_prompt(
        self,
        *,
        query_description: dict,
        relative_locations_text: str,
        top_nodes: list[NodeDescription],
    ) -> str:
        template = (
            "You help blind and visually impaired people localize themselves on a building floor. "
            "You are given a query image description, relative floor relationships, and metadata for candidate nodes. "
            "Use the candidate evidence carefully and focus on stable, permanent visual cues.\n\n"
            "Relative locations:\n[RELATIVE]\n\n"
            "Query image description:\n[QUERY]\n\n"
            "Candidate node metadata will follow in separate messages.\n\n"
            "You may only answer with one of these candidates: [CHOICES]"
        )

        return (
            template.replace("[RELATIVE]", relative_locations_text)
            .replace("[QUERY]", json.dumps(query_description, ensure_ascii=False))
            .replace(
                "[CHOICES]",
                str([f"{node.location} {node.direction}" for node in top_nodes]),
            )
        )
