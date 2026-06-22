from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import threading
import uuid
from datetime import date
from email.parser import BytesParser
from email.policy import default
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .classifier import ClassificationError, Classifier, classifier_from_env
from .models import GarmentMetadata
from .repository import FILTER_FIELDS, Repository


ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = ROOT / "app" / "static"
DEFAULT_DATA_DIR = ROOT / "data"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


def _seed(repo: Repository) -> None:
    if repo.list_items():
        return
    samples = [
        ("scarlet-dress.svg", "Scarlet column dress", "Dress", "Minimal", "Red", "Evening", "Paris", "France", "Europe", "Maya Chen", "2026-05-12"),
        ("indigo-denim.svg", "Indigo patchwork jacket", "Jacket", "Streetwear", "Indigo", "Everyday", "Tokyo", "Japan", "Asia", "Noah Williams", "2026-04-23"),
        ("sage-knit.svg", "Sage sculptural knit", "Knitwear", "Artisanal", "Sage", "Everyday", "Copenhagen", "Denmark", "Europe", "Maya Chen", "2025-11-07"),
        ("ochre-coat.svg", "Ochre belted coat", "Coat", "Tailored", "Ochre", "Workwear", "Milan", "Italy", "Europe", "Iris Okafor", "2026-02-18"),
        ("blue-shirt.svg", "Blue striped overshirt", "Shirt", "Utility", "Blue", "Everyday", "New York", "United States", "North America", "Noah Williams", "2025-09-05"),
        ("violet-skirt.svg", "Violet pleated skirt", "Skirt", "Romantic", "Violet", "Occasion", "Lagos", "Nigeria", "Africa", "Iris Okafor", "2026-03-30"),
    ]
    for filename, title, garment, style, color, occasion, city, country, continent, designer, captured in samples:
        metadata = GarmentMetadata(
            description=f"{title} with a confident silhouette and considered proportion, photographed as a field inspiration reference.",
            garment_type=[garment], style=[style], material=["Mixed fiber"], color_palette=[color],
            pattern=["Striped" if "striped" in title.lower() else "Solid"], season=["Transitional"],
            occasion=[occasion], consumer_profile=["Design-conscious adult"],
            trend_notes=["Expressive proportion", "Material-led color"],
            location_context={"continent": continent, "country": country, "city": city},
        )
        item = repo.create_item(
            image_url=f"/static/demo/{filename}", original_name=filename, metadata=metadata,
            context=metadata.location_context, captured_at=captured, designer=designer, ai_provider="curated-demo",
        )
        if garment in {"Knitwear", "Jacket"}:
            repo.update_annotations(item["id"], ["review for AW27", "texture"], "Explore construction details in the next materials review.")


class AppServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        repository: Repository,
        classifier: Classifier,
        upload_dir: Path,
    ) -> None:
        self.repository = repository
        self.classifier = classifier
        self.upload_dir = upload_dir
        super().__init__(address, RequestHandler)


class RequestHandler(BaseHTTPRequestHandler):
    server: AppServer
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        if os.getenv("APP_SILENT") != "1":
            super().log_message(fmt, *args)

    def _json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"error": message})

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Invalid Content-Length") from exc
        if length > MAX_UPLOAD_BYTES:
            raise ValueError("Request is too large")
        try:
            value = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError as exc:
            raise ValueError("Request body must be valid JSON") from exc
        if not isinstance(value, dict):
            raise ValueError("Request body must be a JSON object")
        return value

    def _multipart(self) -> tuple[dict[str, str], dict[str, Any]]:
        content_type = self.headers.get("Content-Type", "")
        if not content_type.startswith("multipart/form-data"):
            raise ValueError("Upload must use multipart/form-data")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Invalid Content-Length") from exc
        if length <= 0 or length > MAX_UPLOAD_BYTES:
            raise ValueError("Upload must be between 1 byte and 10 MB")
        body = self.rfile.read(length)
        message = BytesParser(policy=default).parsebytes(
            f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode() + body
        )
        fields: dict[str, str] = {}
        upload: dict[str, Any] = {}
        for part in message.iter_parts():
            name = part.get_param("name", header="content-disposition")
            if not name:
                continue
            filename = part.get_filename()
            data = part.get_payload(decode=True) or b""
            if filename:
                upload = {"filename": filename, "content_type": part.get_content_type(), "data": data}
            else:
                fields[name] = data.decode(part.get_content_charset() or "utf-8", errors="replace").strip()
        if not upload:
            raise ValueError("No image file was provided")
        return fields, upload

    def _serve_file(self, root: Path, relative: str) -> None:
        candidate = (root / unquote(relative).lstrip("/")).resolve()
        try:
            candidate.relative_to(root.resolve())
        except ValueError:
            self._error(HTTPStatus.NOT_FOUND, "Not found")
            return
        if not candidate.is_file():
            self._error(HTTPStatus.NOT_FOUND, "Not found")
            return
        data = candidate.read_bytes()
        mime = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=3600")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self._json(HTTPStatus.OK, {"status": "ok", "classifier": self.server.classifier.name})
            return
        if parsed.path == "/api/items":
            query = parse_qs(parsed.query)
            filters = {field: query.get(field, []) for field in FILTER_FIELDS if query.get(field)}
            items = self.server.repository.list_items(query.get("search", [""])[0], filters)
            self._json(HTTPStatus.OK, {"items": items, "total": len(items)})
            return
        if parsed.path == "/api/filters":
            self._json(HTTPStatus.OK, {"filters": self.server.repository.filter_options()})
            return
        if match := re.fullmatch(r"/api/items/(\d+)", parsed.path):
            try:
                self._json(HTTPStatus.OK, self.server.repository.get_item(int(match.group(1))))
            except KeyError:
                self._error(HTTPStatus.NOT_FOUND, "Item not found")
            return
        if parsed.path.startswith("/uploads/"):
            self._serve_file(self.server.upload_dir, parsed.path.removeprefix("/uploads/"))
            return
        if parsed.path.startswith("/static/"):
            self._serve_file(STATIC_DIR, parsed.path.removeprefix("/static/"))
            return
        if parsed.path in {"/", "/index.html"}:
            self._serve_file(STATIC_DIR, "index.html")
            return
        self._error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/upload":
            self._error(HTTPStatus.NOT_FOUND, "Not found")
            return
        saved: Path | None = None
        try:
            fields, upload = self._multipart()
            mime = str(upload["content_type"]).lower()
            if mime not in ALLOWED_TYPES:
                raise ValueError("Supported image types: JPEG, PNG, WebP, and GIF")
            if not upload["data"]:
                raise ValueError("The uploaded image is empty")
            safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", Path(upload["filename"]).stem).strip("-")[:60] or "image"
            stored_name = f"{uuid.uuid4().hex[:12]}-{safe_stem}{ALLOWED_TYPES[mime]}"
            self.server.upload_dir.mkdir(parents=True, exist_ok=True)
            saved = self.server.upload_dir / stored_name
            saved.write_bytes(upload["data"])

            context = {key: fields.get(key, "")[:100] for key in ("continent", "country", "city")}
            captured_at = fields.get("captured_at") or date.today().isoformat()
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", captured_at):
                raise ValueError("Captured date must use YYYY-MM-DD")
            metadata = self.server.classifier.classify(saved, context)
            item = self.server.repository.create_item(
                image_url=f"/uploads/{stored_name}", original_name=str(upload["filename"])[:255],
                metadata=metadata, context=context, captured_at=captured_at,
                designer=fields.get("designer", "")[:100], ai_provider=self.server.classifier.name,
            )
            self._json(HTTPStatus.CREATED, item)
        except ValueError as exc:
            if saved:
                saved.unlink(missing_ok=True)
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except ClassificationError as exc:
            if saved:
                saved.unlink(missing_ok=True)
            self._error(HTTPStatus.BAD_GATEWAY, str(exc))
        except Exception:
            if saved:
                saved.unlink(missing_ok=True)
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "The upload could not be processed")

    def do_PATCH(self) -> None:
        path = urlparse(self.path).path
        match = re.fullmatch(r"/api/items/(\d+)/annotations", path)
        if not match:
            self._error(HTTPStatus.NOT_FOUND, "Not found")
            return
        try:
            payload = self._read_json()
            tags = payload.get("tags", [])
            if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
                raise ValueError("tags must be a list of strings")
            notes = payload.get("notes", "")
            if not isinstance(notes, str):
                raise ValueError("notes must be a string")
            item = self.server.repository.update_annotations(int(match.group(1)), tags, notes)
            self._json(HTTPStatus.OK, item)
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except KeyError:
            self._error(HTTPStatus.NOT_FOUND, "Item not found")


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    *,
    data_dir: str | Path | None = None,
    classifier: Classifier | None = None,
    seed_demo: bool = True,
) -> AppServer:
    data = Path(data_dir or os.getenv("DATA_DIR", DEFAULT_DATA_DIR)).resolve()
    data.mkdir(parents=True, exist_ok=True)
    repo = Repository(data / "fashion.db")
    if seed_demo:
        _seed(repo)
    return AppServer((host, port), repo, classifier or classifier_from_env(), data / "uploads")


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    server = create_server(host, port, seed_demo=os.getenv("SEED_DEMO", "1") != "0")
    print(f"Threadline is running at http://{host}:{server.server_address[1]}")
    print(f"Classifier: {server.classifier.name}. Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Threadline.")
    finally:
        server.server_close()

