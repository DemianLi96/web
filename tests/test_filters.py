import tempfile
import unittest
from pathlib import Path

from app.models import GarmentMetadata
from app.repository import Repository


class RepositoryFilterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Repository(Path(self.temp.name) / "test.db")
        self._add("Paris coat", "Coat", "Paris", "France", "Europe", "2026-01-18", "Ari", ["runway"])
        self._add("Tokyo denim", "Jacket", "Tokyo", "Japan", "Asia", "2025-09-03", "Bo", ["texture"])
        self._add("Paris dress", "Dress", "Paris", "France", "Europe", "2025-02-11", "Bo", ["embroidery"])

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _add(self, description, garment, city, country, continent, captured, designer, tags) -> None:
        item = self.repo.create_item(
            image_url="/test.png", original_name="test.png",
            metadata=GarmentMetadata(
                description=description, garment_type=[garment], style=["Contemporary"],
                location_context={"city": city, "country": country, "continent": continent},
            ),
            context={"city": city, "country": country, "continent": continent},
            captured_at=captured, designer=designer, ai_provider="test",
        )
        self.repo.update_annotations(item["id"], tags, f"Notes about {description}")

    def test_combines_location_and_time_filters_with_and_semantics(self) -> None:
        results = self.repo.list_items(filters={"continent": ["Europe"], "year": ["2025"], "month": ["02"]})
        self.assertEqual([item["description"] for item in results], ["Paris dress"])

    def test_allows_or_values_within_one_filter(self) -> None:
        results = self.repo.list_items(filters={"city": ["Paris", "Tokyo"], "designer": ["Ari"]})
        self.assertEqual([item["description"] for item in results], ["Paris coat"])

    def test_search_includes_ai_metadata_and_user_annotations(self) -> None:
        self.assertEqual(len(self.repo.list_items(search="texture")), 1)
        self.assertEqual(self.repo.list_items(search="texture")[0]["context"]["city"], "Tokyo")
        self.assertEqual(len(self.repo.list_items(search="contemporary paris")), 2)

    def test_filter_options_are_dynamic_and_counted(self) -> None:
        options = self.repo.filter_options()
        city_counts = {option["value"]: option["count"] for option in options["city"]}
        self.assertEqual(city_counts, {"Paris": 2, "Tokyo": 1})
        self.assertEqual({option["value"] for option in options["year"]}, {"2025", "2026"})
        self.assertEqual({option["value"] for option in options["tags"]}, {"runway", "texture", "embroidery"})


if __name__ == "__main__":
    unittest.main()

