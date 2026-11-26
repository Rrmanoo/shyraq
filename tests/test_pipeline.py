"""Integration and schema validation tests for the pipeline."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

# Ensure video_multimodal_pipeline is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.config import PipelineConfig
from src.audio.api_asr import AudioASRClient, SpeechSegment, WordTimestamp
from src.vision.api_vl import FrameDescription
from src.fusion.aligner import TimelineAligner
from src.fusion.summarizer import MultimodalSummarizer, PipelineOutput


class TestPipelineComponents(unittest.TestCase):
    def setUp(self):
        self.config_path = (
            Path(__file__).resolve().parent.parent / "configs" / "pipeline_config.yaml"
        )

    def test_config_loading(self):
        self.assertTrue(self.config_path.exists())
        with patch.dict("os.environ", {"TILQAZYNA_API_KEY": "test-key"}):
            cfg = PipelineConfig.from_yaml(self.config_path)
        self.assertEqual(cfg.audio.sample_rate, 16000)
        self.assertEqual(cfg.audio.channels, 1)
        self.assertEqual(cfg.asr.model, "til-asr")
        self.assertEqual(cfg.vision.model, "qwen")
        self.assertEqual(cfg.tts.model, "til-tts")
        self.assertEqual(cfg.tts.api_key, "test-key")

    def test_speech_segment_grouping(self):
        client = AudioASRClient()
        words = [
            WordTimestamp(word="Hello,", start=0.0, end=0.4),
            WordTimestamp(word="world.", start=0.4, end=0.8),
            WordTimestamp(word="Next", start=1.5, end=1.8),
            WordTimestamp(word="sentence.", start=1.8, end=2.4),
        ]
        segments = client._group_words_into_segments(words, "Hello, world. Next sentence.", 2.5)

        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0].text, "Hello, world.")
        self.assertEqual(segments[0].start_time, 0.0)
        self.assertEqual(segments[0].end_time, 0.8)
        self.assertEqual(segments[1].text, "Next sentence.")
        self.assertEqual(segments[1].start_time, 1.5)
        self.assertEqual(segments[1].end_time, 2.4)

    def test_timeline_alignment(self):
        aligner = TimelineAligner(window_margin_seconds=0.5)

        segments = [
            SpeechSegment(start_time=1.0, end_time=3.0, text="First speech segment"),
            SpeechSegment(start_time=5.0, end_time=7.0, text="Second speech segment"),
        ]

        frames = [
            FrameDescription(frame_index=0, timestamp=1.5, description="Person standing at podium"),
            FrameDescription(frame_index=1, timestamp=5.5, description="Chart displaying metrics"),
        ]

        events = aligner.align(segments, frames, total_duration=8.0)
        self.assertEqual(len(events), 2)
        self.assertIn("podium", events[0].visual_description)
        self.assertIn("Chart", events[1].visual_description)

    def test_output_json_and_markdown_schema(self):
        summarizer = MultimodalSummarizer()

        metadata = {
            "filename": "test_meeting.mp4",
            "duration_seconds": 12.5,
            "fps": 30.0,
            "asr_model": "tilqazyna/til-asr",
            "vlm_model": "tilqazyna/qwen",
        }

        timeline = [
            {
                "start_time": 0.0,
                "end_time": 4.5,
                "spoken_text": "Welcome to the presentation.",
                "visual_description": "Presenter standing before slide.",
                "alignment_notes": "Speaker intro aligned with title slide.",
            }
        ]

        output = PipelineOutput(
            metadata=metadata,
            timeline=timeline,
            overall_summary="A brief presentation overview.",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            json_file = Path(tmpdir) / "output.json"
            md_file = Path(tmpdir) / "report.md"

            summarizer.export_json(output, json_file)
            summarizer.export_markdown_report(output, md_file)

            self.assertTrue(json_file.exists())
            self.assertTrue(md_file.exists())

            # Verify JSON schema conformance
            import json
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            self.assertIn("metadata", data)
            self.assertIn("timeline", data)
            self.assertIn("overall_summary", data)
            self.assertEqual(data["metadata"]["filename"], "test_meeting.mp4")
            self.assertEqual(len(data["timeline"]), 1)
            self.assertEqual(data["timeline"][0]["spoken_text"], "Welcome to the presentation.")


if __name__ == "__main__":
    unittest.main()
