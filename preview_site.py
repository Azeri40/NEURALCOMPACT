"""Read-only demonstration of the packaged site. Uses the Python standard library."""

import argparse
import json
import mimetypes
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent
ROUTES = json.loads((ROOT / "preview/routes.json").read_text(encoding="utf-8"))
TYPES = {
    ".js": "text/javascript",
    ".css": "text/css",
    ".woff2": "font/woff2",
    ".svg": "image/svg+xml",
}


class Preview(BaseHTTPRequestHandler):
    def do_GET(self):
        route = unquote(urlsplit(self.path).path)
        value = ROUTES.get(route)
        if value is None:
            self.send_error(404)
            return
        filename = None
        if isinstance(value, list) and len(value) == 2 and not route.endswith("/code"):
            path = (ROOT / value[0]).resolve()
            if not path.is_relative_to(ROOT) or not path.is_file():
                self.send_error(404)
                return
            filename = value[1]
            content = path.read_bytes()
            mime = (
                TYPES.get(path.suffix)
                or mimetypes.guess_type(str(path))[0]
                or "application/octet-stream"
            )
            if path.name == "index.html":
                content = content.replace(
                    b"<body>",
                    b'<body><div style="background:#eaf59c;text-align:center;padding:7px;font:13px system-ui;color:#171717">Team 17 &middot; Saved results preview &middot; Use the full lab for AI chat, retraining and new simulations</div>',
                )
        else:
            content = json.dumps(value).encode()
            mime = "application/json"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        self.send_error(405, "Preview only. Start the full lab to run this action.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=3017)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Preview) as server:
        url = f"http://127.0.0.1:{server.server_port}/devices"
        print("Open", url, "in your browser. Press Ctrl+C to stop.", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
