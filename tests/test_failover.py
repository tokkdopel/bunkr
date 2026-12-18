import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiohttp import ClientResponseError, RequestInfo
from multidict import CIMultiDict, CIMultiDictProxy
from yarl import URL

from bunkr import progress
from bunkr.api import BunkrAPI, _create_chunk_form
from bunkr.api.upload import FileUpload
from bunkr.config import Config
from bunkr.uploader import BunkrUploader

FIRST = URL("https://first.example/api/")
SECOND = URL("https://second.example/api/")
THIRD = URL("https://third.example/api/")
OK = {"success": True}
SAME_NODE = {"success": True, "url": str(FIRST)}
NEW_NODE = {"success": True, "url": str(SECOND)}


def http_error(status):
    request = RequestInfo(FIRST / "upload", "POST", CIMultiDictProxy(CIMultiDict()))
    return ClientResponseError(request, (), status=status)


class FailoverTests(unittest.IsolatedAsyncioTestCase):
    async def run_upload(self, data, replies, **options):
        client = BunkrUploader(Config(token="test", delay=0, chunk_size=2, **options))
        request = AsyncMock(side_effect=replies)
        info = SimpleNamespace(chunkSize=SimpleNamespace(max=2))
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(BunkrAPI, "check", new=AsyncMock(return_value=info)),
            patch.object(BunkrAPI, "_request_json", new=request),
            patch("bunkr.api._create_chunk_form", wraps=_create_chunk_form) as make_form,
            progress.new_progress(),
            self.assertLogs("bunkr.uploader", level="ERROR"),
        ):
            path = Path(tmp) / "sample"
            path.write_bytes(data)
            result = await client._upload(FileUpload.create(path), FIRST)
        destinations = [call.args[0] for call in request.await_args_list]
        chunks = [(call.args[1].index, call.args[1].data) for call in make_form.call_args_list]
        return result.success, destinations, chunks

    async def test_direct_502_switches_node(self):
        self.assertEqual(
            await self.run_upload(b"a", [http_error(502), NEW_NODE, OK]),
            (True, [FIRST / "upload", "node", SECOND / "upload"], []),
        )

    async def test_repeated_node_does_not_waste_the_next_upload(self):
        self.assertEqual(
            await self.run_upload(b"a", [http_error(502), SAME_NODE, NEW_NODE, OK]),
            (True, [FIRST / "upload", "node", "node", SECOND / "upload"], []),
        )

    async def test_only_node_available_has_bounded_lookup(self):
        self.assertEqual(
            await self.run_upload(b"a", [http_error(502), SAME_NODE, SAME_NODE, SAME_NODE, OK]),
            (True, [FIRST / "upload", "node", "node", "node", FIRST / "upload"], []),
        )

    async def test_chunk_502_restarts_from_first_byte(self):
        self.assertEqual(
            await self.run_upload(b"abcd", [OK, http_error(502), NEW_NODE, OK, OK, OK]),
            (
                True,
                [FIRST / "upload"] * 2
                + ["node", SECOND / "upload", SECOND / "upload", SECOND / "upload/finishchunks"],
                [(0, b"ab"), (1, b"cd"), (0, b"ab"), (1, b"cd")],
            ),
        )

    async def test_finish_502_restarts_file(self):
        self.assertEqual(
            await self.run_upload(b"abc", [OK, OK, http_error(502), NEW_NODE, OK, OK, OK]),
            (
                True,
                [
                    FIRST / "upload",
                    FIRST / "upload",
                    FIRST / "upload/finishchunks",
                    "node",
                    SECOND / "upload",
                    SECOND / "upload",
                    SECOND / "upload/finishchunks",
                ],
                [(0, b"ab"), (1, b"c"), (0, b"ab"), (1, b"c")],
            ),
        )

    async def test_default_allows_three_attempts(self):
        third_node = {"success": True, "url": str(THIRD)}
        for success in (True, False):
            with self.subTest(success=success):
                replies = [http_error(502), NEW_NODE, http_error(502), third_node]
                replies.append(OK if success else http_error(502))
                self.assertEqual(
                    await self.run_upload(b"a", replies),
                    (
                        success,
                        [FIRST / "upload", "node", SECOND / "upload", "node", THIRD / "upload"],
                        [],
                    ),
                )

    async def test_no_discovery_after_last_attempt(self):
        self.assertEqual(
            await self.run_upload(b"a", [http_error(502), NEW_NODE, http_error(502)], retries=2),
            (False, [FIRST / "upload", "node", SECOND / "upload"], []),
        )

    async def test_other_status_retries_same_node(self):
        self.assertEqual(
            await self.run_upload(b"a", [http_error(503), OK]),
            (True, [FIRST / "upload"] * 2, []),
        )
        self.assertEqual(
            await self.run_upload(b"abc", [http_error(503), OK, OK, OK]),
            (
                True,
                [FIRST / "upload"] * 3 + [FIRST / "upload/finishchunks"],
                [(0, b"ab"), (0, b"ab"), (1, b"c")],
            ),
        )
