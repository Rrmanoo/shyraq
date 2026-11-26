"""Regression checks for saved narration and cache invalidation."""

import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import wave

from src.audio.tts import TTSClient


def small_wav():
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24000)
        audio.writeframes(b"\x00\x00" * 200)
    return output.getvalue()


class TTSTest(unittest.TestCase):
    def test_saved_audio_reused_until_text_changes(self):
        client = TTSClient("https://example.invalid/v1", "test")
        client.synthesize = Mock(return_value=small_wav())
        result = {
            "overall_summary": "Summary",
            "timeline": [{"spoken_text": "Spoken phrase", "visual_description": "Scene"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            first = client.generate_for_result(result, out)
            self.assertEqual(len(first), 2)
            self.assertEqual(client.synthesize.call_count, 2)
            self.assertTrue((out / "tts" / "summary.wav").exists())
            client.generate_for_result(result, out)
            self.assertEqual(client.synthesize.call_count, 2)
            result["timeline"][0]["visual_description"] = "New scene"
            client.generate_for_result(result, out)
            self.assertEqual(client.synthesize.call_count, 3)
            manifest = json.loads((out / "tts" / "manifest.json").read_text())
            self.assertEqual(len(manifest), 2)

    def test_transcript_is_never_synthesized(self):
        client = TTSClient("https://example.invalid/v1", "test")
        client.synthesize = Mock(return_value=small_wav())
        result = {
            "overall_summary": "Summary",
            "timeline": [{"spoken_text": "Бұл бірнеше сөзден тұратын толық сөйлем.", "visual_description": "Visible scene"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            manifest = client.generate_for_result(result, Path(directory))
        self.assertNotIn("event_000_spoken_text", manifest)
        self.assertEqual(client.synthesize.call_count, 2)

    def test_repeated_visual_text_reuses_saved_audio(self):
        client = TTSClient("https://example.invalid/v1", "test")
        client.synthesize = Mock(return_value=small_wav())
        result = {
            "overall_summary": "Summary",
            "timeline": [
                {"spoken_text": "First phrase", "visual_description": "Same scene"},
                {"spoken_text": "Second phrase", "visual_description": "Same scene"},
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            client.generate_for_result(result, Path(directory))
            self.assertEqual(client.synthesize.call_count, 2)
            self.assertEqual(
                (Path(directory) / "tts" / "event_000_visual_description.wav").read_bytes(),
                (Path(directory) / "tts" / "event_001_visual_description.wav").read_bytes(),
            )

    def test_request_verbalizes_numbers_before_api_call(self):
        client = TTSClient("https://example.invalid/v1", "test")
        with patch("src.audio.tts.requests.post", return_value=Mock(content=small_wav())) as post:
            client.synthesize("3-сәтте 12 адам бар.")
        self.assertEqual(post.call_args.kwargs["json"]["input"], "үшінші сәтте он екі адам бар.")

    def test_long_description_is_split_into_valid_wav(self):
        client = TTSClient("https://example.invalid/v1", "test")
        response = Mock(content=small_wav())
        with patch("src.audio.tts.requests.post", return_value=response) as post:
            audio = client.synthesize("Long sentence. " * 200)
        self.assertGreater(post.call_count, 1)
        self.assertTrue(all(len(call.kwargs["json"]["input"]) <= 2000 for call in post.call_args_list))
        with wave.open(io.BytesIO(audio), "rb") as wav:
            self.assertEqual(wav.getnframes(), 200 * post.call_count)


if __name__ == "__main__":
    unittest.main()
