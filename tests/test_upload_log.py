import asyncio
import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bunkr.logger import setup_logger


class UploadLogTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_results_are_written_once(self):
        asyncio.get_running_loop().set_debug(False)
        records = [f'{{"id":{i}}}' for i in range(100)]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with (
                patch.object(Path, "cwd", return_value=folder),
                patch("bunkr.logger.logging.getLogger", return_value=logging.Logger("test")),
            ):
                async with setup_logger() as write_result:
                    for record in records:
                        write_result(record)

            (log,) = (folder / "bunkr_uploader_logs").glob("*.results.jsonl")
            self.assertCountEqual(log.read_text(encoding="utf-8").splitlines(), records)
