import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import upload_nominas, verify_nominas


def pack(*ruts):
    return gzip.compress(b"\n".join(json.dumps(
        dict(rut=rut, activities=[], addresses=[])).encode() for rut in ruts))


class VerifyNominas(unittest.TestCase):
    def test_partition_and_identity(self):
        stats = verify_nominas.inspect_shard(pack("76997485-7", "76997485-7",
                                                 "97004000-5", "430297-K"), 485, 1000)
        self.assertEqual(stats["invalid_rut"], 1)
        self.assertEqual(stats["misplaced"], 1)
        self.assertEqual(stats["duplicates"], 1)

    @patch.object(upload_nominas, "aws")
    def test_invalid_batch_stops_before_upload(self, aws):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "v1")
            root.mkdir()
            for rut in ("76997485-7", "430297-K"):
                data = pack(rut)
                (root / "000.jsonl.gz").write_bytes(data)
                manifest = dict(version="v1", source="SII_NOMINAS_PJ", shards=1,
                                bytes=len(data), taxpayers=1)
                Path(tmp, "manifest.json").write_text(json.dumps(manifest))
                if rut == "76997485-7":
                    verify_nominas.validate_local(tmp, manifest)
                else:
                    with self.assertRaisesRegex(ValueError, "invalid_rut"):
                        upload_nominas.main([tmp, "--bucket", "test"])
            aws.assert_not_called()
