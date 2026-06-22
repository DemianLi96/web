from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


ATTRIBUTE_FIELDS = (
    "garment_type",
    "style",
    "material",
    "color_palette",
    "pattern",
    "season",
    "occasion",
    "consumer_profile",
    "trend_notes",
)

CONTEXT_FIELDS = ("continent", "country", "city")


def _list(value: Any) -> list[str]:
    if value is None:
        return []
    values = value if isinstance(value, list) else [value]
    result: list[str] = []
    for item in values:
        text = str(item).strip()
        if text and text.lower() not in {"unknown", "n/a", "none"}:
            result.append(text)
    return list(dict.fromkeys(result))


def _text(value: Any, default: str = "") -> str:
    if value is None:
        return default
    return str(value).strip()


@dataclass(slots=True)
class GarmentMetadata:
    description: str
    garment_type: list[str] = field(default_factory=list)
    style: list[str] = field(default_factory=list)
    material: list[str] = field(default_factory=list)
    color_palette: list[str] = field(default_factory=list)
    pattern: list[str] = field(default_factory=list)
    season: list[str] = field(default_factory=list)
    occasion: list[str] = field(default_factory=list)
    consumer_profile: list[str] = field(default_factory=list)
    trend_notes: list[str] = field(default_factory=list)
    location_context: dict[str, str] = field(default_factory=dict)
    confidence: dict[str, float] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "GarmentMetadata":
        if not isinstance(raw, dict):
            raise ValueError("Model output must be a JSON object")
        description = _text(raw.get("description") or raw.get("rich_description"))
        if not description:
            raise ValueError("Model output is missing a description")

        location = raw.get("location_context") or {}
        if not isinstance(location, dict):
            location = {}

        confidence_raw = raw.get("confidence") or {}
        confidence: dict[str, float] = {}
        if isinstance(confidence_raw, dict):
            for key, value in confidence_raw.items():
                try:
                    confidence[str(key)] = max(0.0, min(1.0, float(value)))
                except (TypeError, ValueError):
                    continue

        values = {name: _list(raw.get(name)) for name in ATTRIBUTE_FIELDS}
        return cls(
            description=description,
            **values,
            location_context={key: _text(location.get(key)) for key in CONTEXT_FIELDS},
            confidence=confidence,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()

