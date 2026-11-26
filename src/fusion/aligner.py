"""Temporal alignment linking spoken audio intervals with visual keyframe descriptions."""

from dataclasses import dataclass
import logging
from typing import List, Optional

try:
    from ..audio.api_asr import SpeechSegment
    from ..vision.api_vl import FrameDescription
except (ImportError, ValueError):
    from src.audio.api_asr import SpeechSegment
    from src.vision.api_vl import FrameDescription

logger = logging.getLogger(__name__)


@dataclass
class AlignedEvent:
    start_time: float
    end_time: float
    spoken_text: str
    visual_description: str
    alignment_notes: str = ""

    def to_dict(self):
        return {
            "start_time": self.start_time,
            "end_time": self.end_time,
            "spoken_text": self.spoken_text,
            "visual_description": self.visual_description,
            "alignment_notes": self.alignment_notes,
        }


class TimelineAligner:
    """Aligns speech segments and visual frame descriptions onto a unified temporal timeline."""

    def __init__(
        self,
        window_margin_seconds: float = 0.5,
        align_tolerance_seconds: float = 3.0,
    ):
        self.window_margin = window_margin_seconds
        self.align_tolerance = align_tolerance_seconds

    def align(
        self,
        speech_segments: List[SpeechSegment],
        frame_descriptions: List[FrameDescription],
        total_duration: float,
    ) -> List[AlignedEvent]:
        """
        Merge speech segments and visual descriptions into sequential timeline events.
        """
        if not speech_segments and not frame_descriptions:
            return []

        # If we have only frames and no speech
        if not speech_segments:
            return self._build_from_frames_only(frame_descriptions, total_duration)

        # If we have speech segments
        aligned_events: List[AlignedEvent] = []

        for seg in speech_segments:
            seg_start = seg.start_time
            seg_end = max(seg.end_time, seg_start + 0.1)

            # Find frames occurring inside [seg_start - margin, seg_end + margin]
            matching_frames = [
                f
                for f in frame_descriptions
                if (seg_start - self.window_margin) <= f.timestamp <= (seg_end + self.window_margin)
            ]

            if matching_frames:
                # One representative view keeps a long speech interval listenable.
                representative = self._find_nearest_frame(seg_start, seg_end, matching_frames)
                vis_desc = representative.description
                notes = f"{representative.timestamp:.1f}с негізгі кадрымен сәйкестендірілді."
            else:
                # Find nearest frame across timeline
                nearest_frame = self._find_nearest_frame(seg_start, seg_end, frame_descriptions)
                if nearest_frame:
                    vis_desc = nearest_frame.description
                    notes = f"{nearest_frame.timestamp:.1f}с белсенді көрінісіне сәйкес."
                else:
                    vis_desc = "Бұл аралықта визуалды кадр жоқ."
                    notes = "Байланыссыз."

            aligned_events.append(
                AlignedEvent(
                    start_time=round(seg_start, 2),
                    end_time=round(seg_end, 2),
                    spoken_text=seg.text,
                    visual_description=vis_desc,
                    alignment_notes=notes,
                )
            )

        # Check for unrepresented frames (e.g. video segments before first speech or after last speech)
        aligned_events = self._incorporate_silent_frame_windows(
            aligned_events, frame_descriptions, total_duration
        )

        # Sort timeline chronologically
        aligned_events.sort(key=lambda x: x.start_time)
        return aligned_events

    def _find_nearest_frame(
        self, seg_start: float, seg_end: float, frames: List[FrameDescription]
    ) -> Optional[FrameDescription]:
        if not frames:
            return None
        mid_time = (seg_start + seg_end) / 2.0
        return min(frames, key=lambda f: abs(f.timestamp - mid_time))

    def _build_from_frames_only(
        self, frames: List[FrameDescription], total_duration: float
    ) -> List[AlignedEvent]:
        events = []
        for i, f in enumerate(frames):
            start_t = f.timestamp
            end_t = frames[i + 1].timestamp if (i + 1 < len(frames)) else max(start_t + 2.0, total_duration)
            events.append(
                AlignedEvent(
                    start_time=round(start_t, 2),
                    end_time=round(end_t, 2),
                    spoken_text="[Сөйлеу дыбысы анықталмады]",
                    visual_description=f.description,
                    alignment_notes="Сөйлеу дыбысынсыз кадр көрінісі.",
                )
            )
        return events

    def _incorporate_silent_frame_windows(
        self,
        events: List[AlignedEvent],
        frames: List[FrameDescription],
        total_duration: float,
    ) -> List[AlignedEvent]:
        """Add timeline entries for significant frame moments that had no speech."""
        if not events or not frames:
            return events

        # Check before first speech
        first_speech_start = events[0].start_time
        if first_speech_start > 2.0:
            early_frames = [f for f in frames if f.timestamp < first_speech_start - 0.5]
            if early_frames:
                events.insert(
                    0,
                    AlignedEvent(
                        start_time=0.0,
                        end_time=round(first_speech_start, 2),
                        spoken_text="[Кіріспе / дыбыссыз көрініс]",
                        visual_description=early_frames[0].description,
                        alignment_notes="Сөйлеу басталғанға дейінгі кіріспе визуалды көрініс.",
                    ),
                )

        return events
