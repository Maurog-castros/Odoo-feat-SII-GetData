import io
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from api.admin import digest, panel


class AdminTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.key = "admin_" + secrets.token_urlsafe(32)
        (self.directory / "admin.sha256").write_text(digest(self.key))
        self.cookie = ""

    def request(self, path="/admin", origin="https://getcontribuyentes.maurocastro.cl", **fields):
        body = urlencode(fields).encode()
        env = {"HTTP_HOST": "getcontribuyentes.maurocastro.cl", "HTTP_COOKIE": self.cookie,
               "HTTP_ORIGIN": origin, "PATH_INFO": path, "wsgi.url_scheme": "https",
               "REQUEST_METHOD": "POST" if fields else "GET", "CONTENT_LENGTH": str(len(body)),
               "wsgi.input": io.BytesIO(body)}
        def start(status, headers):
            self.code = int(status[:3])
            self.headers = dict(headers)
        self.page = b"".join(panel(env, start, directory=self.directory, reader=lambda: []))
        return self.code

    def test_private(self):
        self.assertEqual(self.request(), 200)
        self.assertNotIn(b"Consumo de la API", self.page)
        self.assertEqual(self.request("/admin/login", key="gc_test_" + secrets.token_urlsafe(32)), 401)
        self.assertEqual(self.request("/admin/login", origin="https://example.org", key=self.key), 403)
        (self.directory / "admin.sha256").unlink()
        self.assertEqual(self.request(), 404)

    def test_secure_session(self):
        self.assertEqual(self.request("/admin/login", key=self.key), 303)
        cookie = self.headers["Set-Cookie"]
        for flag in ("__Host-", "Secure", "HttpOnly", "SameSite=Strict"):
            self.assertIn(flag, cookie)
        self.cookie = cookie.split(";")[0]
        self.request()
        self.assertIn(b"Consumo de la API", self.page)
        self.assertEqual(self.request("/admin/logout", csrf="invalid"), 403)
        with patch("api.admin.time.time", return_value=9999999999):
            self.request()
            self.assertNotIn(b"Consumo de la API", self.page)
