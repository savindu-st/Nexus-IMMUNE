"""Phase 0 UI placeholder.

The product UI arrives in Phase 8. This page exists so the Compose skeleton has a real
process with a health check, and it calls only the Query API (not the database, domain or
adapters).
"""

from __future__ import annotations

import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = b"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>IMMUNE</title>
<style>
body{font-family:ui-sans-serif,system-ui,sans-serif;background:#0b1120;color:#e2e8f0;
display:grid;place-items:center;min-height:100vh;margin:0}
main{max-width:34rem;padding:2rem;border:1px solid #1e293b;border-radius:12px;background:#0f172a}
h1{margin:0 0 .5rem;font-size:1.5rem}p{line-height:1.6;color:#94a3b8}
code{color:#38bdf8}
</style></head><body><main>
<h1>IMMUNE</h1>
<p>Phase 0 foundation is running. This is a placeholder; the triage UI arrives in Phase 8
and will call only the versioned Query API.</p>
<p>Gateway: <code id="api">http://localhost:8000</code></p>
<p>Health: <code>/healthz</code> | Readiness: <code>/readyz</code></p>
</main></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/healthz":
            body = b'{"status":"ok","service":"immune-ui"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
        else:
            body = PAGE
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    port = int(os.getenv("IMMUNE_UI_PORT", "8501"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
