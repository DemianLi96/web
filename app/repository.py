from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

from .models import ATTRIBUTE_FIELDS, CONTEXT_FIELDS, GarmentMetadata, utc_now


FILTER_FIELDS = (*ATTRIBUTE_FIELDS, *CONTEXT_FIELDS, "year", "month", "designer", "tags")


class Repository:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def session(self):
        connection = self.connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.session() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    image_url TEXT NOT NULL,
                    original_name TEXT NOT NULL,
                    description TEXT NOT NULL,
                    attributes_json TEXT NOT NULL,
                    context_json TEXT NOT NULL,
                    captured_at TEXT NOT NULL,
                    designer TEXT NOT NULL DEFAULT '',
                    ai_provider TEXT NOT NULL,
                    user_tags_json TEXT NOT NULL DEFAULT '[]',
                    user_notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_items_captured ON items(captured_at);
                CREATE INDEX IF NOT EXISTS idx_items_designer ON items(designer);
                """
            )

    @staticmethod
    def _row_to_item(row: sqlite3.Row) -> dict[str, Any]:
        attributes = json.loads(row["attributes_json"])
        context = json.loads(row["context_json"])
        captured = row["captured_at"]
        return {
            "id": row["id"],
            "image_url": row["image_url"],
            "original_name": row["original_name"],
            "description": row["description"],
            "attributes": attributes,
            "context": context,
            "captured_at": captured,
            "year": captured[:4] if len(captured) >= 4 else "",
            "month": captured[5:7] if len(captured) >= 7 else "",
            "designer": row["designer"],
            "ai_provider": row["ai_provider"],
            "annotations": {"tags": json.loads(row["user_tags_json"]), "notes": row["user_notes"]},
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def create_item(
        self,
        *,
        image_url: str,
        original_name: str,
        metadata: GarmentMetadata,
        context: dict[str, str],
        captured_at: str,
        designer: str,
        ai_provider: str,
    ) -> dict[str, Any]:
        now = utc_now()
        attributes = {field: getattr(metadata, field) for field in ATTRIBUTE_FIELDS}
        merged_context = {field: context.get(field) or metadata.location_context.get(field, "") for field in CONTEXT_FIELDS}
        with self._lock, self.session() as db:
            cursor = db.execute(
                """INSERT INTO items
                (image_url, original_name, description, attributes_json, context_json, captured_at,
                 designer, ai_provider, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    image_url,
                    original_name,
                    metadata.description,
                    json.dumps(attributes, ensure_ascii=False),
                    json.dumps(merged_context, ensure_ascii=False),
                    captured_at,
                    designer.strip(),
                    ai_provider,
                    now,
                    now,
                ),
            )
            item_id = cursor.lastrowid
        return self.get_item(int(item_id))

    def get_item(self, item_id: int) -> dict[str, Any]:
        with self.session() as db:
            row = db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise KeyError(item_id)
        return self._row_to_item(row)

    def update_annotations(self, item_id: int, tags: Iterable[str], notes: str) -> dict[str, Any]:
        clean_tags = list(dict.fromkeys(tag.strip() for tag in tags if tag.strip()))[:20]
        with self._lock, self.session() as db:
            cursor = db.execute(
                "UPDATE items SET user_tags_json = ?, user_notes = ?, updated_at = ? WHERE id = ?",
                (json.dumps(clean_tags, ensure_ascii=False), notes.strip()[:4000], utc_now(), item_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(item_id)
        return self.get_item(item_id)

    @staticmethod
    def _values(item: dict[str, Any], field: str) -> list[str]:
        if field in ATTRIBUTE_FIELDS:
            return [str(v) for v in item["attributes"].get(field, [])]
        if field in CONTEXT_FIELDS:
            value = item["context"].get(field, "")
            return [str(value)] if value else []
        if field == "tags":
            return [str(v) for v in item["annotations"]["tags"]]
        value = item.get(field, "")
        return [str(value)] if value else []

    def list_items(self, search: str = "", filters: dict[str, list[str]] | None = None) -> list[dict[str, Any]]:
        with self.session() as db:
            rows = db.execute("SELECT * FROM items ORDER BY created_at DESC, id DESC").fetchall()
        items = [self._row_to_item(row) for row in rows]
        filters = filters or {}
        for field, selected in filters.items():
            if field not in FILTER_FIELDS or not selected:
                continue
            needles = {value.casefold() for value in selected}
            items = [
                item for item in items
                if needles.intersection(value.casefold() for value in self._values(item, field))
            ]
        terms = [term.casefold() for term in search.split() if term.strip()]
        if terms:
            def searchable(item: dict[str, Any]) -> str:
                values = [
                    item["description"], item["designer"], item["annotations"]["notes"],
                    *item["annotations"]["tags"], *item["context"].values(),
                ]
                for field in ATTRIBUTE_FIELDS:
                    values.extend(item["attributes"].get(field, []))
                return " ".join(str(value) for value in values).casefold()
            items = [item for item in items if all(term in searchable(item) for term in terms)]
        return items

    def filter_options(self) -> dict[str, list[dict[str, Any]]]:
        items = self.list_items()
        options: dict[str, list[dict[str, Any]]] = {}
        for field in FILTER_FIELDS:
            counts: dict[str, int] = {}
            canonical: dict[str, str] = {}
            for item in items:
                for value in self._values(item, field):
                    key = value.casefold()
                    canonical.setdefault(key, value)
                    counts[key] = counts.get(key, 0) + 1
            options[field] = [
                {"value": canonical[key], "count": counts[key]}
                for key in sorted(counts, key=lambda k: (-counts[k], canonical[k].casefold()))
            ]
        return options
