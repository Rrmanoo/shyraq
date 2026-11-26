"""Audio Speech Recognition (ASR) client interfacing with TilQazyna and Alem APIs."""

from dataclasses import dataclass, field
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
import requests

logger = logging.getLogger(__name__)


@dataclass
class WordTimestamp:
    word: str
    start: float
    end: float


@dataclass
class SpeechSegment:
    start_time: float
    end_time: float
    text: str
    words: List[WordTimestamp] = field(default_factory=list)


@dataclass
class ASRResult:
    full_text: str
    duration_seconds: float
    segments: List[SpeechSegment] = field(default_factory=list)
    raw_response: Dict[str, Any] = field(default_factory=dict)


class AudioASRClient:
    """Client for performing Speech-to-Text via TilQazyna and Alem APIs with word-level timestamps."""

    def __init__(
        self,
        base_url: str = "https://router.tilqazyna.kz/v1",
        api_key: str = "",
        model: str = "til-asr",
        provider: str = "tilqazyna",
        words: bool = True,
        timeout: int = 900,
        fallback_cfg: Optional[Dict[str, Any]] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.provider = provider
        self.words = words
        self.timeout = timeout
        self.fallback_cfg = fallback_cfg or {}

    def transcribe(self, audio_path: str | Path) -> ASRResult:
        """
        Transcribe audio file into structured speech segments with word timestamps.
        """
        path = Path(audio_path).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Audio file not found: {path}")

        try:
            return self._transcribe_primary(path)
        except Exception as e:
            logger.warning(f"Primary ASR provider ({self.provider}) failed: {e}")
            if self.fallback_cfg:
                logger.info("Attempting fallback ASR provider...")
                return self._transcribe_fallback(path)
            raise

    def _transcribe_primary(self, path: Path) -> ASRResult:
        endpoint = f"{self.base_url}/audio/transcriptions"
        headers = {"Authorization": f"Bearer {self.api_key}"}

        logger.info(f"Sending audio ({path.stat().st_size} bytes) to {endpoint} (model: {self.model})")

        with open(path, "rb") as f:
            files = {"file": (path.name, f, "audio/wav")}
            data = {"model": self.model}
            if self.words:
                data["words"] = "true"

            response = requests.post(
                endpoint,
                headers=headers,
                files=files,
                data=data,
                timeout=self.timeout,
            )

        if response.status_code != 200:
            raise RuntimeError(
                f"ASR API returned status {response.status_code}: {response.text}"
            )

        res_json = response.json()
        return self._parse_tilqazyna_response(res_json)

    def _transcribe_fallback(self, path: Path) -> ASRResult:
        fb_base = self.fallback_cfg.get("base_url", "https://llm.alem.ai/v1").rstrip("/")
        fb_key = self.fallback_cfg.get("api_key", "")
        fb_model = self.fallback_cfg.get("model", "speech-to-text-kk")

        endpoint = f"{fb_base}/audio/transcriptions"
        headers = {"Authorization": f"Bearer {fb_key}"}

        logger.info(f"Fallback ASR: sending to {endpoint} (model: {fb_model})")
        with open(path, "rb") as f:
            files = {"file": (path.name, f, "audio/wav")}
            data = {"model": fb_model}

            response = requests.post(
                endpoint,
                headers=headers,
                files=files,
                data=data,
                timeout=self.timeout,
            )

        if response.status_code != 200:
            raise RuntimeError(f"Fallback ASR failed ({response.status_code}): {response.text}")

        res_json = response.json()
        full_text = res_json.get("text", "")
        # Alem basic response might not include word timestamps; create single or sentence segments
        duration = float(res_json.get("duration", 0.0) or 0.0)
        segments = [SpeechSegment(start_time=0.0, end_time=duration, text=full_text)]
        return ASRResult(
            full_text=full_text,
            duration_seconds=duration,
            segments=segments,
            raw_response=res_json,
        )

    def _parse_tilqazyna_response(self, res_json: Dict[str, Any]) -> ASRResult:
        full_text = res_json.get("text", "").strip()
        duration = float(res_json.get("duration_seconds", 0.0) or 0.0)
        raw_words = res_json.get("words", [])

        word_objs: List[WordTimestamp] = []
        for w in raw_words:
            w_text = w.get("word", "").strip()
            w_start = float(w.get("start", 0.0))
            w_end = float(w.get("end", 0.0))
            if w_text:
                word_objs.append(WordTimestamp(word=w_text, start=w_start, end=w_end))

        if word_objs and duration == 0.0:
            duration = word_objs[-1].end

        # Group words into natural sentence-level speech segments
        segments = self._group_words_into_segments(word_objs, full_text, duration)

        return ASRResult(
            full_text=full_text,
            duration_seconds=duration,
            segments=segments,
            raw_response=res_json,
        )

    def _group_words_into_segments(
        self,
        words: List[WordTimestamp],
        full_text: str,
        total_duration: float,
        silence_gap_threshold: float = 0.8,
        max_segment_duration: float = 8.0,
    ) -> List[SpeechSegment]:
        """Group word timestamps into cohesive temporal speech segments."""
        if not words:
            if full_text:
                return [SpeechSegment(start_time=0.0, end_time=total_duration, text=full_text)]
            return []

        segments: List[SpeechSegment] = []
        current_words: List[WordTimestamp] = []

        def flush_segment():
            if not current_words:
                return
            seg_start = current_words[0].start
            seg_end = current_words[-1].end
            seg_text = " ".join(w.word for w in current_words)
            segments.append(
                SpeechSegment(
                    start_time=round(seg_start, 2),
                    end_time=round(seg_end, 2),
                    text=seg_text,
                    words=list(current_words),
                )
            )
            current_words.clear()

        for i, w in enumerate(words):
            if not current_words:
                current_words.append(w)
                continue

            prev_word = current_words[-1]
            time_gap = w.start - prev_word.end
            curr_duration = w.end - current_words[0].start

            # Check sentence endings (. ! ? ...)
            is_sentence_boundary = bool(re.search(r"[.!?…]+$", prev_word.word))
            has_long_pause = time_gap >= silence_gap_threshold
            exceeds_max_dur = curr_duration >= max_segment_duration

            if is_sentence_boundary or has_long_pause or exceeds_max_dur:
                flush_segment()

            current_words.append(w)

        flush_segment()
        return segments
