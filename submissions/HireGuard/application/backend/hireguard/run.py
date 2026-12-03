import json
import os
import socket
import sys
from contextlib import closing
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from dotenv import load_dotenv
import uvicorn


HOST = "127.0.0.1"
PORT = 8000


def _is_hireguard_running() -> bool:
    try:
        with closing(HTTPConnection(HOST, PORT, timeout=2)) as connection:
            connection.request("GET", "/openapi.json")
            response = connection.getresponse()
            return response.status == 200 and json.loads(response.read(262144))["info"]["title"] == "HireGuard"
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return False


def main() -> int:
    url = f"http://{HOST}:{PORT}"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        reuse_option = getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR)
        listener.setsockopt(socket.SOL_SOCKET, reuse_option, 1)
        # Reserve the port before FastAPI's lifespan opens and recovers the job store.
        try:
            listener.bind((HOST, PORT))
        except OSError as error:
            if _is_hireguard_running():
                print(f"HireGuard is already running at {url}")
                return 0
            print(f"Could not start HireGuard at {url}. {error}", file=sys.stderr)
            return 1

        root = Path(__file__).resolve().parents[2]
        load_dotenv(root / ".env")
        os.environ.setdefault("OTEL_SDK_DISABLED", "true")
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(root / ".hg-tools" / "playwright"))
        config = uvicorn.Config("hireguard.app:create_app", factory=True, host=HOST, port=PORT, workers=1)
        server = uvicorn.Server(config)
        print(f"Starting HireGuard at {url}", flush=True)
        server.run(sockets=[listener])
        return 0 if server.started else 1


if __name__ == "__main__":
    raise SystemExit(main())

