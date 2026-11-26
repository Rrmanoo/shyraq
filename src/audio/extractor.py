"""Audio extraction from video files into standard 16 kHz mono WAV."""

import logging
import os
from pathlib import Path
import shutil
import subprocess
from typing import Optional

try:
    import imageio_ffmpeg
except ImportError:
    imageio_ffmpeg = None

logger = logging.getLogger(__name__)


class AudioExtractor:
    """Extracts high-quality standardized 16kHz mono WAV audio from video files."""

    def __init__(
        self,
        sample_rate: int = 16000,
        channels: int = 1,
        ffmpeg_bin: Optional[str] = None,
    ):
        self.sample_rate = sample_rate
        self.channels = channels
        self.ffmpeg_bin = ffmpeg_bin or self._find_ffmpeg()

        if not self.ffmpeg_bin:
            raise RuntimeError(
                "FFmpeg executable not found. Please install FFmpeg or install imageio-ffmpeg."
            )

    def _find_ffmpeg(self) -> Optional[str]:
        """Detect system ffmpeg or fallback to imageio_ffmpeg binary."""
        # 1. System ffmpeg
        sys_ffmpeg = shutil.which("ffmpeg")
        if sys_ffmpeg:
            return sys_ffmpeg

        # 2. imageio-ffmpeg
        if imageio_ffmpeg is not None:
            try:
                return imageio_ffmpeg.get_ffmpeg_exe()
            except Exception as e:
                logger.warning(f"Could not load imageio-ffmpeg executable: {e}")

        return None

    def extract(self, video_path: str | Path, output_wav_path: str | Path) -> Path:
        """
        Extract audio stream to 16kHz mono WAV.

        Args:
            video_path: Path to input video (MP4, MKV, WebM, etc.)
            output_wav_path: Destination path for WAV file

        Returns:
            Path to the generated WAV file
        """
        v_path = Path(video_path).resolve()
        out_path = Path(output_wav_path).resolve()

        if not v_path.is_file():
            raise FileNotFoundError(f"Input video file not found: {v_path}")

        out_path.parent.mkdir(parents=True, exist_ok=True)

        cmd = [
            self.ffmpeg_bin,
            "-y",  # Overwrite output
            "-i",
            str(v_path),
            "-vn",  # No video
            "-acodec",
            "pcm_s16le",  # 16-bit PCM
            "-ar",
            str(self.sample_rate),
            "-ac",
            str(self.channels),
            str(out_path),
        ]

        logger.info(f"Extracting audio from {v_path.name} -> {out_path.name}")
        process = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        if process.returncode != 0:
            logger.error(f"FFmpeg extraction failed: {process.stderr}")
            raise RuntimeError(f"FFmpeg error ({process.returncode}): {process.stderr}")

        if not out_path.exists() or out_path.stat().st_size == 0:
            raise RuntimeError(f"Audio extraction resulted in empty file: {out_path}")

        logger.info(f"Audio extracted successfully: {out_path.stat().st_size} bytes")
        return out_path
