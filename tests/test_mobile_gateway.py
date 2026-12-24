import io
import json
import ssl
import threading
import unittest
from http.cookiejar import CookieJar
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, HTTPSHandler, Request, build_opener

from openpyxl import Workbook
import mobile_server as gateway


class MobileGatewayTests(unittest.TestCase):
    def setUp(self):
        self.server = gateway.Gateway(("127.0.0.1", 0), gateway.Handler, "test-code",
                                      Path("Analytix_one_mobile.html"))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:" + str(self.server.server_port)
        self.client = build_opener(HTTPCookieProcessor(CookieJar()))

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def post(self, path, body, origin=True, content_type="application/json"):
        headers = {"Content-Type": content_type}
        if origin:
            headers["Origin"] = self.base
        return self.client.open(Request(self.base + path, data=body, headers=headers), timeout=5)

    def login(self):
        with self.post("/login", b"code=test-code", content_type="application/x-www-form-urlencoded") as r:
            self.assertIn(b"Data Visualizer Dashboard", r.read())

    def test_login_and_origin_protection(self):
        with self.assertRaises(HTTPError) as error:
            self.client.open(self.base + "/ollama/api/tags")
        self.assertEqual(error.exception.code, 401)
        with self.assertRaises(HTTPError) as error:
            self.post("/login", b"code=test-code", origin=False)
        self.assertEqual(error.exception.code, 403)
        self.login()
        with self.assertRaises(HTTPError) as error:
            self.post("/xlsx", b"bad", origin=False)
        self.assertEqual(error.exception.code, 403)

    def test_workbook_fallback(self):
        self.login()
        book = Workbook()
        book.active.title = "Sales"
        book.active.append(["Month", "Revenue"])
        book.active.append(["January", 42])
        book.create_sheet("Other").append(["Header"])
        stream = io.BytesIO()
        book.save(stream)
        with self.post("/xlsx?sheet=Sales&row=1", stream.getvalue(),
                       content_type="application/octet-stream") as response:
            data = json.load(response)
        self.assertEqual(data["columns"], ["Month", "Revenue"])
        self.assertEqual(data["rows"][0]["values"], ["January", 42])
        self.assertEqual(data["sheets"], ["Sales", "Other"])

    @unittest.skipUnless(Path(".mobile-certs/server.pem").exists(), "Local certificate not generated")
    def test_trusted_https_login(self):
        server = gateway.Gateway(("127.0.0.1", 0), gateway.Handler, "test-code",
                                 Path("Analytix_one_mobile.html"), secure=True)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(".mobile-certs/server.pem", ".mobile-certs/server-key.pem")
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            ca = ssl.DER_cert_to_PEM_cert(Path(".mobile-certs/analytix-phone-ca.cer").read_bytes())
            client = build_opener(HTTPSHandler(context=ssl.create_default_context(cadata=ca)),
                                  HTTPCookieProcessor(CookieJar()))
            base = "https://127.0.0.1:" + str(server.server_port)
            request = Request(base + "/login", data=b"code=test-code",
                              headers={"Origin": base, "Content-Type": "application/x-www-form-urlencoded"})
            with client.open(request, timeout=5) as response:
                self.assertIn(b"Data Visualizer Dashboard", response.read())
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_chat_rejects_unknown_model_and_streams_local_model(self):
        self.login()
        models = [{"name": "local:3b"}]
        with patch.object(gateway, "local_models", return_value=models):
            payload = {"model": "remote", "messages": [{"role": "user", "content": "Hello"}]}
            with self.assertRaises(HTTPError) as error:
                self.post("/ollama/api/chat", json.dumps(payload).encode())
            self.assertEqual(error.exception.code, 400)
            payload["model"] = "local:3b"
            with patch.object(gateway, "urlopen", return_value=io.BytesIO(
                b'{"message":{"content":"Hello"},"done":true}' + bytes([10]))):
                with self.post("/ollama/api/chat", json.dumps(payload).encode()) as response:
                    self.assertTrue(json.loads(response.readline())["done"])


if __name__ == "__main__":
    unittest.main()
