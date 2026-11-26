import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.audio.api_asr import SpeechSegment, WordTimestamp
from src.fusion.aligner import TimelineAligner
from src.vision.api_vl import FrameDescription, VisionLanguageClient
from src.vision.description import concise_description, nearby_speech
from src.vision.frame_sampler import SampledFrame


def frame(timestamp=10):
    return SampledFrame(0, timestamp, Path("frame.jpg"), 720, 400, "aW1hZ2U=")


class FrameDescriptionTests(unittest.TestCase):
    def test_context_uses_nearby_words_not_whole_long_segment(self):
        segments = [SpeechSegment(0, 30, "алыс жақын кейін", [
            WordTimestamp("алыс", 0, 1), WordTimestamp("жақын", 9, 10),
            WordTimestamp("кейін", 25, 26),
        ]), SpeechSegment(40, 50, "Басқа оқиға")]
        assert nearby_speech(10, segments) == "жақын"
        assert nearby_speech(100, segments) == ""
        assert nearby_speech(10, []) == ""


    def test_segment_only_context_bounded_and_silence_omitted(self):
        assert len(nearby_speech(10, [SpeechSegment(9, 11, "сөз " * 500)])) <= 601
        assert nearby_speech(10, [SpeechSegment(9, 11, "[Дыбыссыз көрініс]")]) == ""


    def test_request_contains_image_and_local_transcript(self):
        response = Mock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": "2 адам сөйлесіп отыр."}}]}
        with patch("src.vision.api_vl.requests.post", return_value=response) as post:
            result = VisionLanguageClient(api_key="test").describe_frames_batch(
                [frame()], delay_seconds=0,
                speech_segments=[SpeechSegment(9, 11, "Кино туралы әңгіме"),
                                 SpeechSegment(30, 35, "Алыстағы сөз")],
            )
        content = post.call_args.kwargs["json"]["messages"][0]["content"]
        assert content[1]["image_url"]["url"] == "data:image/jpeg;base64,aW1hZ2U="
        assert "Кино туралы әңгіме" in content[0]["text"]
        assert "Алыстағы сөз" not in content[0]["text"]
        assert "Диалогті қайталамаңыз" in content[0]["text"]
        assert result[0].description == "екі адам сөйлесіп отыр."


    def test_fallback_keeps_concise_prompt_and_speech_context(self):
        client = VisionLanguageClient(api_key="test", fallback_cfg={"api_key": "fallback"})
        with patch.object(client, "_call_vision_api", side_effect=[RuntimeError("offline"), "Мысық жүгіреді."]) as call:
            assert client.describe_frame(frame(), "Жүгір!").description == "Мысық жүгіреді."
        assert call.call_args_list[0].kwargs["prompt"] == call.call_args_list[1].kwargs["prompt"]


    def test_narration_is_bounded_even_if_model_ignores_prompt(self):
        assert concise_description("Бала жүгіреді. Ит ереді. Ағаш көрінеді.") == "Бала жүгіреді. Ит ереді."
        assert len(concise_description("сөз " * 100).split()) == 40
        assert concise_description("1. Бала жүгіреді.\n2. Ит ереді.") == "Бала жүгіреді. Ит ереді."


    def test_long_speech_interval_gets_one_representative_frame(self):
        frames = [FrameDescription(0, 1, "Бастапқы кадр."),
                  FrameDescription(1, 5, "Басты кейіпкер жүгіреді."),
                  FrameDescription(2, 9, "Соңғы кадр.")]
        events = TimelineAligner().align([SpeechSegment(0, 10, "Түпнұсқа сөздер")], frames, 10)
        assert len(events) == 1
        assert events[0].visual_description == "Басты кейіпкер жүгіреді."
        assert events[0].spoken_text == "Түпнұсқа сөздер"
        assert (events[0].start_time, events[0].end_time) == (0, 10)
