import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from app.classifier import DemoClassifier
from app.server import create_server


PNG_1X1 = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360f8cfc000000301010018dd8db10000000049454e44ae426082"
)


def multipart(fields: dict[str, str], filename: str, data: bytes) -> tuple[bytes, str]:
    boundary = "----ThreadlineTestBoundary"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            value.encode(), b"\r\n",
        ])
    chunks.extend([
        f"--{boundary}\r\n".encode(),
        f'Content-Disposition: form-data; name="image"; filename="{filename}"\r\n'.encode(),
        b"Content-Type: image/png\r\n\r\n", data, b"\r\n", f"--{boundary}--\r\n".encode(),
    ])
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


class UploadClassifyFilterE2ETests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.server = create_server("127.0.0.1", 0, data_dir=self.temp.name, classifier=DemoClassifier(), seed_demo=False)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def request(self, path: str, method: str = "GET", body: bytes | None = None, headers: dict | None = None):
        request = urllib.request.Request(self.base + path, data=body, method=method, headers=headers or {})
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.load(response)

    def test_upload_classify_then_filter_by_location_and_time(self) -> None:
        body, content_type = multipart(
            {"designer": "Maya Chen", "captured_at": "2026-06-21", "continent": "Europe", "country": "France", "city": "Paris"},
            "red_dress.png", PNG_1X1,
        )
        status, created = self.request("/api/upload", "POST", body, {"Content-Type": content_type})
        self.assertEqual(status, 201)
        self.assertEqual(created["attributes"]["garment_type"], ["Dress"])
        self.assertEqual(created["attributes"]["color_palette"], ["Red"])
        self.assertEqual(created["context"]["city"], "Paris")

        _, filtered = self.request("/api/items?city=Paris&year=2026&garment_type=Dress")
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["items"][0]["designer"], "Maya Chen")

        _, excluded = self.request("/api/items?country=Japan")
        self.assertEqual(excluded["total"], 0)

        payload = json.dumps({"tags": ["embroidered neckline"], "notes": "Revisit artisan construction."}).encode()
        status, updated = self.request(
            f'/api/items/{created["id"]}/annotations', "PATCH", payload, {"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["annotations"]["tags"], ["embroidered neckline"])
        _, searched = self.request("/api/items?search=artisan%20construction")
        self.assertEqual(searched["total"], 1)


if __name__ == "__main__":
    unittest.main()

