"""New uploads enter the same analysis worker that generates TTS."""

import asyncio
import io
import threading
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import UploadFile
from web import server


class UploadTest(unittest.TestCase):
    def test_new_video_is_saved_and_queued_for_analysis(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "all_video_examples").mkdir()
            upload = UploadFile(file=io.BytesIO(b"sample-video"), filename="new_video.mp4")
            started = threading.Event()
            with patch.object(server, "WORKSPACE_DIR", root), patch.object(
                server, "_run_pipeline_worker", side_effect=lambda *args: started.set()
            ) as worker:
                result = asyncio.run(server.start_analysis(
                    filename=None, strategy="adaptive", threshold=27.0,
                    interval=2.5, file=upload,
                ))
                self.assertTrue(started.wait(2))
            self.assertEqual(result, {"status": "started", "video": "new_video.mp4"})
            self.assertEqual((root / "all_video_examples" / "new_video.mp4").read_bytes(), b"sample-video")
            worker.assert_called_once()


if __name__ == "__main__":
    unittest.main()
