"""Unit tests for FrameSampler."""

from pathlib import Path
import sys
import tempfile
import unittest

# Ensure video_multimodal_pipeline is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.vision.frame_sampler import FrameSampler, SampledFrame


class TestFrameSampler(unittest.TestCase):
    def setUp(self):
        self.workspace_dir = Path(__file__).resolve().parent.parent
        mp4_files = list(self.workspace_dir.glob("*.mp4")) + list((self.workspace_dir / "all_video_examples").glob("*.mp4"))
        self.sample_video = mp4_files[0] if mp4_files else None

    def test_missing_video_raises(self):
        sampler = FrameSampler(strategy="fixed_fps", fixed_interval_seconds=1.0)
        with self.assertRaises(FileNotFoundError):
            sampler.sample_frames("missing_video.mp4", "some_dir")

    def test_fixed_fps_sampling(self):
        if not self.sample_video:
            self.skipTest("Sample MP4 file not found in workspace.")

        with tempfile.TemporaryDirectory() as tmpdir:
            sampler = FrameSampler(
                strategy="fixed_fps",
                fixed_interval_seconds=5.0,
                max_image_width=480,
                jpeg_quality=75,
            )
            frames = sampler.sample_frames(self.sample_video, tmpdir)

            self.assertGreater(len(frames), 0)
            first_frame = frames[0]
            self.assertIsInstance(first_frame, SampledFrame)
            self.assertTrue(first_frame.image_path.exists())
            self.assertLessEqual(first_frame.width, 480)
            self.assertGreater(len(first_frame.base64_data), 100)

    def test_adaptive_sampling(self):
        if not self.sample_video:
            self.skipTest("Sample MP4 file not found in workspace.")

        with tempfile.TemporaryDirectory() as tmpdir:
            sampler = FrameSampler(
                strategy="adaptive",
                scene_threshold=30.0,
                max_image_width=480,
            )
            frames = sampler.sample_frames(self.sample_video, tmpdir)
            self.assertGreater(len(frames), 0)


if __name__ == "__main__":
    unittest.main()
