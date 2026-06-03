import base64
import mimetypes
from pathlib import Path
from typing import Protocol

from app.domain.localization.json_utils import JsonResponseParser


class VisionDescriptionClient(Protocol):
    def describe_image(
        self,
        *,
        model: str,
        prompt: str,
        image_bytes: bytes,
        mime_type: str,
    ) -> str:
        ...


class OpenAIVisionDescriptionClient:
    def __init__(self, api_key: str):
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key)

    def describe_image(
        self,
        *,
        model: str,
        prompt: str,
        image_bytes: bytes,
        mime_type: str,
    ) -> str:
        encoded = base64.b64encode(image_bytes).decode("utf-8")
        response = self._client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{mime_type};base64,{encoded}"},
                        },
                    ],
                }
            ],
        )
        return response.choices[0].message.content or ""


class ImageDescriptionGenerator:
    def __init__(
        self,
        *,
        client: VisionDescriptionClient,
        model: str,
        prompt_path: Path,
    ):
        self.client = client
        self.model = model
        self.prompt_path = prompt_path

    def describe_file(self, image_path: Path) -> dict:
        mime_type = mimetypes.guess_type(image_path.name)[0] or "image/jpeg"
        prompt = f"{self.prompt_path.read_text(encoding='utf-8').strip()}\n\nImage filename: {image_path.name}"
        raw = self.client.describe_image(
            model=self.model,
            prompt=prompt,
            image_bytes=image_path.read_bytes(),
            mime_type=mime_type,
        )
        return JsonResponseParser.parse_object(raw)
