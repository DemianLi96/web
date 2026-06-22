import json
import unittest

from app.classifier import parse_model_output


class ParseModelOutputTests(unittest.TestCase):
    def test_parses_fenced_json_and_normalizes_scalar_fields(self) -> None:
        raw = {
            "description": "A cropped indigo denim jacket with contrast topstitching.",
            "garment_type": "Jacket",
            "style": ["Streetwear", "Utility"],
            "material": "Denim",
            "color_palette": ["Indigo", "Cream"],
            "pattern": "Solid",
            "season": "Transitional",
            "occasion": ["Everyday"],
            "consumer_profile": "Design-conscious adult",
            "trend_notes": ["Cropped proportions"],
            "location_context": {"continent": "Asia", "country": "Japan", "city": "Tokyo"},
            "confidence": {"garment_type": 1.3, "material": "0.84", "pattern": "bad"},
        }
        result = parse_model_output(f"Here is the result:\n```json\n{json.dumps(raw)}\n```")
        self.assertEqual(result.garment_type, ["Jacket"])
        self.assertEqual(result.style, ["Streetwear", "Utility"])
        self.assertEqual(result.location_context["city"], "Tokyo")
        self.assertEqual(result.confidence["garment_type"], 1.0)
        self.assertEqual(result.confidence["material"], 0.84)
        self.assertNotIn("pattern", result.confidence)

    def test_rejects_missing_description(self) -> None:
        with self.assertRaisesRegex(ValueError, "description"):
            parse_model_output({"garment_type": ["Dress"]})

    def test_rejects_non_json_text(self) -> None:
        with self.assertRaisesRegex(ValueError, "valid JSON"):
            parse_model_output("The garment appears to be a coat.")


if __name__ == "__main__":
    unittest.main()

