"""End-to-End Master Pipeline orchestrating audio extraction, ASR, visual sampling, VLM, and timeline fusion."""

import argparse
import logging
import os
from pathlib import Path
import sys
import time
from typing import Optional
import cv2

# Add parent directory to sys.path so 'src' is resolvable
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

try:
    from src.config import PipelineConfig
    from src.audio.extractor import AudioExtractor
    from src.audio.api_asr import AudioASRClient
    from src.audio.tts import TTSClient
    from src.audio.clips import generate_clips
    from src.vision.frame_sampler import FrameSampler
    from src.vision.api_vl import VisionLanguageClient
    from src.fusion.aligner import TimelineAligner
    from src.fusion.summarizer import MultimodalSummarizer, PipelineOutput
except (ImportError, ValueError):
    from .config import PipelineConfig
    from .audio.extractor import AudioExtractor
    from .audio.api_asr import AudioASRClient
    from .audio.tts import TTSClient
    from .audio.clips import generate_clips
    from .vision.frame_sampler import FrameSampler
    from .vision.api_vl import VisionLanguageClient
    from .fusion.aligner import TimelineAligner
    from .fusion.summarizer import MultimodalSummarizer, PipelineOutput

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("VideoMultimodalPipeline")


class VideoMultimodalPipeline:
    """Orchestrates end-to-end multimodal video processing."""

    def __init__(self, config: Optional[PipelineConfig] = None):
        self.config = config or PipelineConfig()
        self._init_components()

    def _init_components(self):
        cfg = self.config
        self.audio_extractor = AudioExtractor(
            sample_rate=cfg.audio.sample_rate,
            channels=cfg.audio.channels,
        )
        self.asr_client = AudioASRClient(
            base_url=cfg.asr.base_url,
            api_key=cfg.asr.api_key,
            model=cfg.asr.model,
            provider=cfg.asr.provider,
            words=cfg.asr.words,
            timeout=cfg.asr.timeout,
            fallback_cfg=cfg.asr.fallback,
        )
        self.frame_sampler = FrameSampler(
            strategy=cfg.sampling.strategy,
            fixed_interval_seconds=cfg.sampling.fixed_interval_seconds,
            scene_threshold=cfg.sampling.scene_threshold,
            min_scene_length_seconds=cfg.sampling.min_scene_length_seconds,
            max_frames=cfg.sampling.max_frames_to_process,
            max_image_width=cfg.vision.max_image_width,
            jpeg_quality=cfg.vision.jpeg_quality,
            similarity_threshold=cfg.sampling.similarity_threshold,
            group_window_seconds=cfg.sampling.group_window_seconds,
        )
        self.vlm_client = VisionLanguageClient(
            base_url=cfg.vision.base_url,
            api_key=cfg.vision.api_key,
            model=cfg.vision.model,
            provider=cfg.vision.provider,
            max_tokens=cfg.vision.max_tokens,
            temperature=cfg.vision.temperature,
            fallback_cfg=cfg.vision.fallback,
        )
        self.tts_client = TTSClient(
            base_url=cfg.tts.base_url,
            api_key=cfg.tts.api_key or cfg.vision.api_key,
            model=cfg.tts.model,
            voice=cfg.tts.voice,
            timeout=cfg.tts.timeout,
        )
        self.tts_error = None
        self.aligner = TimelineAligner(
            window_margin_seconds=cfg.fusion.window_margin_seconds,
            align_tolerance_seconds=cfg.fusion.align_tolerance_seconds,
        )
        self.summarizer = MultimodalSummarizer(
            base_url=cfg.vision.base_url,
            api_key=cfg.vision.api_key,
            model=cfg.fusion.llm_model,
        )

    def process_video(
        self,
        video_path: str | Path,
        output_dir: Optional[str | Path] = None,
        tts_progress=None,
        progress=None,
    ) -> PipelineOutput:
        """Run full multimodal analysis on a video file."""
        v_path = Path(video_path).resolve()
        if not v_path.is_file():
            raise FileNotFoundError(f"Video file does not exist: {v_path}")

        out_dir = Path(output_dir or self.config.output.output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        frames_dir = out_dir / "frames"
        audio_path = out_dir / f"{v_path.stem}_audio.wav"

        logger.info(f"=== Starting Multimodal Analysis for: {v_path.name} ===")
        start_time = time.time()

        # Step 1: Probe video metadata
        cap = cv2.VideoCapture(str(v_path))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration_sec = total_frames / fps if total_frames > 0 else 0.0
        cap.release()

        logger.info(f"[1/6] Video metadata: {duration_sec:.2f}s, {fps:.1f} FPS, {total_frames} frames")

        # Step 2: Extract audio stream to 16kHz mono WAV
        logger.info("[2/6] Extracting audio stream...")
        self.audio_extractor.extract(v_path, audio_path)

        # Step 3: Run Speech-to-Text with word timestamps
        logger.info("[3/6] Transcribing speech with word timestamps...")
        if progress: progress(30, "Видеоның сөзі танылуда...")
        asr_result = self.asr_client.transcribe(audio_path)
        logger.info(
            f"ASR complete: {len(asr_result.segments)} speech segment(s) detected. Full text snippet: '{asr_result.full_text[:80]}...'"
        )

        # Step 4: Sample visual frames (scene detect or fixed interval)
        logger.info("[4/6] Sampling visual keyframes...")
        if progress: progress(40, "Өзгерген кадрлар таңдалуда...")
        sampled_frames = self.frame_sampler.sample_frames(v_path, frames_dir)
        logger.info(f"Extracted {len(sampled_frames)} keyframe(s) to {frames_dir}")

        # Step 5: Analyze visual frames via Vision-Language Model
        logger.info("[5/6] Querying Vision-Language Model for keyframe scene understanding...")
        frame_descriptions = self.vlm_client.describe_frames_batch(
            sampled_frames, speech_segments=asr_result.segments,
            progress=(lambda done, total: progress(45 + round(20 * done / max(total, 1)), f"Кадрлар сипатталуда: {done}/{total}")) if progress else None
        )

        # Step 6: Temporal alignment & executive synthesis
        logger.info("[6/6] Fusing temporal timeline and synthesizing report...")
        actual_duration = max(duration_sec, asr_result.duration_seconds)
        aligned_events = self.aligner.align(
            speech_segments=asr_result.segments,
            frame_descriptions=frame_descriptions,
            total_duration=actual_duration,
        )

        metadata = {
            "filename": v_path.name,
            "duration_seconds": round(actual_duration, 2),
            "fps": round(fps, 1),
            "asr_model": f"{self.config.asr.provider}/{self.config.asr.model}",
            "vlm_model": f"{self.config.vision.provider}/{self.config.vision.model}",
        }

        if progress: progress(67, "Қысқаша мазмұн мен оқиғалар тізбегі жасалуда...")
        if self.config.sampling.group_window_seconds:
            from src.fusion.grouped_windows import build_grouped_output
            pipeline_output = build_grouped_output(metadata, sampled_frames, frame_descriptions, asr_result.segments,
                self.summarizer, self.config.sampling.group_window_seconds, progress)
        else:
            pipeline_output = self.summarizer.synthesize(metadata, aligned_events)

        # Export outputs
        json_path = out_dir / self.config.output.json_filename
        report_path = out_dir / self.config.output.report_filename
        self.summarizer.export_json(pipeline_output, json_path)
        self.summarizer.export_markdown_report(pipeline_output, report_path)
        logger.info("Saving original speech clips for ASR intervals...")
        try:
            generate_clips(v_path, pipeline_output.to_dict(), out_dir)
        except Exception as exc:
            logger.warning("Some original audio clips will be retried on playback: %s", type(exc).__name__)
        logger.info("Generating speech for the summary and visual descriptions...")
        try:
            self.tts_client.generate_for_result(pipeline_output.to_dict(), out_dir, progress=tts_progress)
        except Exception as exc:
            self.tts_error = str(exc)
            logger.warning("Analysis completed, but some narration is missing: %s", exc)

        elapsed = time.time() - start_time
        logger.info(f"=== Pipeline completed successfully in {elapsed:.2f}s ===")
        logger.info(f"JSON output: {json_path}")
        logger.info(f"Report output: {report_path}")

        return pipeline_output


def main():
    parser = argparse.ArgumentParser(
        description="Video Multimodal Analysis Pipeline: Speech Recognition + Vision-LLM + Temporal Fusion"
    )
    parser.add_argument("--video", "-v", required=True, help="Path to input video file")
    parser.add_argument(
        "--config", "-c", default=None, help="Path to pipeline_config.yaml"
    )
    parser.add_argument(
        "--output-dir", "-o", default=None, help="Directory to save results"
    )
    parser.add_argument(
        "--strategy",
        "-s",
        choices=["adaptive", "fixed_fps"],
        default=None,
        help="Frame sampling strategy",
    )
    parser.add_argument(
        "--verbose", action="store_true", help="Enable verbose debug logging"
    )

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    # Determine config file
    if args.config:
        cfg = PipelineConfig.from_yaml(args.config)
    else:
        # Default configs path relative to repo
        default_cfg_path = Path(__file__).parent.parent / "configs" / "pipeline_config.yaml"
        if default_cfg_path.is_file():
            cfg = PipelineConfig.from_yaml(default_cfg_path)
        else:
            cfg = PipelineConfig()

    if args.strategy:
        cfg.sampling.strategy = args.strategy
    if args.output_dir:
        cfg.output.output_dir = args.output_dir

    pipeline = VideoMultimodalPipeline(cfg)
    try:
        pipeline.process_video(args.video, cfg.output.output_dir)
    except Exception as e:
        logger.error(f"Pipeline execution failed: {e}", exc_info=args.verbose)
        sys.exit(1)


if __name__ == "__main__":
    main()
