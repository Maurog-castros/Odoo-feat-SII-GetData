import io
import json
import unittest
from unittest.mock import patch

from api import passenger_wsgi as api


class MockTests(unittest.TestCase):
    def test_formats(self):
        for value in ("99.000.014-k", "CL99000014K", " 99 000 014 - K "):
            self.assertEqual(api.normalize(value), "99000014-K")
        for value in (None, "", "99000001-0", "99..000.001-8", "99000001--8"):
            self.assertIsNone(api.normalize(value))
        for value in api.MOCKS:
            self.assertEqual(api.normalize(value), value)

    def request(self, rut):
        body = json.dumps({"rut": rut}).encode()
        env = {"PATH_INFO": "/api/v1/mock/contribuyentes", "REQUEST_METHOD": "POST",
               "CONTENT_LENGTH": str(len(body)), "wsgi.input": io.BytesIO(body)}
        return int(api.query(env, None)[0][:3])

    @patch.object(api, "lookup")
    def test_rejected_before_taxpayer_lookup(self, lookup):
        for value in ("", "99000001-0", "invalid"):
            self.assertEqual(self.request(value), 400)
        self.assertEqual(self.request("99000002-6"), 404)
        lookup.assert_not_called()

    @patch.object(api, "lookup")
    def test_lookup(self, lookup):
        lookup.return_value = {"mock": True, "rut": "99000014-K"}
        self.assertEqual(self.request("99.000.014-k"), 200)
        self.assertEqual(lookup.call_args.args[1], "99000014-K")
