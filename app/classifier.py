from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Protocol

from .models import ATTRIBUTE_FIELDS, GarmentMetadata


class ClassificationError(RuntimeError):
    pass


def parse_model_output(value: str | dict[str, Any]) -> GarmentMetadata:
    """Parse plain/fenced/noisy JSON returned by a multimodal model."""
    if isinstance(value, dict):
        return GarmentMetadata.from_dict(value)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Model output is empty")

    candidate = value.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", candidate, re.S | re.I)
    if fenced:
        candidate = fenced.group(1)
    else:
        start, end = candidate.find("{"), candidate.rfind("}")
        if start >= 0 and end > start:
            candidate = candidate[start : end + 1]
    try:
        raw = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Model output is not valid JSON: {exc.msg}") from exc
    return GarmentMetadata.from_dict(raw)


class Classifier(Protocol):
    name: str

    def classify(self, image_path: Path, context: dict[str, str]) -> GarmentMetadata: ...


class DemoClassifier:
    """Deterministic offline classifier for demos/tests, never presented as a trained model."""

    name = "local-demo"

    TYPE_WORDS = {
        "dress": "Dress",
        "gown": "Dress",
        "jacket": "Jacket",
        "blazer": "Blazer",
        "coat": "Coat",
        "shirt": "Shirt",
        "blouse": "Blouse",
        "skirt": "Skirt",
        "trouser": "Trousers",
        "trousers": "Trousers",
        "pants": "Trousers",
        "denim": "Jeans",
        "jeans": "Jeans",
        "sweater": "Knitwear",
        "knit": "Knitwear",
        "hoodie": "Hoodie",
    }
    COLOR_WORDS = {
        "red": "Red",
        "blue": "Blue",
        "green": "Green",
        "black": "Black",
        "white": "White",
        "cream": "Cream",
        "pink": "Pink",
        "orange": "Orange",
        "purple": "Purple",
        "yellow": "Yellow",
        "navy": "Navy",
    }
    STYLE_WORDS = {
        "minimal": "Minimal", "streetwear": "Streetwear", "street": "Streetwear",
        "tailored": "Tailored", "romantic": "Romantic", "utility": "Utility",
        "artisanal": "Artisanal", "contemporary": "Contemporary",
    }
    MATERIAL_WORDS = {
        "denim": "Denim", "cotton": "Cotton", "wool": "Wool", "silk": "Silk",
        "linen": "Linen", "leather": "Leather", "knit": "Knit",
    }
    OCCASION_WORDS = {
        "evening": "Evening", "everyday": "Everyday", "workwear": "Workwear",
        "occasion": "Occasion", "travel": "Travel",
    }

    def classify(self, image_path: Path, context: dict[str, str]) -> GarmentMetadata:
        words = re.sub(r"[^a-z0-9]+", " ", image_path.stem.lower()).split()
        garment = next((v for k, v in self.TYPE_WORDS.items() if k in words), "Garment")
        colors = [v for k, v in self.COLOR_WORDS.items() if k in words] or ["Neutral"]
        pattern = "Striped" if "stripe" in words or "striped" in words else "Solid"
        style = next((v for k, v in self.STYLE_WORDS.items() if k in words), "Contemporary")
        material = next((v for k, v in self.MATERIAL_WORDS.items() if k in words), "Unspecified")
        occasion = next((v for k, v in self.OCCASION_WORDS.items() if k in words), "Everyday")
        city = context.get("city", "").strip()
        where = f" captured in {city}" if city else ""
        return GarmentMetadata(
            description=f"A {style.lower()} {garment.lower()} in {', '.join(colors).lower()}{where}. "
            "Offline demo metadata is inferred from the filename and supplied context.",
            garment_type=[garment],
            style=[style],
            material=[] if material == "Unspecified" else [material],
            color_palette=colors,
            pattern=[pattern],
            season=["All season"],
            occasion=[occasion],
            consumer_profile=["Design-conscious adult"],
            trend_notes=["Versatile wardrobe styling"],
            location_context={key: context.get(key, "") for key in ("continent", "country", "city")},
            confidence={name: 0.35 for name in ATTRIBUTE_FIELDS},
        )


class OpenAIClassifier:
    """Responses API adapter using only urllib so the app has no SDK dependency."""

    name = "openai-vision"
    endpoint = "https://api.openai.com/v1/responses"

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

    @staticmethod
    def _schema() -> dict[str, Any]:
        array = {"type": "array", "items": {"type": "string"}}
        properties: dict[str, Any] = {"description": {"type": "string"}}
        properties.update({name: array for name in ATTRIBUTE_FIELDS})
        properties["location_context"] = {
            "type": "object",
            "properties": {k: {"type": "string"} for k in ("continent", "country", "city")},
            "required": ["continent", "country", "city"],
            "additionalProperties": False,
        }
        properties["confidence"] = {
            "type": "object",
            "properties": {name: {"type": "number", "minimum": 0, "maximum": 1} for name in ATTRIBUTE_FIELDS},
            "required": list(ATTRIBUTE_FIELDS),
            "additionalProperties": False,
        }
        return {
            "type": "object",
            "properties": properties,
            "required": ["description", *ATTRIBUTE_FIELDS, "location_context", "confidence"],
            "additionalProperties": False,
        }

    def classify(self, image_path: Path, context: dict[str, str]) -> GarmentMetadata:
        mime = mimetypes.guess_type(image_path.name)[0] or "image/jpeg"
        encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
        prompt = (
            "You are a careful fashion archivist. Describe the visible garment and return structured metadata. "
            "Use short controlled-vocabulary phrases. Do not infer protected traits. Use empty arrays when an "
            f"attribute is not visually supportable. Capture context supplied by the user: {json.dumps(context)}"
        )
        payload = {
            "model": self.model,
            "input": [{
                "role": "user",
                "content": [
                    {"type": "input_text", "text": prompt},
                    {"type": "input_image", "image_url": f"data:{mime};base64,{encoded}"},
                ],
            }],
            "text": {"format": {
                "type": "json_schema",
                "name": "garment_metadata",
                "strict": True,
                "schema": self._schema(),
            }},
        }
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                result = json.load(response)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise ClassificationError(f"Vision API returned HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ClassificationError(f"Vision API request failed: {exc}") from exc

        for output in result.get("output", []):
            for content in output.get("content", []):
                if content.get("type") == "output_text" and content.get("text"):
                    return parse_model_output(content["text"])
        raise ClassificationError("Vision API response contained no structured text output")


def classifier_from_env() -> Classifier:
    mode = os.getenv("CLASSIFIER_MODE", "demo").strip().lower()
    if mode == "openai":
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key:
            raise RuntimeError("CLASSIFIER_MODE=openai requires OPENAI_API_KEY")
        return OpenAIClassifier(key, os.getenv("OPENAI_MODEL", "gpt-4.1-mini"))
    if mode != "demo":
        raise RuntimeError("CLASSIFIER_MODE must be 'demo' or 'openai'")
    return DemoClassifier()
