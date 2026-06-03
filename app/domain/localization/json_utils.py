import json
from typing import Any


class JsonResponseParser:
    @staticmethod
    def parse_object(raw_text: str) -> dict[str, Any]:
        text = raw_text.strip()
        if text.startswith("```json"):
            text = text[len("```json") :]
        if text.startswith("```"):
            text = text[len("```") :]
        if text.endswith("```"):
            text = text[:-3]

        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("Model response did not contain JSON.")
        return json.loads(text[start : end + 1].strip())
