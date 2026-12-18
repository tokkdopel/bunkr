import json
import unittest
from pathlib import Path

from bunkr.api.responses import FileResponse, UploadResponse
from bunkr.api.upload import FileUpload
from bunkr.uploader import FileUploadResult


class UploadResultTests(unittest.TestCase):
    def test_result_json(self):
        upload = FileUpload.create(Path("sample.txt"), 12)
        for url in ("https://example.test/sample", None):
            with self.subTest(url=url):
                response = UploadResponse(files=[FileResponse(name=upload.name, url=url)])
                result = FileUploadResult(upload, response)
                data = json.loads(str(result))
                self.assertEqual(set(data), {"file", "result", "timestamp"})
                self.assertEqual(data["file"]["uuid"], upload.uuid)
                self.assertEqual(data["result"]["files"][0]["url"], url)
                self.assertEqual(
                    data["timestamp"], result.timestamp.isoformat().replace("+00:00", "Z")
                )
