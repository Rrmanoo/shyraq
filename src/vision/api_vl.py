"""Vision-Language Model (VLM) API client for keyframe semantic understanding."""

from dataclasses import dataclass
import logging
from .description import concise_description, description_prompt, nearby_speech
import time
from typing import Any, Dict, List, Optional
import requests

from .frame_sampler import SampledFrame

logger = logging.getLogger(__name__)


@dataclass
class FrameDescription:
    frame_index: int
    timestamp: float
    description: str
    ocr_text: Optional[str] = None
    raw_response: Optional[str] = None


class VisionLanguageClient:
    """Queries multimodal Vision-Language APIs (TilQazyna Qwen / Alem DeepSeek) to describe video frames."""

    def __init__(
        self,
        base_url: str = "https://router.tilqazyna.kz/v1",
        api_key: str = "",
        model: str = "qwen",
        provider: str = "tilqazyna",
        max_tokens: int = 250,
        temperature: float = 0.1,
        fallback_cfg: Optional[Dict[str, Any]] = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.provider = provider
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.fallback_cfg = fallback_cfg or {}

    def describe_frame(self, frame: SampledFrame, asr_context: str = "") -> FrameDescription:
        """Describe the main visible action, optionally informed by nearby speech."""
        prompt = description_prompt(asr_context)

        data_url = f"data:image/jpeg;base64,{frame.base64_data}"

        try:
            desc_text = self._call_vision_api(
                base_url=self.base_url,
                api_key=self.api_key,
                model=self.model,
                prompt=prompt,
                data_url=data_url,
            )
        except Exception as e:
            logger.warning(f"Primary vision call failed ({e}). Attempting fallback...")
            if self.fallback_cfg:
                fb_base = self.fallback_cfg.get("base_url", "https://llm.alem.ai/v1")
                fb_key = self.fallback_cfg.get("api_key", "")
                fb_model = self.fallback_cfg.get("model", "deepseek-ocr")
                desc_text = self._call_vision_api(
                    base_url=fb_base,
                    api_key=fb_key,
                    model=fb_model,
                    prompt=prompt,
                    data_url=data_url,
                )
            else:
                desc_text = f"{frame.timestamp:.1f}с көрінісі (Талдау қолжетімсіз)"

        return FrameDescription(
            frame_index=frame.frame_index,
            timestamp=frame.timestamp,
            description=concise_description(desc_text),
            raw_response=desc_text,
        )

    def describe_frames_batch(
        self, frames: List[SampledFrame], delay_seconds: float = 0.3, speech_segments=None, progress=None
    ) -> List[FrameDescription]:
        """Describe multiple frames sequentially with a respectful API delay."""
        descriptions: List[FrameDescription] = []
        for i, frame in enumerate(frames):
            logger.info(
                f"Analyzing frame {i+1}/{len(frames)} (timestamp: {frame.timestamp:.2f}s)..."
            )
            desc = self.describe_frame(frame, asr_context=nearby_speech(frame.timestamp, speech_segments))
            descriptions.append(desc)
            if progress: progress(i + 1, len(frames))
            if delay_seconds > 0 and i < len(frames) - 1:
                time.sleep(delay_seconds)
        return descriptions

    def _call_vision_api(
        self,
        base_url: str,
        api_key: str,
        model: str,
        prompt: str,
        data_url: str,
    ) -> str:
        endpoint = f"{base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
        }

        for attempt in range(3):
            try:
                response = requests.post(endpoint, headers=headers, json=payload, timeout=60)
                break
            except (requests.ConnectionError, requests.Timeout):
                if attempt == 2:
                    raise
                time.sleep(attempt + 1)
        if response.status_code != 200:
            raise RuntimeError(
                f"Vision API error ({response.status_code}): {response.text}"
            )

        data = response.json()
        choices = data.get("choices", [])
        if not choices:
            raise RuntimeError("Vision API returned empty choices list.")

        return choices[0].get("message", {}).get("content", "")
