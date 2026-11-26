"""Frame extraction supporting adaptive scene detection and fixed interval sampling."""

from dataclasses import dataclass
import base64
import logging
import json
from pathlib import Path
from typing import List, Optional
import cv2

try:
    from scenedetect import detect, ContentDetector
except ImportError:
    detect = None
    ContentDetector = None

logger = logging.getLogger(__name__)


@dataclass
class SampledFrame:
    frame_index: int
    timestamp: float  # In seconds
    image_path: Path
    width: int
    height: int
    base64_data: str


class FrameSampler:
    """Extracts key visual frames from video files."""

    def __init__(
        self,
        strategy: str = "adaptive",
        fixed_interval_seconds: float = 2.5,
        scene_threshold: float = 27.0,
        min_scene_length_seconds: float = 1.0,
        max_frames: int = 60,
        max_image_width: int = 720,
        jpeg_quality: int = 85,
        similarity_threshold: float = 0.60,
        group_window_seconds: float = 0.0,
    ):
        self.strategy = strategy.lower()
        self.fixed_interval_seconds = fixed_interval_seconds
        self.scene_threshold = scene_threshold
        self.min_scene_length_seconds = min_scene_length_seconds
        self.max_frames = max_frames
        self.max_image_width = max_image_width
        self.jpeg_quality = jpeg_quality
        self.similarity_threshold = similarity_threshold
        self.group_window_seconds = group_window_seconds

    def sample_frames(
        self, video_path: str | Path, output_dir: str | Path
    ) -> List[SampledFrame]:
        """
        Sample keyframes according to the chosen strategy.
        """
        v_path = Path(video_path).resolve()
        out_dir = Path(output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)

        if not v_path.is_file():
            raise FileNotFoundError(f"Video file not found: {v_path}")

        cap = cv2.VideoCapture(str(v_path))
        if not cap.isOpened():
            raise RuntimeError(f"Could not open video file: {v_path}")

        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration_sec = total_frames / fps if total_frames > 0 else 0.0
        cap.release()

        logger.info(
            f"Video info: duration={duration_sec:.2f}s, fps={fps:.2f}, total_frames={total_frames}"
        )

        if self.strategy == "adaptive":
            from web.adaptive import group_frames
            timestamps = self._fixed_interval_timestamps(duration_sec)
            # Preserve interval samples; only representative frames reach inference.
            candidates = self._extract_frames_at_timestamps(v_path, timestamps, out_dir / "candidates", fps)
            images = [cv2.imread(str(frame.image_path)) for frame in candidates]
            if self.group_window_seconds:
                groups, comparisons = [], []
                import math
                for window in range(math.ceil(duration_sec/self.group_window_seconds)):
                    start = window*self.group_window_seconds
                    indices = [i for i,f in enumerate(candidates) if start <= f.timestamp < start+self.group_window_seconds]
                    local_groups, local_comparisons = group_frames([images[i] for i in indices], [candidates[i].timestamp for i in indices], min(start+self.group_window_seconds, duration_sec), self.similarity_threshold)
                    for group in local_groups:
                        group['representative'] = indices[group['representative']]
                        group['members'] = [indices[i] for i in group['members']]
                    for metrics in local_comparisons:
                        metrics['index'] = indices[metrics['index']]
                        metrics['compared_with'] = indices[metrics['compared_with']]
                    groups.extend(local_groups); comparisons.extend(local_comparisons)
            else:
                groups, comparisons = group_frames(images, [frame.timestamp for frame in candidates], duration_sec, self.similarity_threshold)
            representatives = [candidates[group["representative"]] for group in groups]
            if not self.group_window_seconds and len(representatives) > self.max_frames:
                step = len(representatives) / self.max_frames
                representatives = [representatives[int(i * step)] for i in range(self.max_frames)]
            for frame in representatives:
                destination = out_dir / frame.image_path.name
                destination.write_bytes(frame.image_path.read_bytes())
                frame.image_path = destination
            manifest = {"strategy": "adaptive", "similarity_threshold": self.similarity_threshold,
                        "interval_seconds": self.fixed_interval_seconds, "candidate_count": len(candidates),
                        "group_count": len(groups), "selected_count": len(representatives),
                        "selected_timestamps": [frame.timestamp for frame in representatives],
                        "groups": groups, "comparisons": comparisons}
            (out_dir / "selection.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            logger.info("Adaptive similarity %.0f%%: %d candidate frames -> %d groups -> %d selected frames", self.similarity_threshold * 100, len(candidates), len(groups), len(representatives))
            return representatives

        timestamps: List[float] = []

        if self.strategy == "adaptive" and detect is not None and ContentDetector is not None:
            try:
                timestamps = self._detect_scene_timestamps(v_path, fps, duration_sec)
            except Exception as e:
                logger.warning(f"Scene detection failed ({e}), falling back to fixed interval.")
                timestamps = self._fixed_interval_timestamps(duration_sec)
        else:
            timestamps = self._fixed_interval_timestamps(duration_sec)

        # Ensure we don't exceed max frames
        if len(timestamps) > self.max_frames:
            step = len(timestamps) / self.max_frames
            timestamps = [timestamps[int(i * step)] for i in range(self.max_frames)]

        logger.info(f"Extracting {len(timestamps)} frames at timestamps: {[round(t, 2) for t in timestamps]}")
        return self._extract_frames_at_timestamps(v_path, timestamps, out_dir, fps)

    def _fixed_interval_timestamps(self, duration_sec: float) -> List[float]:
        """Compute timestamps at fixed intervals."""
        if duration_sec <= 0:
            return [0.0]
        timestamps = []
        t = 0.0
        while t < duration_sec:
            timestamps.append(round(t, 2))
            t += self.fixed_interval_seconds
        if not timestamps:
            timestamps = [0.0]
        return timestamps

    def _detect_scene_timestamps(
        self, video_path: Path, fps: float, duration_sec: float
    ) -> List[float]:
        """Run ContentDetector from PySceneDetect to find scene transition keyframes."""
        logger.info(f"Running adaptive scene detection (threshold={self.scene_threshold})...")
        scene_list = detect(
            str(video_path),
            ContentDetector(threshold=self.scene_threshold),
        )

        if not scene_list:
            logger.info("No distinct scene transitions found. Using fixed interval.")
            return self._fixed_interval_timestamps(duration_sec)

        timestamps = []
        for scene in scene_list:
            start_sec = scene[0].seconds if hasattr(scene[0], "seconds") else scene[0].get_seconds()
            end_sec = scene[1].seconds if hasattr(scene[1], "seconds") else scene[1].get_seconds()
            # Pick the middle frame of the scene
            mid_sec = (start_sec + end_sec) / 2.0
            timestamps.append(round(mid_sec, 2))

        # Always include near start (0.5s) if first scene starts later
        if timestamps and timestamps[0] > 2.0:
            timestamps.insert(0, 0.5)

        return timestamps

    def _extract_frames_at_timestamps(
        self,
        video_path: Path,
        timestamps: List[float],
        out_dir: Path,
        fps: float,
    ) -> List[SampledFrame]:
        """Read specific video frames using OpenCV, resize, save, and encode."""
        cap = cv2.VideoCapture(str(video_path))
        out_dir.mkdir(parents=True, exist_ok=True)
        results: List[SampledFrame] = []

        for idx, t_sec in enumerate(timestamps):
            cap.set(cv2.CAP_PROP_POS_MSEC, t_sec * 1000.0)
            ret, frame = cap.read()
            if not ret:
                logger.warning(f"Could not read frame at timestamp {t_sec:.2f}s")
                continue

            h, w = frame.shape[:2]
            if w > self.max_image_width:
                new_w = self.max_image_width
                new_h = int(h * (self.max_image_width / w))
                frame = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)
                h, w = new_h, new_w

            filename = f"frame_{idx:03d}_{int(t_sec*100):05d}ms.jpg"
            img_path = out_dir / filename

            # Encode to JPEG
            encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), self.jpeg_quality]
            success, buffer = cv2.imencode(".jpg", frame, encode_param)
            if not success:
                logger.warning(f"Failed to encode frame {idx} to JPEG")
                continue

            with open(img_path, "wb") as f:
                f.write(buffer)

            b64_str = base64.b64encode(buffer).decode("utf-8")

            results.append(
                SampledFrame(
                    frame_index=idx,
                    timestamp=round(t_sec, 2),
                    image_path=img_path,
                    width=w,
                    height=h,
                    base64_data=b64_str,
                )
            )

        cap.release()
        logger.info(f"Successfully sampled {len(results)} frames.")
        return results
