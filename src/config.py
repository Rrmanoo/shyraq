"""Configuration loader and schema definition."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional
import os
import yaml


@dataclass
class AudioConfig:
    sample_rate: int = 16000
    channels: int = 1
    format: str = "wav"
    codec: str = "pcm_s16le"
    chunk_duration_seconds: Optional[float] = None


@dataclass
class ASRConfig:
    provider: str = "tilqazyna"
    base_url: str = "https://router.tilqazyna.kz/v1"
    api_key: str = ""
    model: str = "til-asr"
    words: bool = True
    timeout: int = 900
    fallback: Optional[Dict[str, Any]] = None


@dataclass
class VisionConfig:
    provider: str = "tilqazyna"
    base_url: str = "https://router.tilqazyna.kz/v1"
    api_key: str = ""
    model: str = "qwen"
    max_tokens: int = 250
    temperature: float = 0.1
    max_image_width: int = 720
    jpeg_quality: int = 85
    fallback: Optional[Dict[str, Any]] = None


@dataclass
class TTSConfig:
    base_url: str = "https://router.tilqazyna.kz/v1"
    api_key: Optional[str] = None
    model: str = "til-tts"
    voice: str = "default"
    timeout: int = 120


@dataclass
class SamplingConfig:
    strategy: str = "adaptive"  # "adaptive" or "fixed_fps"
    fixed_interval_seconds: float = 2.5
    group_window_seconds: float = 0.0
    similarity_threshold: float = 0.60
    scene_threshold: float = 27.0
    min_scene_length_seconds: float = 1.0
    max_frames_to_process: int = 60


@dataclass
class FusionConfig:
    window_margin_seconds: float = 0.5
    align_tolerance_seconds: float = 2.0
    llm_model: str = "qwen"


@dataclass
class OutputConfig:
    output_dir: str = "./output"
    save_frames: bool = True
    json_filename: str = "output.json"
    report_filename: str = "report.md"


@dataclass
class PipelineConfig:
    audio: AudioConfig = field(default_factory=AudioConfig)
    asr: ASRConfig = field(default_factory=ASRConfig)
    vision: VisionConfig = field(default_factory=VisionConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    sampling: SamplingConfig = field(default_factory=SamplingConfig)
    fusion: FusionConfig = field(default_factory=FusionConfig)
    output: OutputConfig = field(default_factory=OutputConfig)

    @classmethod
    def from_yaml(cls, yaml_path: str | Path) -> "PipelineConfig":
        path = Path(yaml_path)
        if not path.is_file():
            raise FileNotFoundError(f"Configuration file not found: {path}")

        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        audio_cfg = AudioConfig(**data.get("audio", {}))
        asr_cfg = ASRConfig(**data.get("asr", {}))
        vision_cfg = VisionConfig(**data.get("vision", {}))
        tts_cfg = TTSConfig(**data.get("tts", {}))
        sampling_cfg = SamplingConfig(**data.get("sampling", {}))
        fusion_cfg = FusionConfig(**data.get("fusion", {}))
        output_cfg = OutputConfig(**data.get("output", {}))

        # Check environment variable overrides for API keys
        if "TILQAZYNA_API_KEY" in os.environ:
            if asr_cfg.provider == "tilqazyna":
                asr_cfg.api_key = os.environ["TILQAZYNA_API_KEY"]
            if vision_cfg.provider == "tilqazyna":
                vision_cfg.api_key = os.environ["TILQAZYNA_API_KEY"]
            tts_cfg.api_key = os.environ["TILQAZYNA_API_KEY"]

        if "ALEM_API_KEY" in os.environ:
            if asr_cfg.provider == "alem":
                asr_cfg.api_key = os.environ["ALEM_API_KEY"]
            if vision_cfg.provider == "alem":
                vision_cfg.api_key = os.environ["ALEM_API_KEY"]

        if not tts_cfg.api_key:
            tts_cfg.api_key = vision_cfg.api_key

        return cls(
            audio=audio_cfg,
            asr=asr_cfg,
            vision=vision_cfg,
            tts=tts_cfg,
            sampling=sampling_cfg,
            fusion=fusion_cfg,
            output=output_cfg,
        )
