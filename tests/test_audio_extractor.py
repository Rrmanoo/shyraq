"""Unit tests for AudioExtractor."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
import wave

# Ensure video_multimodal_pipeline is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.audio.extractor import AudioExtractor


class TestAudioExtractor(unittest.TestCase):
    def setUp(self):
        self.extractor = AudioExtractor(sample_rate=16000, channels=1)
        self.workspace_dir = Path(__file__).resolve().parent.parent
        # Locate sample video in workspace or all_video_examples
        mp4_files = list(self.workspace_dir.glob("*.mp4")) + list((self.workspace_dir / "all_video_examples").glob("*.mp4"))
        self.sample_video = mp4_files[0] if mp4_files else None

    def test_audio_extractor_init(self):
        self.assertEqual(self.extractor.sample_rate, 16000)
        self.assertEqual(self.extractor.channels, 1)
        self.assertIsNotNone(self.extractor.ffmpeg_bin)

    def test_file_not_found(self):
        with self.assertRaises(FileNotFoundError):
            self.extractor.extract("non_existent_video.mp4", "out.wav")

    def test_sample_video_extraction(self):
        if not self.sample_video or not self.sample_video.is_file():
            self.skipTest("Sample MP4 file not found in workspace.")

        with tempfile.TemporaryDirectory() as tmpdir:
            out_wav = Path(tmpdir) / "extracted.wav"
            res_path = self.extractor.extract(self.sample_video, out_wav)

            self.assertTrue(res_path.exists())
            self.assertGreater(res_path.stat().st_size, 1000)

            # Validate WAV format: 16kHz, mono, 16-bit
            with wave.open(str(res_path), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getframerate(), 16000)
                self.assertEqual(wf.getsampwidth(), 2)  # 16-bit = 2 bytes


if __name__ == "__main__":
    unittest.main()
