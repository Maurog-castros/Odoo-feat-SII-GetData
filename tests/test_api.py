import json
import unittest

from api.passenger_wsgi import application


class ApiTests(unittest.TestCase):
    def test_routes(self):
        for method, path, code in [
            ("GET", "/", 200), ("GET", "/api/v1/health", 200),
            ("HEAD", "/api/v1/health", 200), ("POST", "/api/v1/health", 405),
            ("GET", "/missing", 404),
        ]:
            with self.subTest(method=method, path=path):
                status = []
                body = b"".join(application(
                    {"REQUEST_METHOD": method, "PATH_INFO": path},
                    lambda line, headers: status.append(int(line.split()[0])),
                ))
                self.assertEqual(status, [code])
                if method == "HEAD":
                    self.assertEqual(body, b"")
                elif path == "/api/v1/health" and code == 200:
                    self.assertEqual(json.loads(body)["status"], "ok")
                    self.assertTrue(json.loads(body)["revision"])
