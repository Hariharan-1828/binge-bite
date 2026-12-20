"""Run Binge Bite on your laptop:  python local.py"""
import base64
import os
import pathlib
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).parent
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text("utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.lstrip().startswith("#") and value.strip():
            os.environ.setdefault(key.strip(), value.strip())
sys.path.insert(0, str(ROOT / "src"))
import app  # noqa: E402


class Server(BaseHTTPRequestHandler):
    def run(self):
        size = min(int(self.headers.get("content-length") or 0), 10000)
        out = app.handler({"rawPath": self.path.split("?")[0], "body": self.rfile.read(size).decode("utf-8", "replace"),
                           "requestContext": {"http": {"method": self.command}}})
        data = base64.b64decode(out["body"]) if out.get("isBase64Encoded") else out["body"].encode()
        self.send_response(out["statusCode"])
        for k, v in out["headers"].items():
            self.send_header(k, v)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = run

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    print(f"Binge Bite: http://localhost:{port}")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            print(f"Other phones on the same Wi-Fi: http://{s.getsockname()[0]}:{port}")
    except OSError:
        pass
    print("AI agent:", "ON, " + os.environ["MODEL_ID"] if os.environ.get("MODEL_ID") else "OFF (add MODEL_ID to .env). Sample plans will be used.")
    ThreadingHTTPServer(("0.0.0.0", port), Server).serve_forever()
