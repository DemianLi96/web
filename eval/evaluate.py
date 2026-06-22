from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.classifier import DemoClassifier, OpenAIClassifier  # noqa: E402


FIELDS = ("garment_type", "style", "material", "color_palette", "pattern", "occasion", "location_context")


def normalize(value: Any) -> Any:
    if isinstance(value, list):
        return {str(item).strip().casefold() for item in value}
    if isinstance(value, dict):
        return {key: str(item).strip().casefold() for key, item in value.items()}
    return str(value).strip().casefold()


def matches(expected: Any, predicted: Any) -> bool:
    left, right = normalize(expected), normalize(predicted)
    if isinstance(left, set) and isinstance(right, set):
        return bool(left.intersection(right))
    return left == right


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate structured fashion attributes")
    parser.add_argument("--mode", choices=("demo", "openai"), default="demo")
    parser.add_argument("--limit", type=int, default=0, help="Evaluate only the first N records")
    parser.add_argument("--output", type=Path, default=ROOT / "eval" / "report.json")
    args = parser.parse_args()

    labels = json.loads((ROOT / "eval" / "labels.json").read_text(encoding="utf-8"))
    if args.limit:
        labels = labels[: args.limit]
    if args.mode == "openai":
        key = os.getenv("OPENAI_API_KEY", "")
        if not key:
            raise SystemExit("OPENAI_API_KEY is required for --mode openai")
        classifier = OpenAIClassifier(key, os.getenv("OPENAI_MODEL", "gpt-4.1-mini"))
    else:
        classifier = DemoClassifier()

    totals = {field: 0 for field in FIELDS}
    correct = {field: 0 for field in FIELDS}
    errors: list[dict[str, Any]] = []
    started = time.monotonic()
    for record in labels:
        path = ROOT / "eval" / "images" / record["file"]
        if not path.exists():
            raise SystemExit("Evaluation images are missing. Run: python eval/generate_synthetic_set.py")
        context = record["expected"]["location_context"]
        predicted = classifier.classify(path, context).to_dict()
        for field in FIELDS:
            totals[field] += 1
            if matches(record["expected"][field], predicted[field]):
                correct[field] += 1
            else:
                errors.append({"id": record["id"], "field": field, "expected": record["expected"][field], "predicted": predicted[field]})

    per_attribute = {field: round(correct[field] / totals[field], 4) if totals[field] else None for field in FIELDS}
    report = {
        "benchmark": "FashionBench Mini synthetic fixture set",
        "mode": args.mode,
        "classifier": classifier.name,
        "samples": len(labels),
        "per_attribute_accuracy": per_attribute,
        "macro_accuracy": round(sum(per_attribute.values()) / len(per_attribute), 4),
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "error_count": len(errors),
        "errors": errors,
        "caveat": "Synthetic geometric cards validate the pipeline but do not estimate production fashion-image quality.",
    }
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

