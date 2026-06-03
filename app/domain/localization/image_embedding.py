import math
import os
from pathlib import Path
from typing import Protocol


class ImageEmbedder(Protocol):
    def encode_file(self, image_path: Path) -> list[float]:
        ...


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return float("-inf")

    numerator = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0 or right_norm == 0:
        return float("-inf")
    return numerator / (left_norm * right_norm)


class DINOv2ImageEmbedder:
    """Local image embedder backed by DINOv2 for retrieval-time similarity."""

    def __init__(self, model_name: str = "dinov2_vits14"):
        import torch
        from PIL import Image
        from torchvision import transforms

        self._torch = torch
        self._image_cls = Image.Image
        self.model_name = model_name
        self.device = self._select_device(torch)
        os.environ.setdefault("TORCH_HOME", str(Path(".torch").resolve()))
        self._model = torch.hub.load("facebookresearch/dinov2", model_name)
        self._model.eval().to(self.device)
        self._transform = transforms.Compose(
            [
                transforms.Resize(256, interpolation=transforms.InterpolationMode.BICUBIC),
                transforms.CenterCrop(224),
                transforms.ToTensor(),
                transforms.Normalize(
                    mean=(0.485, 0.456, 0.406),
                    std=(0.229, 0.224, 0.225),
                ),
            ]
        )

    def encode_file(self, image_path: Path) -> list[float]:
        from PIL import Image

        image = Image.open(image_path).convert("RGB")
        tensor = self._transform(image).unsqueeze(0).to(self.device)
        with self._torch.inference_mode():
            embedding = self._model(tensor)
        return embedding.squeeze(0).detach().cpu().tolist()

    def _select_device(self, torch):
        if torch.cuda.is_available():
            return "cuda"
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            return "mps"
        return "cpu"
