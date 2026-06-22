import os

from app.server import serve


if __name__ == "__main__":
    serve(os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "8000")))

