"""Authenticated mobile gateway for Analytix One and a local Ollama service."""
import argparse
import io
import json
import secrets
import socket
import ssl
import threading
import time
import zipfile
from datetime import date, datetime, time as clock_time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
OLLAMA = "http://127.0.0.1:11434"
SESSION_SECONDS = 12 * 60 * 60


def local_models():
    with urlopen(OLLAMA + "/api/tags", timeout=8) as response:
        data = json.load(response)
    return [m for m in data.get("models", []) if m.get("name")
            and not m.get("remote_host")
            and not any(s in m["name"].lower() for s in ("cloud", "embed", "minilm", "bge-"))]


def workbook_preview(raw, sheet=None, row=None):
    from openpyxl import load_workbook
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if sum(i.file_size for i in archive.infolist()) > 150 * 1024 * 1024:
            raise ValueError("Workbook expands beyond 150 MB. Split the file.")
    book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        names = [s.title for s in book.worksheets if s.sheet_state == "visible"]
        if not names or (sheet and sheet not in names):
            raise ValueError("The selected worksheet was not found.")
        selected = sheet or (book.active.title if book.active.title in names else names[0])
        ws = book[selected]
        if ws.max_row and ws.max_row > 200000:
            raise ValueError("Workbook has too many rows. Split the file.")
        def clean(v):
            if isinstance(v, (datetime, date, clock_time)):
                return v.isoformat(sep=" ") if isinstance(v, datetime) else v.isoformat()
            return "" if v is None else v
        records = [(n, [clean(v) for v in values]) for n, values in
                   enumerate(ws.iter_rows(values_only=True), 1)
                   if any(v is not None and str(v).strip() for v in values)]
        if not records:
            raise ValueError("This worksheet is empty.")
        width = max(len(v) for _, v in records[:20])
        if row:
            index = next((i for i, (n, _) in enumerate(records) if n == row), -1)
        else:
            index = next((i for i, (_, v) in enumerate(records)
                          if sum(str(x).strip() != "" for x in v) >=
                          max(min(2, width), (width * 6 + 9) // 10)), 0)
        if index < 0:
            raise ValueError("The selected heading row is empty.")
        number, headings = records[index]
        keep = [i for i, v in enumerate(headings) if str(v).strip()][:20]
        columns, used = [], set()
        for i in keep:
            name, suffix = str(headings[i]), 1
            unique = name
            while unique in used:
                suffix += 1
                unique = f"{name} ({suffix})"
            used.add(unique)
            columns.append(unique)
        data = records[index + 1:]
        rows = []
        for n, values in data[:5000]:
            vals = [values[i] if i < len(values) else "" for i in keep]
            rows.append({"values": vals, "n": n,
                         "missing": [i for i, v in enumerate(vals) if v == ""]})
        return {"columns": columns, "rows": rows, "row_count": len(data),
                "truncated": len(data) > 5000, "notes": [],
                "sheets": names, "sheet": selected, "head": number}
    finally:
        book.close()


class Gateway(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, handler, access_key, page, secure=False):
        super().__init__(address, handler)
        self.access_key = access_key
        self.page = page
        self.secure = secure
        self.sessions = {}
        self.attempts = {}
        self.lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    server_version = "AnalytixGateway"
    def log_message(self, *args):
        pass

    def reply(self, status, body, content_type="application/json", extra=()):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode() if content_type == "application/json" else body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        for key, value in extra:
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def authenticated(self):
        jar = cookies.SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie", ""))
            token = jar["analytix_session"].value
        except (KeyError, cookies.CookieError):
            return False
        with self.server.lock:
            return self.server.sessions.get(token, 0) > time.time()

    def same_origin(self):
        origin = self.headers.get("Origin")
        if not origin:
            return False
        parsed = urlsplit(origin)
        return (parsed.scheme == ("https" if self.server.secure else "http")
                and parsed.netloc == self.headers.get("Host"))

    def reject_post(self, status, message):
        # Consume small request bodies before closing, avoiding TCP resets on Windows.
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if 0 < length <= 256 * 1024:
                self.connection.settimeout(2)
                self.rfile.read(length)
        except (ValueError, OSError):
            pass
        return self.reply(status, {"error": message})

    def login_page(self, error=""):
        self.reply(200, """<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>Analytix One sign in</title><style>
        *{box-sizing:border-box}body{margin:0;background:#edf2f9;color:#20304c;font:16px system-ui;min-height:100dvh;display:grid;place-items:center;padding:20px}
        form{width:min(100%,390px);padding:24px;background:white;border:1px solid #c9d5e6;border-radius:18px}
        h1{font-size:24px;margin:0 0 12px}input,button{width:100%;min-height:48px;border-radius:10px;font:inherit;margin-top:10px;padding:10px;border:1px solid #9bafca}
        button{background:#405b8a;color:white;border:0;font-weight:600}p{line-height:1.5}
        </style></head><body><form method="post" action="/login"><h1>Analytix One</h1>
        <p>Enter the access code shown on your computer to continue.</p>""" +
        ("<p role='alert'>Incorrect code or too many attempts. Try again later.</p>" if error else "") +
        """<label for="code">Access code</label><input id="code" name="code" type="password" required autocomplete="current-password" autocapitalize="off" spellcheck="false">
        <button type="submit">Sign in</button></form></body></html>""", "text/html; charset=utf-8")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/", "/login"):
            if not self.authenticated():
                return self.login_page()
            if path == "/login":
                return self.reply(303, b"", extra=(("Location", "/"),))
            return self.reply(200, self.server.page.read_bytes(), "text/html; charset=utf-8")
        if not self.authenticated():
            return self.reply(401, {"error": "Sign in again."})
        if path == "/ollama/api/tags":
            try:
                return self.reply(200, {"models": local_models()})
            except (OSError, ValueError, URLError):
                return self.reply(503, {"error": "Start Ollama on the computer."})
        return self.reply(404, {"error": "Not found"})

    def do_POST(self):
        target = urlsplit(self.path)
        if not self.same_origin():
            return self.reject_post(403, "Invalid request origin.")
        if target.path != "/login" and not self.authenticated():
            return self.reject_post(401, "Sign in again.")
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            length = -1
        limit = 100 * 1024 * 1024 if target.path == "/xlsx" else 256 * 1024
        if length < 0 or length > limit:
            return self.reply(413, {"error": "Request is too large."})
        self.connection.settimeout(60)
        try:
            body = self.rfile.read(length)
            if len(body) != length:
                return self.reply(400, {"error": "Incomplete request."})
            if target.path == "/login":
                ip = self.client_address[0]
                with self.server.lock:
                    now = time.time()
                    recent = [t for t in self.server.attempts.get(ip, []) if t > now - 60]
                    supplied = parse_qs(body.decode()).get("code", [""])[0]
                    valid = len(recent) < 10 and secrets.compare_digest(supplied, self.server.access_key)
                    self.server.attempts[ip] = recent + [now]
                    if valid:
                        token = secrets.token_urlsafe(32)
                        self.server.sessions = {k: v for k, v in self.server.sessions.items() if v > now}
                        self.server.sessions[token] = now + SESSION_SECONDS
                if not valid:
                    return self.login_page(True)
                cookie = f"analytix_session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_SECONDS}"
                if self.server.secure:
                    cookie += "; Secure"
                return self.reply(303, b"", extra=(("Set-Cookie", cookie), ("Location", "/")))
            if target.path == "/xlsx":
                query = parse_qs(target.query)
                row = int(query["row"][0]) if "row" in query else None
                result = workbook_preview(body, query.get("sheet", [None])[0], row)
                return self.reply(200, result)
            if target.path == "/ollama/api/chat":
                payload = json.loads(body)
                if not isinstance(payload, dict) or payload.get("model") not in {m["name"] for m in local_models()}:
                    return self.reply(400, {"error": "Choose an installed local model."})
                messages = payload.get("messages")
                if not isinstance(messages, list) or not all(isinstance(m, dict) and
                        m.get("role") in ("system", "user", "assistant") and isinstance(m.get("content"), str)
                        for m in messages):
                    return self.reply(400, {"error": "Invalid chat messages."})
                request = Request(OLLAMA + "/api/chat",
                                  data=json.dumps({"model": payload["model"], "messages": messages,
                                                   "stream": True}).encode(),
                                  headers={"Content-Type": "application/json"})
                with urlopen(request, timeout=300) as upstream:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    try:
                        for line in upstream:
                            self.wfile.write(line)
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                self.close_connection = True
                return
            return self.reply(404, {"error": "Not found"})
        except (ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
            return self.reply(400, {"error": str(exc) or "Invalid request."})
        except (OSError, URLError, HTTPError, ImportError):
            return self.reply(503, {"error": "Service unavailable. Check Ollama and the spreadsheet dependency."})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lan", action="store_true", help="Listen on the local network")
    parser.add_argument("--cert", help="Trusted TLS certificate PEM")
    parser.add_argument("--key", help="TLS private key PEM")
    parser.add_argument("--allow-insecure-lan", action="store_true",
                        help="Explicitly permit unencrypted access on a trusted private network")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if bool(args.cert) != bool(args.key):
        parser.error("Provide both --cert and --key.")
    if args.lan and not args.cert and not args.allow_insecure_lan:
        parser.error("LAN access requires TLS or explicit --allow-insecure-lan.")
    # Generate the mobile edition from the checked-in dashboard.
    import build_mobile
    page = ROOT / "Analytix_one_mobile.html"
    if not page.exists():
        parser.error("Build Analytix_one_mobile.html first.")
    key = secrets.token_urlsafe(18)
    server = Gateway(("0.0.0.0" if args.lan else "127.0.0.1", args.port), Handler, key, page, bool(args.cert))
    if args.cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(args.cert, args.key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    scheme = "https" if args.cert else "http"
    print(f"Analytix One: {scheme}://127.0.0.1:{args.port}/", flush=True)
    if args.lan:
        try:
            addresses = {a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
        except OSError:
            addresses = set()
        for address in sorted(addresses):
            if not address.startswith("127."):
                print(f"Phone address: {scheme}://{address}:{args.port}/", flush=True)
        if not args.cert:
            print("WARNING: LAN traffic and access codes are unencrypted. Use only on a trusted private network.", flush=True)
    print(f"Access code: {key}\nKeep this window open. Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
